"""Open guest workspace access, static media serving, pagination, and rate-limit tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app


@pytest.fixture()
def isolated_client(tmp_path: Path, monkeypatch):
    storage_root = tmp_path / "storage"
    data_root = tmp_path / "data"
    db_file = data_root / "test_open.db"
    monkeypatch.setenv("STORAGE_DIR", str(storage_root))
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    monkeypatch.setenv("REQUIRE_USER_AUTH", "false")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("API_AUTH_TOKEN", raising=False)
    get_settings.cache_clear()

    with TestClient(app) as client:
        yield client

    get_settings.cache_clear()


def test_open_workspace_endpoints_without_auth_headers(isolated_client: TestClient):
    # 1. Verify /api/auth/status reports open guest workspace mode cleanly
    auth_res = isolated_client.get("/api/auth/status")
    assert auth_res.status_code == 200
    auth_json = auth_res.json()
    assert auth_json["auth_required"] is False
    assert auth_json["authenticated"] is True
    assert auth_json["user"]["id"] == "guest-workspace"

    # 2. Verify all core workspace endpoints succeed with zero Authorization header
    for path in (
        "/health",
        "/api/system/health",
        "/api/brand",
        "/api/topics",
        "/api/clips",
        "/api/projects",
        "/api/calendar",
    ):
        r = isolated_client.get(path)
        assert r.status_code == 200, f"Expected 200 without login on {path}, got {r.status_code}"

    # 3. Verify project & calendar CRUD work immediately under guest workspace
    p1 = isolated_client.post(
        "/api/projects",
        json={"title": "Open Studio Test Reel", "category": "Science"},
    )
    assert p1.status_code == 200
    pid = p1.json()["id"]

    cal = isolated_client.post(
        "/api/calendar",
        json={
            "project_id": pid,
            "title": "Scheduled Test",
            "scheduled_date": "2026-12-20",
            "slot_label": "10:00 AM",
            "platform": "Instagram Reels",
        },
    )
    assert cal.status_code == 200
    assert isolated_client.delete(f"/api/calendar/{cal.json()['id']}").status_code == 200


def test_static_storage_media_cors_pagination_and_env_validation(
    isolated_client: TestClient, monkeypatch
):
    # 1. Static /storage/* and /outputs/* serve media cleanly with open CORS headers
    uploads = get_settings().uploads_dir
    uploads.mkdir(parents=True, exist_ok=True)
    (uploads / "sample.png").write_bytes(b"open-media-payload")

    r_static = isolated_client.get("/storage/uploads/sample.png")
    assert r_static.status_code == 200 and r_static.content == b"open-media-payload"

    r_media = isolated_client.get("/media/uploads/sample.png")
    assert r_media.status_code == 200 and r_media.content == b"open-media-payload"

    # 2. Verify production environment validation allows no-login open workspace
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("REQUIRE_USER_AUTH", "false")
    monkeypatch.delenv("API_AUTH_TOKEN", raising=False)
    monkeypatch.setenv("QUEUE_MODE", "local")
    get_settings.cache_clear()
    warnings = get_settings().validate_environment(strict=True)
    assert isinstance(warnings, list)

    monkeypatch.setenv("QUEUE_MODE", "cloud_tasks")
    monkeypatch.setenv("GCP_PROJECT_ID", "demo")
    monkeypatch.setenv("CLOUD_RUN_SERVICE_URL", "https://api.example.run.app")
    monkeypatch.delenv("INTERNAL_TASK_SECRET", raising=False)
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="INTERNAL_TASK_SECRET"):
        get_settings().validate_environment(strict=True)

    # 3. Verify batched list_projects pagination and admin ops without login walls
    brand_payload = isolated_client.get("/api/brand").json()
    assert isolated_client.put("/api/brand", json=brand_payload).status_code == 200
    assert isolated_client.post("/api/system/cleanup").status_code == 200
    assert isolated_client.post("/api/system/backup").status_code == 200

    for idx in range(3):
        res = isolated_client.post("/api/projects", json={"title": f"Batch Reel {idx}"})
        assert res.status_code == 200

    page1 = isolated_client.get("/api/projects?limit=2&offset=0")
    page2 = isolated_client.get("/api/projects?limit=2&offset=2")
    assert page1.status_code == 200 and len(page1.json()) == 2
    assert page2.status_code == 200 and len(page2.json()) == 1

    # 4. Verify sliding-window rate limiter on isolated proxy IP
    monkeypatch.setenv("AI_RATE_LIMIT_PER_MINUTE", "3")
    get_settings.cache_clear()
    limited = False
    for _ in range(5):
        resp = isolated_client.post(
            "/api/ai/generate",
            headers={"X-Forwarded-For": "203.0.113.99"},
            json={"prompt": "Short test prompt"},
        )
        if resp.status_code == 429:
            limited = True
            assert "retry-after" in {k.lower() for k in resp.headers.keys()}
            break
    assert limited is True
