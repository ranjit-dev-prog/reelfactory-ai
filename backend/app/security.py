"""Authentication (user PBKDF2 + sessions + optional static API_AUTH_TOKEN) and rate limiting."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import HTTPException, Request

from app.config import get_settings
from app.database import db_session, utc_now_iso


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter keyed by client IP."""

    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, max_requests: int, window_seconds: int = 60) -> None:
        if max_requests <= 0:
            return
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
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


def extract_auth_token(request: Request) -> str:
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    api_key = request.headers.get("x-api-key", "").strip()
    if api_key:
        return api_key
    return request.query_params.get("token", "").strip()


def require_api_auth(request: Request) -> None:
    """Validate Bearer/API key when API_AUTH_TOKEN or REQUIRE_USER_AUTH is active."""
    settings = get_settings()
    provided = extract_auth_token(request)

    if settings.api_auth_token and provided and hmac.compare_digest(provided, settings.api_auth_token):
        return

    user = resolve_session_user(provided) if provided else None
    if user:
        request.state.user = user
        return

    if settings.api_auth_token or settings.require_user_auth:
        raise HTTPException(
            status_code=401,
            detail="Unauthorized: sign in or provide a valid Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )


def enforce_ai_rate_limit(request: Request) -> None:
    settings = get_settings()
    client_host = request.client.host if request.client else "unknown"
    AI_RATE_LIMITER.check(
        key=f"ai:{client_host}",
        max_requests=settings.ai_rate_limit_per_minute,
        window_seconds=60,
    )
