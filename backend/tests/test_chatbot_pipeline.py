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
    deadline = time.monotonic() + 180.0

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
        time.sleep(0.25)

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
    assert final_job["video_url"] == f"/storage/outputs/{job_id}.mp4"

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

    # Verify topic / voice alias request payload validation cleanly
    from app.models import ChatbotGenerateRequest

    alias_req = ChatbotGenerateRequest(
        topic="Why sleep repairs memory",
        tone="Viral Hook",
        voice="Male Deep",
        duration_seconds=30,
    )
    assert alias_req.prompt == "Why sleep repairs memory"
    assert alias_req.voice_name == "Male Deep"

    # Verify 9:16 vertical H.264/AAC video geometry using ffprobe (or ffmpeg -i on Windows)
    ffmpeg_exe = resolve_ffmpeg_executable()
    ffprobe_exe = resolve_ffprobe_executable(ffmpeg_exe=ffmpeg_exe)
    if ffprobe_exe:
        probe = subprocess.run(
            [
                ffprobe_exe,
                "-v",
                "error",
                "-show_entries",
                "stream=codec_type,codec_name,width,height",
                "-of",
                "json",
                str(downloaded_mp4),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        info = json.loads(probe.stdout)
        v_streams = [s for s in info["streams"] if s.get("codec_type") == "video"]
        a_streams = [s for s in info["streams"] if s.get("codec_type") == "audio"]
        assert v_streams and v_streams[0]["width"] == 1080 and v_streams[0]["height"] == 1920
        assert a_streams and a_streams[0]["codec_name"] == "aac"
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


def test_gemini_structured_validation_and_music_mapping(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    import app.services.chatbot_pipeline as cp
    from app.models import GeminiScriptResponseSchema
    from app.services.ai_provider import AIProviderError
    from app.services.script_service import generate_script

    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-gemini-key")
    get_settings.cache_clear()

    valid_json = json.dumps(
        {
            "title": "Why Quantum Computers Cheat Probability",
            "hook_3s": "Ordinary chips guess one path at a time.",
            "intro_5s": "Quantum qubits explore countless states together through interference.",
            "main_body": "Instead of testing passwords sequentially, amplitude amplification boosts right answers while canceling wrong routes cleanly.",
            "ending": "Quantum speedups come from wave interference, not brute force.",
            "cta": "Follow Curiosity.exe for daily tech breakdowns.",
            "on_screen_text": "Quantum Interference Explained",
            "suggested_music_style": "futuristic electronic synth",
            "factual_notes": "Explains Grover-style quantum interference accurately.",
            "caption_text": "How quantum computers really find answers.",
            "hashtags": ["#Quantum", "#AI", "#Tech"],
        }
    )

    class FakeModels:
        def __init__(self, payload_text: str):
            self.payload_text = payload_text

        def generate_content(self, **_kwargs):
            return SimpleNamespace(text=self.payload_text)

    class FakeClient:
        def __init__(self, payload_text: str):
            self.models = FakeModels(payload_text)

    import sys
    import types

    fake_genai_mod = types.ModuleType("google.genai")
    fake_types_mod = types.ModuleType("google.genai.types")
    fake_types_mod.GenerateContentConfig = lambda **kw: kw
    fake_genai_mod.types = fake_types_mod
    fake_genai_mod.Client = lambda **_kw: FakeClient(valid_json)
    fake_google = types.ModuleType("google")
    fake_google.genai = fake_genai_mod

    monkeypatch.setitem(sys.modules, "google", fake_google)
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai_mod)
    monkeypatch.setitem(sys.modules, "google.genai.types", fake_types_mod)

    res = asyncio.run(
        generate_script("Quantum interference", "AI", target_duration_sec=30, provider="gemini")
    )
    assert res.title == "Why Quantum Computers Cheat Probability"
    assert res.on_screen_text == "Quantum Interference Explained"
    assert res.suggested_music_style == "minimal_synth_pulse"
    assert res.engine_used.startswith("gemini:")

    # Invalid/incomplete Gemini JSON must fail structured schema validation rather than silent bad data
    fake_genai_mod.Client = lambda **_kw: FakeClient('{"title": "Bad"}')
    with pytest.raises(AIProviderError, match="schema validation"):
        asyncio.run(
            generate_script("Quantum interference", "AI", target_duration_sec=30, provider="gemini")
        )
    get_settings.cache_clear()


def test_stage_failure_retry_preserves_completed_stages(
    chatbot_client: TestClient, monkeypatch
):
    import app.services.chatbot_pipeline as cp

    counters = {"script": 0, "audio": 0, "clips": 0, "render": 0}
    captured_on_screen_text: list[str] = []

    orig_script = cp.generate_script
    orig_vo = cp.generate_voiceover
    orig_visual = cp.acquire_scene_visual
    orig_assemble = cp.assemble_vertical_reel

    async def spy_script(*args, **kwargs):
        counters["script"] += 1
        return await orig_script(*args, **kwargs)

    async def spy_vo(*args, **kwargs):
        counters["audio"] += 1
        return await orig_vo(*args, **kwargs)

    async def spy_visual(*args, **kwargs):
        counters["clips"] += 1
        return await orig_visual(*args, **kwargs)

    def flaky_assemble(*args, **kwargs):
        counters["render"] += 1
        captured_on_screen_text.append(str(kwargs.get("on_screen_text") or ""))
        if counters["render"] == 1:
            raise RuntimeError("Simulated transient FFmpeg error in Stage 4")
        return orig_assemble(*args, **kwargs)

    monkeypatch.setattr(cp, "generate_script", spy_script)
    monkeypatch.setattr(cp, "generate_voiceover", spy_vo)
    monkeypatch.setattr(cp, "acquire_scene_visual", spy_visual)
    monkeypatch.setattr(cp, "assemble_vertical_reel", flaky_assemble)

    gen = chatbot_client.post(
        "/api/pipeline/generate",
        json={
            "prompt": "Why deep sea creatures glow",
            "tone": "Educational",
            "duration_seconds": 15,
            "voice_name": "en-US-AndrewNeural",
            "voice_rate": "+10%",
        },
    )
    assert gen.status_code == 200
    job_id = gen.json()["job_id"]

    # Wait for intentional Stage 4 failure
    failed_payload = None
    deadline = time.monotonic() + 90.0
    while time.monotonic() < deadline:
        st = chatbot_client.get(f"/api/pipeline/jobs/{job_id}").json()
        if st["status"] == "failed":
            failed_payload = st
            break
        time.sleep(0.08)

    assert failed_payload is not None
    assert [s["status"] for s in failed_payload["stages"]] == [
        "completed",
        "completed",
        "completed",
        "failed",
    ]
    saved_clip_count = counters["clips"]
    assert counters["script"] == 1
    assert counters["audio"] == 1
    assert saved_clip_count >= 3

    # Retry failed job: completed Stages 1, 2, 3 must NOT re-execute
    t0 = time.monotonic()
    retry_resp = chatbot_client.post(f"/api/pipeline/jobs/{job_id}/retry")
    assert (time.monotonic() - t0) * 1000.0 < 300
    assert retry_resp.status_code == 200
    assert retry_resp.json()["job_id"] == job_id

    completed_payload = None
    last_st = {}
    deadline = time.monotonic() + 150.0
    while time.monotonic() < deadline:
        st = chatbot_client.get(f"/api/pipeline/jobs/{job_id}").json()
        last_st = st
        if st["status"] == "completed":
            completed_payload = st
            break
        if st["status"] == "failed":
            pytest.fail(f"Retry failed unexpectedly: {st.get('error_message')}")
        time.sleep(0.15)

    assert completed_payload is not None, f"Retry poll timed out; last state: {last_st}"
    assert [s["status"] for s in completed_payload["stages"]] == [
        "completed",
        "completed",
        "completed",
        "completed",
    ]
    assert counters["script"] == 1
    assert counters["audio"] == 1
    assert counters["clips"] == saved_clip_count
    assert counters["render"] == 2
    assert any(txt for txt in captured_on_screen_text)
    assert completed_payload["video_url"]
    assert chatbot_client.get(completed_payload["video_url"]).status_code == 200
