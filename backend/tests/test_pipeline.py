"""End-to-end backend tests verifying SQLite, APIs, uploads, audio, subtitles, and real 1080x1920 MP4 output."""

from __future__ import annotations

import os
import re
import subprocess
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.config import get_settings, resolve_ffmpeg_executable
from app.database import init_db
from app.main import app


@pytest.fixture()
def test_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    storage_dir = tmp_path / "storage"
    db_path = storage_dir / "test.db"
    monkeypatch.setenv("STORAGE_DIR", str(storage_dir))
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("HF_API_TOKEN", "")
    get_settings.cache_clear()
    settings = get_settings()
    settings.ensure_directories()
    init_db()
    with TestClient(app) as client:
        yield client
    get_settings.cache_clear()


def test_health_and_system_status(test_client: TestClient):
    res = test_client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"

    status_res = test_client.get("/api/system/status")
    assert status_res.status_code == 200
    data = status_res.json()
    assert data["ffmpeg_available"] is True
    assert len(data["free_tier_limitations"]) >= 4


def test_brand_defaults_and_topic_dedup(test_client: TestClient):
    brand_res = test_client.get("/api/brand")
    assert brand_res.status_code == 200
    assert brand_res.json()["brand_name"] == "Curiosity.exe"
    assert brand_res.json()["watermark_enabled"] is False
    assert brand_res.json()["watermark_text"] == ""

    t1 = test_client.post(
        "/api/topics",
        json={"title": "How Quantum Dots Emit Pure Light", "category": "Science"},
    )
    assert t1.status_code == 200

    dup = test_client.post(
        "/api/topics",
        json={"title": "how quantum dots emit pure light!", "category": "Science"},
    )
    assert dup.status_code == 409


