"""Modular AI & media provider capability registry (honest runtime status, zero fake availability)."""

from __future__ import annotations

import importlib.util
import os
from typing import Any

from app.config import get_settings


def build_ai_provider_matrix(ollama_info: dict[str, Any]) -> list[dict[str, Any]]:
    """Return real runtime availability, capabilities, and cost info for each provider."""
    s = get_settings()
    edge_ok = importlib.util.find_spec("edge_tts") is not None
    whisper_ok = importlib.util.find_spec("faster_whisper") is not None
    sapi_ok = os.name == "nt" or importlib.util.find_spec("pyttsx3") is not None

    ollama_ok = bool(ollama_info.get("reachable"))
    ollama_ready = bool(ollama_info.get("model_available"))

    return [
        {
            "id": "gemini",
            "name": "Google Gemini API",
            "model": s.gemini_model,
            "capabilities": ["script_generation", "topic_discovery", "storyboard_planning"],
            "available": bool(s.gemini_api_key),
            "status": "Ready (Configured)" if s.gemini_api_key else "Not Configured (Missing GEMINI_API_KEY)",
            "estimated_cost": "Free tier quota / Pay-as-you-go",
            "notes": "Cloud LLM text & JSON structured output via google-genai SDK.",
        },
        {
            "id": "ollama",
            "name": "Ollama AI Engine",
            "model": s.ollama_model,
            "capabilities": ["script_generation", "topic_discovery", "storyboard_planning", "clip_arrangement", "streaming_chat"],
            "available": ollama_ok and ollama_ready,
            "status": (
                f"Ready ({s.ollama_model})"
                if (ollama_ok and ollama_ready)
                else (
                    f"Connected, missing model '{s.ollama_model}'"
                    if ollama_ok
                    else "Not Reachable (Offline/Remote host not connected)"
                )
            ),
            "estimated_cost": "$0 (Self-hosted CPU/GPU)",
            "notes": f"Endpoint: {'Remote/Internal' if '127.0.0.1' not in s.ollama_base_url and 'localhost' not in s.ollama_base_url else 'Localhost'} (proxied strictly via backend gateway).",
        },
        {
            "id": "edge_tts",
            "name": "Microsoft Edge Neural TTS",
            "model": "en-US-AndrewNeural (+6 voices)",
            "capabilities": ["voiceover", "word_timestamps"],
            "available": edge_ok,
            "status": "Ready (Installed)" if edge_ok else "Not Installed",
            "estimated_cost": "$0 (No SLA, requires internet)",
            "notes": "Generates MP3 narration + WordBoundary timing cues.",
        },
        {
            "id": "offline_sapi",
            "name": "Windows SAPI5 / pyttsx3",
            "model": "System TTS Voice",
            "capabilities": ["voiceover"],
            "available": sapi_ok,
            "status": "Ready (Offline Fallback)" if sapi_ok else "Unavailable",
            "estimated_cost": "$0 (100% offline)",
            "notes": "Direct COM SAPI5 audio fallback.",
        },
        {
            "id": "faster_whisper",
            "name": "faster-whisper (CTranslate2)",
            "model": f"{s.whisper_model} ({s.whisper_compute_type})",
            "capabilities": ["speech_to_text", "subtitle_alignment"],
            "available": whisper_ok and s.enable_local_whisper,
            "status": (
                "Ready (CPU int8)"
                if (whisper_ok and s.enable_local_whisper)
                else (
                    "Disabled in 512 MB low-memory mode (Edge TTS word timings active)"
                    if whisper_ok
                    else "Not Installed (Using Edge TTS word timings)"
                )
            ),
            "estimated_cost": "$0 (Local CPU)",
            "notes": "Word-level ASS & SRT subtitle alignment; automatically uses Edge TTS word timings in low-RAM mode.",
        },
        {
            "id": "wikimedia_nasa",
            "name": "Wikimedia Commons + NASA Images + Wikipedia",
            "model": "Public REST APIs",
            "capabilities": ["stock_imagery", "fact_grounding", "topic_discovery"],
            "available": True,
            "status": "Ready (Public APIs)",
            "estimated_cost": "$0 (Attribution & rate limits apply)",
            "notes": "Fetches verified photography and encyclopedic summaries without paid keys.",
        },
        {
            "id": "huggingface",
            "name": "Hugging Face Inference",
            "model": s.hf_image_model,
            "capabilities": ["image_generation"],
            "available": bool(s.hf_api_token),
            "status": "Ready (Configured)" if s.hf_api_token else "Not Configured (Missing HF_API_TOKEN)",
            "estimated_cost": "Free monthly credit / Paid",
            "notes": "Optional AI image synthesis when HF_API_TOKEN is supplied.",
        },
        {
            "id": "openai",
            "name": "OpenAI Platform",
            "model": s.openai_model,
            "capabilities": ["script_generation", "storyboard_planning"],
            "available": bool(s.openai_api_key),
            "status": "Ready (Configured)" if s.openai_api_key else "Not Configured (Missing OPENAI_API_KEY)",
            "estimated_cost": "Paid per token",
            "notes": "Optional LLM adapter; inactive unless OPENAI_API_KEY is set.",
        },
        {
            "id": "google_veo",
            "name": "Google Veo (Video Generation)",
            "model": "veo-2.0-generate-001",
            "capabilities": ["video_generation"],
            "available": False,
            "status": "Not Enabled (Requires paid Vertex AI / Veo billing quota)",
            "estimated_cost": "Paid per generated video second",
            "notes": "Adapter placeholder only; use FFmpeg Ken Burns or Clip Editor without paid video APIs.",
        },
        {
            "id": "runway",
            "name": "Runway Gen-3 / Gen-4",
            "model": "gen4_turbo",
            "capabilities": ["video_generation", "video_to_video"],
            "available": bool(s.runway_api_key),
            "status": "Configured (Requires Runway credits)" if s.runway_api_key else "Not Configured (Missing RUNWAY_API_KEY)",
            "estimated_cost": "Paid credits",
            "notes": "External cloud video synthesis adapter.",
        },
        {
            "id": "kling",
            "name": "Kling AI Video",
            "model": "kling-v1.6",
            "capabilities": ["video_generation"],
            "available": bool(s.kling_api_key),
            "status": "Configured" if s.kling_api_key else "Not Configured (Missing KLING_API_KEY)",
            "estimated_cost": "Paid API credits",
            "notes": "External cloud video synthesis adapter.",
        },
        {
            "id": "luma",
            "name": "Luma Dream Machine",
            "model": "ray-2",
            "capabilities": ["video_generation"],
            "available": bool(s.luma_api_key),
            "status": "Configured" if s.luma_api_key else "Not Configured (Missing LUMA_API_KEY)",
            "estimated_cost": "Paid API credits",
            "notes": "External cloud video synthesis adapter.",
        },
        {
            "id": "replicate",
            "name": "Replicate Models",
            "model": "Custom video/image slugs",
            "capabilities": ["video_generation", "image_generation"],
            "available": bool(s.replicate_api_token),
            "status": "Configured" if s.replicate_api_token else "Not Configured (Missing REPLICATE_API_TOKEN)",
            "estimated_cost": "Pay-per-second compute",
            "notes": "External cloud inference adapter.",
        },
    ]
