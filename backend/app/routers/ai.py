"""Dedicated backend gateway for Ollama AI inference (health, validated generation, SSE streaming)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.config import get_settings
from app.models import (
    AiGenerateRequest,
    AiGenerateResponse,
    AiProviderStatusOut,
    OllamaHealthResponse,
)
from app.security import enforce_ai_rate_limit
from app.services.ai_provider import (
    AIProviderError,
    _prepare_ollama_request,
    generate_text_with_ollama,
    probe_ollama_detailed,
    stream_ollama_generate,
)
from app.services.provider_registry import build_ai_provider_matrix

router = APIRouter(prefix="/ai", tags=["ai"])


@router.get("/providers", response_model=list[AiProviderStatusOut])
async def list_ai_providers() -> list[AiProviderStatusOut]:
    info = await probe_ollama_detailed()
    return [AiProviderStatusOut(**item) for item in build_ai_provider_matrix(info)]


@router.get("/ollama/health", response_model=OllamaHealthResponse)
async def ollama_gateway_health() -> OllamaHealthResponse:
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


@router.post("/generate", dependencies=[Depends(enforce_ai_rate_limit)])
async def ai_gateway_generate(req: AiGenerateRequest):
    settings = get_settings()
    sys_msg = (req.system_instruction or "").strip()
    if len(req.prompt) + len(sys_msg) > settings.max_ai_prompt_chars:
        raise HTTPException(
            status_code=400,
            detail=f"Combined prompt and system instruction exceeds {settings.max_ai_prompt_chars} characters.",
        )

    if req.stream:
        try:
            await _prepare_ollama_request(
                prompt=req.prompt,
                system_instruction=sys_msg,
                temperature=req.temperature,
                json_mode=False,
                stream=True,
            )
        except AIProviderError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        return StreamingResponse(
            stream_ollama_generate(
                prompt=req.prompt,
                system_instruction=sys_msg,
                temperature=req.temperature,
            ),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    try:
        res = await generate_text_with_ollama(
            prompt=req.prompt,
            system_instruction=sys_msg,
            temperature=req.temperature,
        )
        return AiGenerateResponse(**res)
    except AIProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