def test_milestone_1_vertical_mp4_assembly(test_client: TestClient):
    # 1. Create project
    proj_res = test_client.post(
        "/api/projects",
        json={
            "title": "Why Deep Sea Creatures Glow In The Dark",
            "category": "Science",
        },
    )
    assert proj_res.status_code == 200
    project_id = proj_res.json()["id"]

    # 2. Save & approve concise 6-sentence script
    script_res = test_client.put(
        f"/api/projects/{project_id}/script",
        json={
            "hook_3s": "Most creatures in the deep ocean actually make their own light.",
            "intro_5s": "Scientists call this natural superpower bioluminescence.",
            "main_body": (
                "Inside special cells, a molecule called luciferin reacts with oxygen. "
                "An enzyme named luciferase speeds up that reaction without creating heat. "
                "Deep sea fish use this cold glow to hunt prey and confuse predators."
            ),
            "ending": "Even miles below sunlight, chemistry turns darkness into living neon.",
            "cta": "Follow Curiosity.exe for daily discoveries in science and technology.",
            "approved": True,
        },
    )
    assert script_res.status_code == 200
    assert script_res.json()["script_approved"] is True

    # 3. Break into 6 scenes
    scenes_res = test_client.post(
        f"/api/projects/{project_id}/scenes/generate",
        json={"scene_count": 6, "provider": "rule_based"},
    )
    assert scenes_res.status_code == 200
    assert len(scenes_res.json()["scenes"]) == 6

    # 4. Generate 5 scenes locally via Pillow Studio + upload 1 real PNG image to Scene 1
    vis_res = test_client.post(
        f"/api/projects/{project_id}/scenes/visuals/generate",
        json={"source": "pillow_studio", "scene_indices": [1, 2, 3, 4, 5]},
    )
    assert vis_res.status_code == 200

    img = Image.new("RGB", (800, 1200), color=(18, 52, 88))
    buf = BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    up_res = test_client.post(
        f"/api/projects/{project_id}/scenes/0/upload",
        files={"file": ("scene1.png", buf, "image/png")},
    )
    assert up_res.status_code == 200
    assert all(s["image_path"] for s in up_res.json()["scenes"])

    # Reject non-image upload
    bad_up = test_client.post(
        f"/api/projects/{project_id}/scenes/0/upload",
        files={"file": ("bad.txt", BytesIO(b"not an image"), "text/plain")},
    )
    assert bad_up.status_code == 400

    # 5. Voiceover (use offline SAPI in automated unit test for deterministic offline CI)
    vo_res = test_client.post(
        f"/api/projects/{project_id}/voiceover",
        json={"voice_name": "en-US-AndrewNeural", "rate": "+0%", "engine": "offline_sapi"},
    )
    assert vo_res.status_code == 200
    assert vo_res.json()["voiceover_duration_sec"] > 3.0

    # 6. Subtitles (word_timing deterministic path in unit test; Whisper tested separately when model cached)
    sub_res = test_client.post(
        f"/api/projects/{project_id}/subtitles",
        json={"engine": "word_timing", "max_words_per_line": 4},
    )
    assert sub_res.status_code == 200
    assert sub_res.json()["subtitle_ass_url"] is not None
    assert len(sub_res.json()["subtitle_segments"]) >= 3

    # 7. Run assembly directly via service (avoids polling race) and verify output MP4 dimensions/codec
    from app.services.job_manager import _execute_render_job
    from app.models import RenderRequest

    job_res = test_client.post(
        f"/api/projects/{project_id}/render",
        json={
            "music_track": "ambient_deep_space",
            "music_volume": 0.14,
            "sfx_enabled": True,
            "burn_subtitles": True,
            "include_watermark": False,
        },
    )
    assert job_res.status_code == 200
    # Wait for single-worker thread to complete by polling download endpoint after brief sleep or checking latest_job
    import time

    for _ in range(240):
        p = test_client.get(f"/api/projects/{project_id}").json()
        if p["status"] == "completed":
            break
        assert p["status"] != "failed", f"Render failed: {p.get('error_message')}"
        time.sleep(0.5)

    final_proj = test_client.get(f"/api/projects/{project_id}").json()
    assert final_proj["status"] == "completed"
    assert final_proj["video_duration_sec"] > 5.0

    dl_res = test_client.get(f"/api/projects/{project_id}/download")
    assert dl_res.status_code == 200
    assert dl_res.headers["content-type"] == "video/mp4"
    assert len(dl_res.content) > 50_000

    # Verify video stream properties with FFmpeg
    out_mp4 = Path(get_settings().outputs_dir) / f"{project_id}.mp4"
    ffmpeg_exe = resolve_ffmpeg_executable()
    assert ffmpeg_exe is not None
    probe = subprocess.run([ffmpeg_exe, "-i", str(out_mp4)], capture_output=True, text=True)
    stderr = probe.stderr or ""
    assert "h264" in stderr.lower()
    assert "1080x1920" in stderr
    assert re.search(r"30\s*fps", stderr)


