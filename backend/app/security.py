"""Authentication (user PBKDF2 + sessions + RBAC + audit log + media signing) and rate limiting."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import HTTPException, Request

from app.config import get_settings
from app.database import db_session, utc_now_iso

_EPHEMERAL_SIGNING_SECRET = secrets.token_hex(32)


def _signing_secret_bytes() -> bytes:
    settings = get_settings()
    raw = settings.media_signing_secret or settings.api_auth_token or _EPHEMERAL_SIGNING_SECRET
    return raw.encode("utf-8")


def create_signed_media_token(object_key: str, ttl_seconds: int = 3600) -> str:
    """Create an expiring HMAC-SHA256 signature scoped strictly to an object key."""
    clean_key = object_key.lstrip("/")
    exp = int(time.time()) + max(60, ttl_seconds)
    msg = f"{clean_key}:{exp}".encode("utf-8")
    sig = hmac.new(_signing_secret_bytes(), msg, hashlib.sha256).hexdigest()
    return f"{exp}.{sig}"


def verify_signed_media_token(object_key: str, sig_token: str) -> bool:
    if not sig_token or "." not in sig_token:
        return False
    exp_str, provided_sig = sig_token.split(".", 1)
    if not exp_str.isdigit():
        return False
    exp = int(exp_str)
    if exp < int(time.time()):
        return False
    clean_key = object_key.lstrip("/")
    expected = hmac.new(
        _signing_secret_bytes(),
        f"{clean_key}:{exp}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(provided_sig, expected)


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter keyed by client IP."""

    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune_locked(self, cutoff: float) -> None:
        stale = [k for k, bucket in self._buckets.items() if not bucket or bucket[-1] <= cutoff]
        for k in stale:
            del self._buckets[k]

    def check(self, key: str, max_requests: int, window_seconds: int = 60) -> None:
        if max_requests <= 0:
            return
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            if len(self._buckets) > 512:
                self._prune_locked(cutoff)
            q = self._buckets[key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= max_requests:
                retry_after = max(1, int(window_seconds - (now - q[0])))
                raise HTTPException(
                    status_code=429,
                    detail=f"Rate limit exceeded ({max_requests} requests/{window_seconds}s). Retry after {retry_after}s.",
                    headers={"Retry-After": str(retry_after)},
                )
            q.append(now)


AI_RATE_LIMITER = SlidingWindowRateLimiter()
AUTH_RATE_LIMITER = SlidingWindowRateLimiter()


def get_client_ip(request: Optional[Request]) -> str:
    """Resolve client IP safely behind Cloudflare/Cloud Run/Render proxies."""
    if request is None:
        return ""
    forwarded_for = request.headers.get("X-Forwarded-For", "")
    if forwarded_for:
        first_hop = forwarded_for.split(",")[0].strip()
        if first_hop:
            return first_hop[:64]
    real_ip = request.headers.get("X-Real-IP", "").strip()
    if real_ip:
        return real_ip[:64]
    return request.client.host if request.client else ""


def hash_password(password: str, salt_hex: Optional[str] = None) -> str:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return f"{salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt_hex, expected_hex = stored_hash.split("$", 1)
    except ValueError:
        return False
    candidate = hash_password(password, salt_hex=salt_hex).split("$", 1)[1]
    return hmac.compare_digest(candidate, expected_hex)


def hash_session_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_user_session(user_id: str, ttl_hours: int = 168) -> str:
    raw_token = f"rf_{secrets.token_urlsafe(32)}"
    token_digest = hash_session_token(raw_token)
    expires_at = (datetime.now(timezone.utc) + timedelta(hours=ttl_hours)).isoformat()
    with db_session() as conn:
        conn.execute(
            "INSERT INTO sessions (token_hash, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
            (token_digest, user_id, expires_at, utc_now_iso()),
        )
    return raw_token


def resolve_session_user(token: str) -> Optional[dict[str, Any]]:
    if not token:
        return None
    digest = hash_session_token(token)
    with db_session() as conn:
        row = conn.execute(
            """
            SELECT u.id, u.email, u.name, u.role, u.created_at, s.expires_at
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = ?
            """,
            (digest,),
        ).fetchone()
        if not row:
            return None
        if row["expires_at"] < utc_now_iso():
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (digest,))
            return None
        return {
            "id": row["id"],
            "email": row["email"],
            "name": row["name"],
            "role": row["role"],
            "created_at": row["created_at"],
        }


def revoke_session_token(token: str) -> None:
    if not token:
        return
    with db_session() as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_session_token(token),))


def revoke_all_user_sessions(user_id: str) -> None:
    with db_session() as conn:
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))


def extract_auth_token(request: Request) -> str:
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    api_key = request.headers.get("x-api-key", "").strip()
    if api_key:
        return api_key
    return request.query_params.get("token", "").strip()


def get_request_user(request: Request) -> Optional[dict[str, Any]]:
    existing = getattr(request.state, "user", None)
    if isinstance(existing, dict):
        return existing
    token = extract_auth_token(request)
    user = resolve_session_user(token) if token else None
    if user:
        request.state.user = user
    return user


