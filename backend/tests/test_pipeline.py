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

    for _ in range(120):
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
