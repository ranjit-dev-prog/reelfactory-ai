"""User authentication & session management endpoints (PBKDF2 + SQLite sessions)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Request

from app.config import get_settings
from app.database import db_session, utc_now_iso
from app.models import AuthLoginRequest, AuthRegisterRequest, AuthResponse, UserOut
from app.security import (
    create_user_session,
    extract_auth_token,
    hash_password,
    resolve_session_user,
    revoke_session_token,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/status")
def auth_status(request: Request) -> dict[str, object]:
    settings = get_settings()
    token = extract_auth_token(request)
    user = resolve_session_user(token) if token else None
    static_ok = bool(settings.api_auth_token and token == settings.api_auth_token)
    return {
        "auth_required": bool(settings.api_auth_token or settings.require_user_auth),
        "user_auth_enabled": True,
        "authenticated": bool(
            user
            or static_ok
            or (not settings.api_auth_token and not settings.require_user_auth)
        ),
        "user": user,
    }


@router.post("/register", response_model=AuthResponse)
def register_user(req: AuthRegisterRequest) -> AuthResponse:
    email = req.email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Enter a valid email address.")
    user_id = str(uuid.uuid4())
    now = utc_now_iso()
    pw_hash = hash_password(req.password)

    with db_session() as conn:
        existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            raise HTTPException(status_code=409, detail="An account with this email already exists.")
        conn.execute(
            """
            INSERT INTO users (id, email, name, password_hash, role, created_at)
            VALUES (?, ?, ?, ?, 'creator', ?)
            """,
            (user_id, email, req.name.strip(), pw_hash, now),
        )

    token = create_user_session(user_id)
    return AuthResponse(
        access_token=token,
        user=UserOut(
            id=user_id,
            email=email,
            name=req.name.strip(),
            role="creator",
            created_at=now,
        ),
    )


@router.post("/login", response_model=AuthResponse)
def login_user(req: AuthLoginRequest) -> AuthResponse:
    email = req.email.strip().lower()
    with db_session() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if not row or not verify_password(req.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    token = create_user_session(row["id"])
    return AuthResponse(
        access_token=token,
        user=UserOut(
            id=row["id"],
            email=row["email"],
            name=row["name"],
            role=row["role"],
            created_at=row["created_at"],
        ),
    )


@router.get("/me", response_model=UserOut)
def get_me(request: Request) -> UserOut:
    token = extract_auth_token(request)
    user = resolve_session_user(token) if token else None
    if not user:
        raise HTTPException(status_code=401, detail="Not authenticated with a user session.")
    return UserOut(**user)


@router.post("/logout")
def logout_user(request: Request) -> dict[str, bool]:
    token = extract_auth_token(request)
    revoke_session_token(token)
    return {"logged_out": True}
