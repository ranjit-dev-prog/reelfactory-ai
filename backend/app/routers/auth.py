"""User authentication & session management endpoints (PBKDF2 + SQLite sessions)."""

from __future__ import annotations

import asyncio
import hmac
import logging
import smtplib
import uuid
from email.message import EmailMessage
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request

from app.config import get_settings
from app.database import db_session, utc_now_iso
from app.models import (
    AdminResetTokenOut,
    AdminResetTokenRequest,
    AuditLogOut,
    AuthLoginRequest,
    AuthRegisterRequest,
    AuthResponse,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    ResetPasswordRequest,
    UserOut,
    UserRoleUpdateRequest,
)
from app.security import (
    consume_password_reset_token,
    create_password_reset_token,
    create_user_session,
    enforce_ai_rate_limit,
    enforce_auth_rate_limit,
    extract_auth_token,
    hash_password,
    require_admin_user,
    require_authenticated_user,
    resolve_session_user,
    revoke_all_user_sessions,
    revoke_session_token,
    verify_password,
    write_audit_log,
)

logger = logging.getLogger("reelfactory.auth")

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/status")
def auth_status(request: Request) -> dict[str, object]:
    settings = get_settings()
    token = extract_auth_token(request)
    user = resolve_session_user(token) if token else None
    static_ok = bool(settings.api_auth_token and token and hmac.compare_digest(token, settings.api_auth_token))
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


