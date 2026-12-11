"""Security, RBAC, user isolation, signed media URL, calendar CRUD, and env validation tests."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app


@pytest.fixture()
def isolated_client(tmp_path: Path, monkeypatch):
    storage_root = tmp_path / "storage"
    db_file = storage_root / "test_saas.db"
    monkeypatch.setenv("STORAGE_DIR", str(storage_root))
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    monkeypatch.setenv("REQUIRE_USER_AUTH", "true")
    monkeypatch.setenv("MEDIA_SIGNING_SECRET", "test-signing-secret-01")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("API_AUTH_TOKEN", raising=False)
    get_settings.cache_clear()

    with TestClient(app) as client:
        yield client

    get_settings.cache_clear()


def test_rbac_user_isolation_password_rotation_and_audit_logs(isolated_client: TestClient):
    # 1. Unauthenticated protected route must return 401 when REQUIRE_USER_AUTH=true
    assert isolated_client.get("/api/projects").status_code == 401

    # 2. First user auto-becomes admin; second and third users become creator
    r1 = isolated_client.post(
        "/api/auth/register",
        json={"name": "Admin User", "email": "admin@example.com", "password": "password123"},
    )
    assert r1.status_code == 200
    assert r1.json()["user"]["role"] == "admin"
    admin_token = r1.json()["access_token"]

    r2 = isolated_client.post(
        "/api/auth/register",
        json={"name": "Creator One", "email": "creator1@example.com", "password": "password123"},
    )
    assert r2.status_code == 200
    assert r2.json()["user"]["role"] == "creator"
    c1_token = r2.json()["access_token"]
    c1_id = r2.json()["user"]["id"]

    r3 = isolated_client.post(
        "/api/auth/register",
        json={"name": "Creator Two", "email": "creator2@example.com", "password": "password123"},
    )
    assert r3.status_code == 200
    c2_token = r3.json()["access_token"]

    # 3. Creator One creates a project & calendar schedule; Creator Two gets 403 on access
    p1 = isolated_client.post(
        "/api/projects",
        headers={"Authorization": f"Bearer {c1_token}"},
        json={"title": "Quantum Dots Reel", "category": "Science"},
    )
    assert p1.status_code == 200
    pid = p1.json()["id"]

    assert (
        isolated_client.get(
            f"/api/projects/{pid}",
            headers={"Authorization": f"Bearer {c2_token}"},
        ).status_code
        == 403
    )
    assert (
        isolated_client.delete(
            f"/api/projects/{pid}",
            headers={"Authorization": f"Bearer {c2_token}"},
        ).status_code
        == 403
    )

    # Admin can access Creator One's project
    assert (
        isolated_client.get(
            f"/api/projects/{pid}",
            headers={"Authorization": f"Bearer {admin_token}"},
        ).status_code
        == 200
    )

    # 4. Calendar CRUD & isolation
    cal = isolated_client.post(
        "/api/calendar",
        headers={"Authorization": f"Bearer {c1_token}"},
        json={
            "project_id": pid,
            "title": "Quantum Dots Launch",
            "scheduled_date": "2026-12-15",
            "slot_label": "10:00 AM",
            "platform": "Instagram Reels",
        },
    )
    assert cal.status_code == 200
    cal_id = cal.json()["id"]
    assert (
        isolated_client.delete(
            f"/api/calendar/{cal_id}",
            headers={"Authorization": f"Bearer {c2_token}"},
        ).status_code
        == 403
    )
    assert (
        isolated_client.delete(
            f"/api/calendar/{cal_id}",
            headers={"Authorization": f"Bearer {c1_token}"},
        ).status_code
        == 200
    )

    # 5. Creator cannot access admin endpoints; Admin can inspect audit logs & update role
    assert (
        isolated_client.get(
            "/api/auth/users",
            headers={"Authorization": f"Bearer {c1_token}"},
        ).status_code
        == 403
    )
    assert (
        isolated_client.get(
            "/api/auth/audit-logs",
            headers={"Authorization": f"Bearer {admin_token}"},
        ).status_code
        == 200
    )
    role_upd = isolated_client.patch(
        f"/api/auth/users/{c1_id}/role",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"role": "admin"},
    )
    assert role_upd.status_code == 200 and role_upd.json()["role"] == "admin"

    # 6. Password rotation revokes prior session token
    pw_res = isolated_client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {c1_token}"},
        json={"current_password": "password123", "new_password": "newstrongpassword456"},
    )
    assert pw_res.status_code == 200
    rotated_token = pw_res.json()["access_token"]
    assert rotated_token != c1_token
    # Old token no longer authenticates
    assert (
        isolated_client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {c1_token}"},
        ).status_code
        == 401
    )
    assert (
        isolated_client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {rotated_token}"},
        ).status_code
        == 200
    )

    # 7. Admin reset-token + reset-password workflow + legacy unowned row isolation + headers
    healthz = isolated_client.get("/healthz")
    assert healthz.status_code == 200 and healthz.json()["status"] == "ok"
    assert healthz.headers.get("x-content-type-options") == "nosniff"
    assert healthz.headers.get("x-frame-options") == "DENY"

    from app.database import db_session, utc_now_iso

    with db_session() as conn:
        conn.execute(
            "INSERT INTO projects (id, user_id, title, category, created_at, updated_at) VALUES (?, NULL, ?, ?, ?, ?)",
            ("legacy-unowned-1", "Legacy Admin Workspace", "Science", utc_now_iso(), utc_now_iso()),
        )
    # Creator Two cannot read or delete legacy unowned projects
    assert (
        isolated_client.get(
            "/api/projects/legacy-unowned-1",
            headers={"Authorization": f"Bearer {c2_token}"},
        ).status_code
        == 403
    )
    # Admin can inspect legacy rows
    assert (
        isolated_client.get(
            "/api/projects/legacy-unowned-1",
            headers={"Authorization": f"Bearer {admin_token}"},
        ).status_code
        == 200
    )

    # Forgot password (neutral message, never leaks tokens) + admin recovery token + password reset
    fp = isolated_client.post("/api/auth/forgot-password", json={"email": "creator2@example.com"})
    assert fp.status_code == 200 and "reset_token" not in fp.json()

    c2_me = isolated_client.get("/api/auth/me", headers={"Authorization": f"Bearer {c2_token}"}).json()
    tok_res = isolated_client.post(
        "/api/auth/admin/reset-token",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"user_id": c2_me["id"]},
    )
    assert tok_res.status_code == 200
    recovery_code = tok_res.json()["reset_token"]

    rp = isolated_client.post(
        "/api/auth/reset-password",
        json={
            "email": "creator2@example.com",
            "reset_token": recovery_code,
            "new_password": "resetStrongPassword99",
        },
    )
    assert rp.status_code == 200
    # Token is single-use
    assert (
        isolated_client.post(
            "/api/auth/reset-password",
            json={
                "email": "creator2@example.com",
                "reset_token": recovery_code,
                "new_password": "anotherPassword123",
            },
        ).status_code
        == 400
    )
    # Login works with new password
    assert (
        isolated_client.post(
            "/api/auth/login",
            json={"email": "creator2@example.com", "password": "resetStrongPassword99"},
        ).status_code
        == 200
    )


def test_signed_media_urls_and_production_env_validation(
    isolated_client: TestClient, monkeypatch
):
    from app.security import create_signed_media_token, verify_signed_media_token

    sig = create_signed_media_token("uploads/sample.png", ttl_seconds=120)
    assert verify_signed_media_token("uploads/sample.png", sig) is True
    assert verify_signed_media_token("uploads/other.png", sig) is False
    assert verify_signed_media_token("uploads/sample.png", "100.bad") is False

    # Write dummy file under isolated storage and verify signed ?sig= serves without bearer token
    uploads = get_settings().uploads_dir
    uploads.mkdir(parents=True, exist_ok=True)
    (uploads / "sample.png").write_bytes(b"signed-media-payload")

    # Without auth or sig -> 401
    assert isolated_client.get("/media/uploads/sample.png").status_code == 401
    # With valid sig -> 200
    ok = isolated_client.get(f"/media/uploads/sample.png?sig={sig}")
    assert ok.status_code == 200 and ok.content == b"signed-media-payload"

    # Production environment fail-fast validation checks
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("REQUIRE_USER_AUTH", "false")
    monkeypatch.delenv("API_AUTH_TOKEN", raising=False)
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="REQUIRE_USER_AUTH"):
        get_settings().validate_environment(strict=True)

    monkeypatch.setenv("REQUIRE_USER_AUTH", "true")
    monkeypatch.setenv("QUEUE_MODE", "cloud_tasks")
    monkeypatch.setenv("GCP_PROJECT_ID", "demo")
    monkeypatch.setenv("CLOUD_RUN_SERVICE_URL", "https://api.example.run.app")
    monkeypatch.delenv("INTERNAL_TASK_SECRET", raising=False)
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="INTERNAL_TASK_SECRET"):
        get_settings().validate_environment(strict=True)
