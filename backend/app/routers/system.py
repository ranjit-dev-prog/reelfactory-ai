"""System diagnostics, free-tier transparency, and storage hygiene endpoints."""

from __future__ import annotations

import importlib.util

from fastapi import APIRouter

from app.config import (
    get_settings,
    resolve_ffmpeg_executable,
    resolve_ffprobe_executable,
)
from app.models import FreeTierNotice, SystemStatusResponse
from app.services.ai_provider import probe_ollama
from app.services.project_repo import cleanup_old_temp_files

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/status", response_model=SystemStatusResponse)
async def get_system_status() -> SystemStatusResponse:
    settings = get_settings()
    ffmpeg_exe = resolve_ffmpeg_executable(settings.ffmpeg_path_override)
    ffprobe_exe = resolve_ffprobe_executable(settings.ffprobe_path_override, ffmpeg_exe)
    ollama_ok, ollama_models = await probe_ollama()

    edge_ok = importlib.util.find_spec("edge_tts") is not None
    sapi_ok = importlib.util.find_spec("pyttsx3") is not None
    whisper_ok = importlib.util.find_spec("faster_whisper") is not None

    notices = [
        FreeTierNotice(
            service="Google Gemini API (Free Tier)",
            status="Configured" if settings.gemini_api_key else "Not Configured (Optional)",
            free_tier_limit="Subject to Google AI Studio RPM/RPD quotas; free-tier prompts may be used by Google per terms.",
            notes="Optional: Set GEMINI_API_KEY in backend/.env for cloud LLM script & topic generation.",
        ),
        FreeTierNotice(
            service="Local Ollama LLM",
            status=f"Connected ({len(ollama_models)} model(s))" if ollama_ok else "Not Running",
            free_tier_limit="100% free & offline; limited by local 8 GB RAM (use 3B quantized models like qwen2.5:3b).",
            notes="Zero API costs and full privacy when Ollama is running locally.",
        ),
        FreeTierNotice(
            service="Wikipedia / NASA / Wikimedia Commons APIs",
            status="Available (No API Key Required)",
            free_tier_limit="Fair-use public rate limits; requires internet connection & attribution for CC media.",
            notes="Used for factual topic grounding and free stock imagery when no paid image API is configured.",
        ),
        FreeTierNotice(
            service="Edge TTS (Neural Voiceover)",
            status="Installed" if edge_ok else "Missing",
            free_tier_limit="Free Microsoft Edge read-aloud endpoint; requires internet, no SLA. Falls back to offline Windows SAPI.",
            notes="Supports multiple English neural voices and speed control with MP3 export.",
        ),
        FreeTierNotice(
            service="faster-whisper (CPU int8 Subtitles)",
            status="Installed" if whisper_ok else "Missing",
            free_tier_limit="100% local & free; first run downloads ~75 MB tiny.en model. Falls back to TTS word timings.",
            notes="Optimized for 8 GB RAM CPU-only laptops (no GPU needed).",
        ),
        FreeTierNotice(
            service="Hugging Face Inference Images (Optional)",
            status="Configured" if settings.hf_api_token else "Not Configured (Optional)",
            free_tier_limit="Strict monthly free inference credit & rate limits; cold-start waits possible.",
            notes="Optional: Local Pillow Studio Renderer and NASA/Wikimedia work with zero tokens.",
        ),
    ]

    return SystemStatusResponse(
        app_name=settings.app_name,
        ffmpeg_available=ffmpeg_exe is not None,
        ffmpeg_path=ffmpeg_exe,
        ffprobe_available=ffprobe_exe is not None,
        gemini_configured=bool(settings.gemini_api_key),
        gemini_model=settings.gemini_model,
        ollama_reachable=ollama_ok,
        ollama_models=ollama_models,
        hf_configured=bool(settings.hf_api_token),
        edge_tts_installed=edge_ok,
        offline_tts_available=sapi_ok,
        faster_whisper_installed=whisper_ok,
        whisper_model=settings.whisper_model,
        free_tier_limitations=notices,
    )


@router.post("/cleanup")
def run_temp_cleanup() -> dict[str, int]:
    removed = cleanup_old_temp_files()
    return {"removed_temp_items": removed}