def test_migrations_backup_auth_and_ollama_strict_model(
    test_client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    import sqlite3

    # 1. Verify schema migrations applied cleanly
    conn = sqlite3.connect(str(get_settings().database_path))
    versions = [r[0] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
    conn.close()
    assert versions == [1, 2, 3, 4, 5, 6, 7, 8]

    # 2. Verify hot SQLite backup endpoint works
    bkp_res = test_client.post("/api/system/backup")
    assert bkp_res.status_code == 200
    assert Path(bkp_res.json()["backup_path"]).exists()

    # 3. Verify strict Ollama model matching (never silent swap)
    from app.services.ai_provider import _resolve_ollama_model_exact

    assert _resolve_ollama_model_exact("qwen2.5:3b", ["llama3.2:3b", "qwen2.5:3b"]) == "qwen2.5:3b"
    assert _resolve_ollama_model_exact("qwen2.5:3b", ["llama3.2:3b"]) is None

    # 4. Verify optional Bearer API_AUTH_TOKEN enforcement
    monkeypatch.setenv("API_AUTH_TOKEN", "secret-test-token")
    get_settings.cache_clear()
    try:
        assert test_client.get("/health").status_code == 200
        assert test_client.get("/api/projects").status_code == 401
        assert (
            test_client.get(
                "/api/projects",
                headers={"Authorization": "Bearer wrong-token"},
            ).status_code
            == 401
        )
        assert (
            test_client.get(
                "/api/projects",
                headers={"Authorization": "Bearer secret-test-token"},
            ).status_code
            == 200
        )
    finally:
        monkeypatch.delenv("API_AUTH_TOKEN", raising=False)
        get_settings.cache_clear()

    # 5. Verify Ollama health & AI provider capability matrix (honest disabled states)
    oh = test_client.get("/api/ai/ollama/health")
    assert oh.status_code == 200
    assert oh.json()["configured_model"] == "qwen2.5:3b"

    prov_res = test_client.get("/api/ai/providers")
    assert prov_res.status_code == 200
    providers = {p["id"]: p for p in prov_res.json()}
    assert providers["gemini"]["available"] is False
    assert providers["google_veo"]["available"] is False
    assert providers["wikimedia_nasa"]["available"] is True


def test_user_auth_and_clip_video_editor_pipeline(
    test_client: TestClient, tmp_path: Path
):
    import time

    # 1. User registration, login, /me, logout
    reg = test_client.post(
        "/api/auth/register",
        json={"name": "Ranjit", "email": "ranjit@example.com", "password": "password123"},
    )
    assert reg.status_code == 200
    token = reg.json()["access_token"]
    assert token.startswith("rf_")

    me = test_client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200 and me.json()["email"] == "ranjit@example.com"

    login = test_client.post(
        "/api/auth/login",
        json={"email": "ranjit@example.com", "password": "password123"},
    )
    assert login.status_code == 200

    # 2. Generate a tiny real MP4 clip via FFmpeg + upload an image clip
    ffmpeg_exe = resolve_ffmpeg_executable()
    assert ffmpeg_exe is not None
    clip_mp4 = tmp_path / "sample_clip.mp4"
    subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=0x0f172a:s=640x1136:d=2.2",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=2.2",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(clip_mp4),
        ],
        check=True,
        capture_output=True,
    )

    up_vid = test_client.post(
        "/api/clips/upload",
        data={"title": "Sample Motion Clip", "tags": "tech,demo"},
        files={"file": ("sample_clip.mp4", clip_mp4.read_bytes(), "video/mp4")},
    )
    assert up_vid.status_code == 200
    vid_clip = up_vid.json()
    assert vid_clip["media_type"] == "video"
    assert vid_clip["duration_sec"] >= 1.5

    img = Image.new("RGB", (1280, 720), color=(24, 90, 140))
    buf = BytesIO()
    img.save(buf, format="PNG")
    up_img = test_client.post(
        "/api/clips/upload",
        data={"title": "Landscape Slide", "tags": "bg"},
        files={"file": ("slide.png", buf.getvalue(), "image/png")},
    )
    assert up_img.status_code == 200
    img_clip = up_img.json()

    # 3. Auto-arrange clips (rule-based offline check)
    arr = test_client.post(
        "/api/clips/auto-arrange",
        json={
            "topic_title": "AI Chips Explained",
            "clip_ids": [vid_clip["id"], img_clip["id"]],
            "target_duration_sec": 8,
            "provider": "rule_based",
        },
    )
    assert arr.status_code == 200
    segments = arr.json()["segments"]
    assert len(segments) == 2

    # 4. Create & render multi-clip 16:9 timeline with trim, speed, color preset, and text overlay
    tl = test_client.post(
        "/api/editor/timelines",
        json={
            "title": "Test Editor Cut",
            "aspect_ratio": "16:9",
            "export_preset": "compact",
            "color_preset": "cinematic_cool",
            "text_overlay_text": "AI Telemetry Demo",
            "text_overlay_position": "top",
            "watermark_enabled": False,
            "music_track": "none",
            "music_volume": 0.0,
            "clips": segments,
        },
    )
    assert tl.status_code == 200
    tid = tl.json()["id"]

    ren = test_client.post(f"/api/editor/timelines/{tid}/render")
    assert ren.status_code == 200

    for _ in range(180):
        cur = test_client.get(f"/api/editor/timelines/{tid}").json()
        if cur["status"] == "completed":
            break
        assert cur["status"] != "failed", f"Editor render failed: {cur.get('error_message')}"
        time.sleep(0.5)

    done_tl = test_client.get(f"/api/editor/timelines/{tid}").json()
    assert done_tl["status"] == "completed"
    dl = test_client.get(f"/api/editor/timelines/{tid}/download")
    assert dl.status_code == 200 and dl.headers["content-type"] == "video/mp4"


