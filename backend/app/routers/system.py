"""System diagnostics, free-tier transparency, and storage hygiene endpoints."""

from __future__ import annotations

import importlib.util

from fastapi import APIRouter, Depends, Request

from app.config import (
    get_settings,
    resolve_ffmpeg_executable,
    resolve_ffprobe_executable,
)
from app.database import backup_database, check_db_health, db_backend_name
from app.models import FreeTierNotice, OllamaHealthResponse, SystemStatusResponse
from app.security import require_admin_when_user_auth_enabled, write_audit_log
from app.services.ai_provider import probe_ollama_detailed
from app.services.project_repo import cleanup_old_temp_files
from app.services.storage_service import storage_manager
from app.services.task_queue import queue_backend_name

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/health")
def system_health():
    settings = get_settings()
    ffmpeg_exe = resolve_ffmpeg_executable(settings.ffmpeg_path_override)
    backend = db_backend_name()
    db_ok = True if backend != "sqlite_wal" else check_db_health()
    return {
        "status": "ok",
        "database": "connected" if db_ok else "error",
        "database_backend": backend,
        "ffmpeg_available": bool(ffmpeg_exe),
        "queue_backend": queue_backend_name(),
    }


@router.get("/ollama/health", response_model=OllamaHealthResponse)
async def get_ollama_health() -> OllamaHealthResponse:
    info = await probe_ollama_detailed()
    return OllamaHealthResponse(
        reachable=bool(info["reachable"]),
        configured_model=str(info["configured_model"]),
        model_available=bool(info["model_available"]),
        installed_models=list(info["installed_models"]),
        version=info.get("version"),
        recommended_model="qwen2.5:3b",
        error=info.get("error"),
    )


@router.get("/status", response_model=SystemStatusResponse)
async def get_system_status() -> SystemStatusResponse:
    settings = get_settings()
    ffmpeg_exe = resolve_ffmpeg_executable(settings.ffmpeg_path_override)
    ffprobe_exe = resolve_ffprobe_executable(settings.ffprobe_path_override, ffmpeg_exe)
    ollama_info = await probe_ollama_detailed()
    ollama_ok = bool(ollama_info["reachable"])
    ollama_models = list(ollama_info["installed_models"])
    ollama_model_ready = bool(ollama_info["model_available"])

    edge_ok = importlib.util.find_spec("edge_tts") is not None
    sapi_ok = importlib.util.find_spec("pyttsx3") is not None
    whisper_ok = importlib.util.find_spec("faster_whisper") is not None

    ollama_status = (
        f"Ready ({settings.ollama_model})"
        if ollama_ok and ollama_model_ready
        else (
            f"Connected (Missing model: {settings.ollama_model})"
            if ollama_ok
            else "Not Running"
        )
    )

    notices = [
        FreeTierNotice(
            service="Google Gemini API (Free Tier)",
            status="Configured" if settings.gemini_api_key else "Not Configured (Optional)",
            free_tier_limit="Subject to Google AI Studio RPM/RPD quotas; free-tier prompts may be used by Google per terms.",
            notes="Optional: Set GEMINI_API_KEY in backend/.env for cloud LLM script & topic generation.",
        ),
        FreeTierNotice(
            service="Local Ollama LLM",
            status=ollama_status,
            free_tier_limit="100% free & offline; 3B quantized models (qwen2.5:3b, ~2.5 GB RAM) fit cleanly inside 16 GB RAM CPU-only hosts.",
            notes="Accessible strictly through backend gateway; never expose port 11434 publicly.",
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
            status="Enabled" if (whisper_ok and settings.enable_local_whisper) else "Using Edge TTS Word Timings",
            free_tier_limit="100% free; skipped automatically in 512 MB cloud containers (`ENABLE_LOCAL_WHISPER=false`) to prevent OOM.",
            notes="Always produces word-highlighted ASS & SRT subtitles via Edge TTS timing or CPU int8 fallback.",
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
        auth_required=bool(settings.api_auth_token or settings.require_user_auth),
        storage_backend=storage_manager.backend_name(),
        database_backend=db_backend_name(),
        database_healthy=check_db_health(),
        queue_backend=queue_backend_name(),
        deployment_mode=settings.environment,
        env_warnings=settings.validate_environment(strict=False),
        ffmpeg_available=ffmpeg_exe is not None,
        ffmpeg_path=ffmpeg_exe,
        ffprobe_available=ffprobe_exe is not None,
        gemini_configured=bool(settings.gemini_api_key),
        gemini_model=settings.gemini_model,
        ollama_reachable=ollama_ok,
        ollama_configured_model=settings.ollama_model,
        ollama_model_ready=ollama_model_ready,
        ollama_models=ollama_models,
        hf_configured=bool(settings.hf_api_token),
        edge_tts_installed=edge_ok,
        offline_tts_available=sapi_ok,
        faster_whisper_installed=whisper_ok and settings.enable_local_whisper,
        whisper_model=settings.whisper_model,
        free_tier_limitations=notices,
    )


@router.post("/cleanup", dependencies=[Depends(require_admin_when_user_auth_enabled)])
def run_temp_cleanup(request: Request) -> dict[str, int]:
    removed = cleanup_old_temp_files()
    write_audit_log("system.cleanup", "temp", f"removed={removed}", request=request)
    return {"removed_temp_items": removed}


@router.post("/backup", dependencies=[Depends(require_admin_when_user_auth_enabled)])
def run_database_backup(request: Request) -> dict[str, str]:
    backup_path = backup_database()
    storage_manager.upload_local_path(backup_path)
    write_audit_log("system.backup", "database", backup_path, request=request)
    return {"status": "ok", "backup_path": backup_path}