def require_authenticated_user(request: Request) -> dict[str, Any]:
    user = get_request_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Sign in with a user account to continue.")
    return user


def require_admin_user(request: Request) -> dict[str, Any]:
    user = require_authenticated_user(request)
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Administrator role required for this action.")
    return user


def require_resource_access(request: Request, owner_user_id: Optional[str]) -> None:
    """Enforce owner/admin access when an authenticated creator session accesses user-owned records."""
    user = get_request_user(request)
    if not user or user.get("role") == "admin":
        return
    if not owner_user_id or owner_user_id != user.get("id"):
        raise HTTPException(status_code=403, detail="You do not have permission to access this resource.")


def create_password_reset_token(user_id: str, ttl_minutes: int = 15) -> tuple[str, str]:
    """Create a 15-minute single-use password recovery token (stored SHA-256 hashed)."""
    raw_token = f"rfr_{secrets.token_urlsafe(18)}"
    token_digest = hash_session_token(raw_token)
    now = utc_now_iso()
    expires_at = (datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes)).isoformat()
    with db_session() as conn:
        conn.execute(
            "DELETE FROM password_reset_tokens WHERE user_id = ? OR expires_at < ?",
            (user_id, now),
        )
        conn.execute(
            """
            INSERT INTO password_reset_tokens (token_hash, user_id, expires_at, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (token_digest, user_id, expires_at, now),
        )
    return raw_token, expires_at


def consume_password_reset_token(email: str, raw_token: str) -> Optional[dict[str, Any]]:
    """Validate and mark a password reset token as used inside one transaction."""
    clean_email = email.strip().lower()
    token_digest = hash_session_token(raw_token.strip())
    now = utc_now_iso()
    with db_session() as conn:
        row = conn.execute(
            """
            SELECT u.id, u.email, u.name, u.role, u.created_at, t.expires_at, t.used_at
            FROM password_reset_tokens t
            JOIN users u ON u.id = t.user_id
            WHERE t.token_hash = ? AND u.email = ?
            """,
            (token_digest, clean_email),
        ).fetchone()
        if not row or row["used_at"] is not None or row["expires_at"] < now:
            return None
        conn.execute(
            "UPDATE password_reset_tokens SET used_at = ? WHERE token_hash = ?",
            (now, token_digest),
        )
        return {
            "id": row["id"],
            "email": row["email"],
            "name": row["name"],
            "role": row["role"],
            "created_at": row["created_at"],
        }


def write_audit_log(
    action: str,
    resource: str,
    detail: str = "",
    request: Optional[Request] = None,
    user: Optional[dict[str, Any]] = None,
) -> None:
    resolved_user = user or (get_request_user(request) if request else None)
    ip = get_client_ip(request)
    try:
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO audit_logs (id, user_id, user_email, action, resource, detail, ip_address, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    resolved_user.get("id") if resolved_user else None,
                    resolved_user.get("email") if resolved_user else None,
                    action[:80],
                    resource[:120],
                    detail[:300],
                    ip[:64],
                    utc_now_iso(),
                ),
            )
    except Exception:
        # Audit failure should never crash core request handlers
        pass


def require_api_auth(request: Request) -> None:
    """Validate Bearer/API key, signed media token, or session when auth is enabled."""
    settings = get_settings()
    provided = extract_auth_token(request)

    if settings.api_auth_token and provided and hmac.compare_digest(provided, settings.api_auth_token):
        return

    user = resolve_session_user(provided) if provided else None
    if user:
        request.state.user = user
        return

    # Allow expiring HMAC signed media access URLs exclusively under /media/*
    if request.url.path.startswith("/media/"):
        sig = request.query_params.get("sig", "").strip()
        rel_key = request.url.path.removeprefix("/media/")
        if sig and verify_signed_media_token(rel_key, sig):
            return

    if settings.api_auth_token or settings.require_user_auth:
        raise HTTPException(
            status_code=401,
            detail="Unauthorized: sign in or provide a valid Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )


def require_admin_when_user_auth_enabled(request: Request) -> Optional[dict[str, Any]]:
    """Enforce admin role for global configuration and ops when user auth is enabled."""
    settings = get_settings()
    if not settings.require_user_auth:
        return None
    provided = extract_auth_token(request)
    if settings.api_auth_token and provided and hmac.compare_digest(provided, settings.api_auth_token):
        return {"id": "api-token", "email": "service@reelfactory.local", "role": "admin"}
    return require_admin_user(request)


def enforce_auth_rate_limit(request: Request) -> None:
    """Protect login and registration endpoints against brute-force abuse."""
    client_host = get_client_ip(request) or "unknown"
    AUTH_RATE_LIMITER.check(
        key=f"auth:{client_host}:{request.url.path}",
        max_requests=25,
        window_seconds=60,
    )


def enforce_ai_rate_limit(request: Request) -> None:
    settings = get_settings()
    client_host = get_client_ip(request) or "unknown"
    AI_RATE_LIMITER.check(
        key=f"ai:{client_host}",
        max_requests=settings.ai_rate_limit_per_minute,
        window_seconds=60,
    )