@router.post(
    "/register",
    response_model=AuthResponse,
    dependencies=[Depends(enforce_auth_rate_limit)],
)
def register_user(req: AuthRegisterRequest, request: Request) -> AuthResponse:
    email = req.email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Enter a valid email address.")
    settings = get_settings()
    admin_list = {
        e.strip().lower()
        for e in settings.admin_emails.split(",")
        if e.strip()
    }
    user_id = str(uuid.uuid4())
    now = utc_now_iso()
    pw_hash = hash_password(req.password)

    with db_session() as conn:
        existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            raise HTTPException(status_code=409, detail="An account with this email already exists.")
        total_row = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()
        total_users = int(total_row["cnt"]) if total_row else 0
        assigned_role = "admin" if (total_users == 0 or email in admin_list) else "creator"
        conn.execute(
            """
            INSERT INTO users (id, email, name, password_hash, role, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, email, req.name.strip(), pw_hash, assigned_role, now),
        )

    token = create_user_session(user_id)
    user_dict = {
        "id": user_id,
        "email": email,
        "name": req.name.strip(),
        "role": assigned_role,
        "created_at": now,
    }
    write_audit_log("auth.register", f"user:{user_id}", f"Role={assigned_role}", request=request, user=user_dict)
    return AuthResponse(access_token=token, user=UserOut(**user_dict))


@router.post(
    "/login",
    response_model=AuthResponse,
    dependencies=[Depends(enforce_auth_rate_limit)],
)
def login_user(req: AuthLoginRequest, request: Request) -> AuthResponse:
    email = req.email.strip().lower()
    with db_session() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if not row or not verify_password(req.password, row["password_hash"]):
        write_audit_log("auth.login_failed", f"email:{email}", "Invalid credentials", request=request)
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    token = create_user_session(row["id"])
    user_dict = {
        "id": row["id"],
        "email": row["email"],
        "name": row["name"],
        "role": row["role"],
        "created_at": row["created_at"],
    }
    write_audit_log("auth.login", f"user:{row['id']}", "Session created", request=request, user=user_dict)
    return AuthResponse(access_token=token, user=UserOut(**user_dict))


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


@router.post("/change-password", response_model=AuthResponse)
def change_password(req: ChangePasswordRequest, request: Request) -> AuthResponse:
    user = require_authenticated_user(request)
    with db_session() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
        if not row or not verify_password(req.current_password, row["password_hash"]):
            raise HTTPException(status_code=401, detail="Current password is incorrect.")
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (hash_password(req.new_password), user["id"]),
        )
    revoke_all_user_sessions(user["id"])
    new_token = create_user_session(user["id"])
    write_audit_log("auth.change_password", f"user:{user['id']}", "Rotated active sessions", request=request, user=user)
    return AuthResponse(access_token=new_token, user=UserOut(**user))


def _send_reset_email_sync(recipient: str, raw_token: str) -> bool:
    settings = get_settings()
    if not settings.smtp_host or not settings.smtp_user or not settings.smtp_password:
        return False
    base_url = settings.frontend_app_url.rstrip("/")
    reset_link = f"{base_url}/forgot-password?email={quote(recipient)}&token={quote(raw_token)}"
    msg = EmailMessage()
    msg["Subject"] = "ReelFactory AI — Password Reset Verification"
    msg["From"] = settings.smtp_from or settings.smtp_user
    msg["To"] = recipient
    msg.set_content(
        "Use the single-use verification code below (valid for 15 minutes) to reset your ReelFactory AI password:\n\n"
        f"Verification Code: {raw_token}\n\n"
        f"Reset Link: {reset_link}\n\n"
        "If you did not request this, you can safely ignore this message."
    )
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=12) as server:
            server.starttls()
            server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(msg)
        return True
    except Exception as exc:
        logger.warning("SMTP password reset delivery failed: %s", exc)
        return False


@router.post(
    "/forgot-password",
    response_model=ForgotPasswordResponse,
    dependencies=[Depends(enforce_ai_rate_limit)],
)
async def forgot_password(req: ForgotPasswordRequest, request: Request) -> ForgotPasswordResponse:
    email = req.email.strip().lower()
    with db_session() as conn:
        row = conn.execute("SELECT id, email FROM users WHERE email = ?", (email,)).fetchone()
    email_sent = False
    if row:
        raw_token, _ = create_password_reset_token(row["id"])
        email_sent = await asyncio.to_thread(_send_reset_email_sync, row["email"], raw_token)
        write_audit_log("auth.forgot_password", f"user:{row['id']}", f"email_sent={email_sent}", request=request)
    if email_sent:
        return ForgotPasswordResponse(
            message="If an account matches this email, password reset instructions have been sent.",
            email_sent=True,
        )
    return ForgotPasswordResponse(
        message="If an account matches this email and SMTP is not configured on the server, ask your workspace Administrator for a 15-minute recovery token.",
        email_sent=False,
    )


@router.post("/admin/reset-token", response_model=AdminResetTokenOut)
def admin_issue_reset_token(
    req: AdminResetTokenRequest,
    request: Request,
    admin: dict = Depends(require_admin_user),
) -> AdminResetTokenOut:
    with db_session() as conn:
        target = conn.execute("SELECT id, email FROM users WHERE id = ?", (req.user_id,)).fetchone()
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")
    raw_token, expires_at = create_password_reset_token(target["id"])
    write_audit_log("admin.issue_reset_token", f"user:{target['id']}", "Issued 15m recovery token", request=request, user=admin)
    return AdminResetTokenOut(email=target["email"], reset_token=raw_token, expires_at=expires_at)


@router.post(
    "/reset-password",
    response_model=AuthResponse,
    dependencies=[Depends(enforce_ai_rate_limit)],
)
def reset_password(req: ResetPasswordRequest, request: Request) -> AuthResponse:
    user = consume_password_reset_token(req.email, req.reset_token)
    if not user:
        raise HTTPException(status_code=400, detail="Reset token is invalid or expired.")
    with db_session() as conn:
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (hash_password(req.new_password), user["id"]),
        )
    revoke_all_user_sessions(user["id"])
    new_token = create_user_session(user["id"])
    write_audit_log("auth.reset_password", f"user:{user['id']}", "Password reset completed", request=request, user=user)
    return AuthResponse(access_token=new_token, user=UserOut(**user))


@router.get("/users", response_model=list[UserOut])
def list_users_admin(_: dict = Depends(require_admin_user)) -> list[UserOut]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT id, email, name, role, created_at FROM users ORDER BY created_at DESC"
        ).fetchall()
    return [UserOut(**dict(r)) for r in rows]


@router.patch("/users/{user_id}/role", response_model=UserOut)
def update_user_role(
    user_id: str,
    req: UserRoleUpdateRequest,
    request: Request,
    admin: dict = Depends(require_admin_user),
) -> UserOut:
    with db_session() as conn:
        target = conn.execute(
            "SELECT id, email, name, role, created_at FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if not target:
            raise HTTPException(status_code=404, detail="User not found.")
        if target["role"] == "admin" and req.role != "admin":
            admins = conn.execute("SELECT COUNT(*) AS cnt FROM users WHERE role = 'admin'").fetchone()
            if admins and int(admins["cnt"]) <= 1:
                raise HTTPException(status_code=400, detail="Cannot demote the last remaining administrator.")
        conn.execute("UPDATE users SET role = ? WHERE id = ?", (req.role, user_id))
        updated = conn.execute(
            "SELECT id, email, name, role, created_at FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    write_audit_log(
        "admin.update_role",
        f"user:{user_id}",
        f"{target['role']} -> {req.role}",
        request=request,
        user=admin,
    )
    return UserOut(**dict(updated))


@router.get("/audit-logs", response_model=list[AuditLogOut])
def list_audit_logs_admin(_: dict = Depends(require_admin_user)) -> list[AuditLogOut]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM audit_logs ORDER BY created_at DESC LIMIT 100"
        ).fetchall()
    return [AuditLogOut(**dict(r)) for r in rows]
