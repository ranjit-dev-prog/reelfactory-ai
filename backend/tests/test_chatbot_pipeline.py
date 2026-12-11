"""End-to-end automated tests for unified 4-stage Chatbot Reel pipeline, CORS, health, and 9:16 MP4 verification."""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings, resolve_ffmpeg_executable, resolve_ffprobe_executable
from app.main import app


@pytest.fixture()
def chatbot_client(tmp_path: Path, monkeypatch):
    storage_root = tmp_path / "storage"
    db_file = storage_root / "test_chatbot.db"
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("STORAGE_DIR", str(storage_root))
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    monkeypatch.setenv("REQUIRE_USER_AUTH", "false")
    monkeypatch.setenv("ENABLE_LOCAL_WHISPER", "false")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("API_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("HF_API_TOKEN", raising=False)
    monkeypatch.delenv("GCS_BUCKET", raising=False)
    monkeypatch.delenv("GCS_BUCKET_NAME", raising=False)

    # Mock external network calls (Ollama, Wikipedia, NASA, Wikimedia, Edge-TTS)
    # so the test executes real local script synthesis, Pillow visuals, FFmpeg TTS/render, and subtitles.
    async def _no_ollama(*_args, **_kwargs):
        return False, None

    async def _no_wiki(*_args, **_kwargs):
        from app.services.ai_provider import AIProviderError

        raise AIProviderError("Offline test mode")

    async def _no_remote_img(*_args, **_kwargs):
        return None

    async def _fast_offline_tts(cleaned_text: str, _voice: str, _rate: str, output_mp3: Path):
        from app.services.tts_service import _synthesize_ffmpeg_fallback_mp3

        # Keep test duration snappy (~4s) while exercising real FFmpeg MP3 generation
        return _synthesize_ffmpeg_fallback_mp3(" ".join(cleaned_text.split()[:10]), "+0%", output_mp3)

    monkeypatch.setattr("app.services.script_service.probe_ollama", _no_ollama)
    monkeypatch.setattr("app.services.script_service._synthesize_from_wikipedia", _no_wiki)
    monkeypatch.setattr("app.services.visual_service.fetch_nasa_image", _no_remote_img)
    monkeypatch.setattr("app.services.visual_service.fetch_wikimedia_image", _no_remote_img)
    monkeypatch.setattr("app.services.visual_service.fetch_pexels_image", _no_remote_img)
    monkeypatch.setattr("app.services.tts_service._synthesize_edge_tts", _fast_offline_tts)

    get_settings.cache_clear()
    with TestClient(app) as client:
        yield client
    get_settings.cache_clear()


def test_health_and_cloud_run_cors(chatbot_client: TestClient):
    r_root_health = chatbot_client.get("/health")
    assert r_root_health.status_code == 200
    assert r_root_health.json()["status"] == "ok"

    r_sys_health = chatbot_client.get("/api/system/health")
    assert r_sys_health.status_code == 200
    assert r_sys_health.json()["status"] == "ok"
    assert r_sys_health.json()["ffmpeg_available"] is True

    # Verify CORS allows free tunnel URLs (* / trycloudflare), Netlify, Vercel, Cloud Run, and localhost:3000
    for origin in (
        "http://localhost:3000",
        "https://free-demo-tunnel.trycloudflare.com",
        "https://reelfactory-ai.netlify.app",
        "https://preview-app.vercel.app",
        "https://reelfactory-web-abc.a.run.app",
    ):
        opt = chatbot_client.options(
            "/api/pipeline/generate",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Content-Type",
            },
        )
        assert opt.status_code in (200, 204)
        assert opt.headers.get("access-control-allow-origin") in (origin, "*")


def test_chatbot_pipeline_generate_poll_and_ffprobe_vertical_mp4(
    chatbot_client: TestClient, tmp_path: Path
):
    t0 = time.monotonic()
    gen = chatbot_client.post(
        "/api/pipeline/generate",
        json={
            "prompt": "Test mystery reel",
            "tone": "Suspense",
            "duration_seconds": 15,
            "voice_name": "en-US-AndrewNeural",
        },
    )
    elapsed_ms = (time.monotonic() - t0) * 1000.0
    assert gen.status_code == 200
    assert elapsed_ms < 300, f"Expected <300ms non-blocking response, took {elapsed_ms:.1f}ms"
    created = gen.json()
    assert created["status"] == "queued"
    job_id = created["job_id"]
    assert job_id

    observed_statuses: list[str] = ["queued"]
    final_job: dict | None = None
    deadline = time.monotonic() + 90.0

    while time.monotonic() < deadline:
        poll = chatbot_client.get(f"/api/pipeline/jobs/{job_id}")
        assert poll.status_code == 200
        payload = poll.json()
        st = payload["status"]
        if not observed_statuses or observed_statuses[-1] != st:
            observed_statuses.append(st)
        if st == "completed":
            final_job = payload
            break
        if st == "failed":
            pytest.fail(f"Chatbot pipeline failed: {payload.get('error_message')}")
        time.sleep(0.08)

    assert final_job is not None, f"Timed out polling job {job_id}; saw statuses: {observed_statuses}"
    assert final_job["progress"] == 100
    assert [s["status"] for s in final_job["stages"]] == [
        "completed",
        "completed",
        "completed",
        "completed",
    ]

    # Verify script, audio, visual clips, and final video artifacts
    assert final_job["script"] and len(final_job["script"]["full_narration"]) > 20
    assert len(final_job["clips"]) >= 3
    assert final_job["audio_url"]
    assert final_job["video_url"]

    audio_resp = chatbot_client.get(final_job["audio_url"])
    assert audio_resp.status_code == 200
    assert len(audio_resp.content) > 500

    first_clip_url = final_job["clips"][0]["image_url"]
    assert first_clip_url
    clip_resp = chatbot_client.get(first_clip_url)
    assert clip_resp.status_code == 200
    assert len(clip_resp.content) > 5000

    video_resp = chatbot_client.get(final_job["video_url"])
    assert video_resp.status_code == 200
    assert "video/mp4" in video_resp.headers.get("content-type", "")
    assert len(video_resp.content) > 20_000

    downloaded_mp4 = tmp_path / "downloaded_reel.mp4"
    downloaded_mp4.write_bytes(video_resp.content)
    assert downloaded_mp4.stat().st_size > 20_000

    # Verify 9:16 vertical video geometry using ffprobe (or ffmpeg -i on Windows imageio-ffmpeg bundles)
    ffmpeg_exe = resolve_ffmpeg_executable()
    ffprobe_exe = resolve_ffprobe_executable(ffmpeg_exe=ffmpeg_exe)
    if ffprobe_exe:
        probe = subprocess.run(
            [
                ffprobe_exe,
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height,codec_name",
                "-of",
                "json",
                str(downloaded_mp4),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        info = json.loads(probe.stdout)
        stream = info["streams"][0]
        assert stream["width"] == 1080
        assert stream["height"] == 1920
    else:
        assert ffmpeg_exe, "Expected ffmpeg executable to probe output dimensions."
        probe_ff = subprocess.run(
            [ffmpeg_exe, "-i", str(downloaded_mp4)],
            capture_output=True,
            text=True,
        )
        assert "1080x1920" in probe_ff.stderr, (
            f"Expected 1080x1920 vertical stream in ffmpeg output, got:\n{probe_ff.stderr[-600:]}"
        )