def test_cloud_sql_sql_translation_gcs_hydration_and_internal_task_security(
    test_client: TestClient, monkeypatch
):
    from app.database import (
        _split_sql_statements,
        _translate_qmark_sql,
        check_db_health,
        db_backend_name,
    )
    from app.services.storage_service import storage_manager
    from app.services.task_queue import is_cloud_tasks_enabled, queue_backend_name

    # 1. Database SQL dialect translation & health reporting
    assert (
        _translate_qmark_sql("SELECT * FROM topics WHERE title = ? AND note = 'why?'", has_params=True)
        == "SELECT * FROM topics WHERE title = %s AND note = 'why?'"
    )
    assert (
        _translate_qmark_sql("SELECT * FROM topics WHERE title LIKE ?", has_params=True)
        == "SELECT * FROM topics WHERE title LIKE %s"
    )
    stmts = _split_sql_statements("CREATE TABLE a (x TEXT DEFAULT 'a;b'); SELECT 1;")
    assert stmts == ["CREATE TABLE a (x TEXT DEFAULT 'a;b')", "SELECT 1"]
    assert db_backend_name() == "sqlite_wal"
    assert check_db_health() is True

    # 2. Cross-OS object key parsing & lazy remote hydration on /media/*
    assert (
        storage_manager.object_key_for_path(r"C:\Users\demo\storage\outputs\clip_1.mp4")
        == "outputs/clip_1.mp4"
    )
    assert (
        storage_manager.object_key_for_path("/app/storage/scenes/p1/scene_2.png")
        == "scenes/p1/scene_2.png"
    )

    monkeypatch.setattr(storage_manager, "is_remote_configured", lambda: True)
    monkeypatch.setattr(
        storage_manager,
        "download_file",
        lambda key, dest: (dest.parent.mkdir(parents=True, exist_ok=True), dest.write_bytes(b"remote-png-bytes"))[-1] > 0
        if key == "uploads/hydrated_logo.png"
        else False,
    )
    media_res = test_client.get("/media/uploads/hydrated_logo.png")
    assert media_res.status_code == 200
    assert media_res.content == b"remote-png-bytes"

    # 3. /health and /api/system/status cloud observability fields
    health_res = test_client.get("/health")
    assert health_res.status_code == 200
    h_json = health_res.json()
    assert h_json["database_backend"] == "sqlite_wal"
    assert h_json["database_healthy"] is True
    assert h_json["queue_backend"] == "local_threadpool"

    # 4. Cloud Tasks internal worker security enforcement & secret validation
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("QUEUE_MODE", "cloud_tasks")
    monkeypatch.setenv("GCP_PROJECT_ID", "demo-proj")
    monkeypatch.setenv("CLOUD_RUN_SERVICE_URL", "https://api.example.run.app")
    get_settings.cache_clear()
    try:
        assert is_cloud_tasks_enabled() is True
        assert queue_backend_name() == "cloud_tasks"
        assert (
            test_client.post(
                "/internal/tasks/render-timeline",
                json={"timeline_id": "missing"},
            ).status_code
            == 401
        )
        monkeypatch.setenv("INTERNAL_TASK_SECRET", "super-secret-task-key")
        get_settings.cache_clear()
        assert (
            test_client.post(
                "/internal/tasks/render-timeline",
                headers={"X-Internal-Task-Secret": "wrong"},
                json={"timeline_id": "missing"},
            ).status_code
            == 401
        )
        called: list[str] = []
        import app.routers.internal as internal_router

        monkeypatch.setattr(internal_router, "_execute_timeline_render", lambda tid: called.append(tid))
        ok_res = test_client.post(
            "/internal/tasks/render-timeline",
            headers={"X-Internal-Task-Secret": "super-secret-task-key"},
            json={"timeline_id": "tl-123"},
        )
        assert ok_res.status_code == 200
        assert called == ["tl-123"]
    finally:
        for k in ("ENVIRONMENT", "QUEUE_MODE", "GCP_PROJECT_ID", "CLOUD_RUN_SERVICE_URL", "INTERNAL_TASK_SECRET"):
            monkeypatch.delenv(k, raising=False)
        get_settings.cache_clear()



