"""Real AI & external knowledge provider integrations (Gemini Free Tier, Local Ollama, Wikipedia API)."""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Optional

import httpx

from app.config import get_settings

logger = logging.getLogger("reelfactory.ai")

WIKIPEDIA_HEADERS = {
    "User-Agent": "ReelFactoryAI/1.0 (https://github.com/reelfactory-ai; contact@curiosity.local)"
}


class AIProviderError(RuntimeError):
    """Raised when a requested AI provider cannot complete the call."""


def extract_json_object(raw_text: str) -> Any:
    """Parse JSON even if wrapped in markdown fences."""
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        # Try finding outermost object or array
        start_obj = cleaned.find("{")
        start_arr = cleaned.find("[")
        starts = [idx for idx in (start_obj, start_arr) if idx != -1]
        if not starts:
            raise AIProviderError("Model output did not contain valid JSON.")
        start = min(starts)
        end = max(cleaned.rfind("}"), cleaned.rfind("]"))
        if end <= start:
            raise AIProviderError("Model output contained truncated JSON.")
        try:
            return json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError as exc:
            raise AIProviderError(f"Failed to parse JSON from model response: {exc}") from exc


async def probe_ollama() -> tuple[bool, list[str]]:
    """Check if local Ollama server is reachable and list installed models."""
    settings = get_settings()
    try:
        async with httpx.AsyncClient(timeout=2.5) as client:
            resp = await client.get(f"{settings.ollama_base_url.rstrip('/')}/api/tags")
            if resp.status_code != 200:
                return False, []
            data = resp.json()
            models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
            return True, models
    except Exception:
        return False, []


async def generate_json_with_gemini(prompt: str, system_instruction: str) -> tuple[Any, str]:
    """Call Google Gemini API via official google-genai SDK."""
    settings = get_settings()
    if not settings.gemini_api_key:
        raise AIProviderError("GEMINI_API_KEY is not configured in environment variables.")
    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        raise AIProviderError("google-genai package is not installed.") from exc

    def _call() -> str:
        client = genai.Client(api_key=settings.gemini_api_key)
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                response_mime_type="application/json",
                temperature=0.7,
            ),
        )
        return response.text or ""

    import asyncio

    try:
        raw_text = await asyncio.wait_for(asyncio.to_thread(_call), timeout=45.0)
    except asyncio.TimeoutError as exc:
        raise AIProviderError("Gemini API request timed out after 45 seconds.") from exc
    except Exception as exc:
        msg = str(exc)
        if "429" in msg or "RESOURCE_EXHAUSTED" in msg or "quota" in msg.lower():
            raise AIProviderError(
                f"Gemini free-tier quota or rate limit reached ({settings.gemini_model}). "
                "Wait a minute or switch to Local Ollama / Wikipedia Fact Mode."
            ) from exc
        raise AIProviderError(f"Gemini API error: {msg}") from exc

    return extract_json_object(raw_text), f"gemini:{settings.gemini_model}"


async def generate_json_with_ollama(prompt: str, system_instruction: str) -> tuple[Any, str]:
    """Call local Ollama server (free, offline, GPU-optional)."""
    settings = get_settings()
    reachable, models = await probe_ollama()
    if not reachable:
        raise AIProviderError(
            f"Local Ollama server is not reachable at {settings.ollama_base_url}."
        )
    chosen_model = settings.ollama_model
    if models and chosen_model not in models:
        chosen_model = models[0]

    payload = {
        "model": chosen_model,
        "system": system_instruction,
        "prompt": prompt,
        "format": "json",
        "stream": False,
        "options": {"temperature": 0.7},
    }
    try:
        async with httpx.AsyncClient(timeout=90.0) as client:
            resp = await client.post(
                f"{settings.ollama_base_url.rstrip('/')}/api/generate", json=payload
            )
            if resp.status_code != 200:
                raise AIProviderError(
                    f"Ollama returned HTTP {resp.status_code}: {resp.text[:250]}"
                )
            data = resp.json()
            raw_text = data.get("response", "")
    except httpx.TimeoutException as exc:
        raise AIProviderError("Local Ollama request timed out after 90 seconds.") from exc
    except AIProviderError:
        raise
    except Exception as exc:
        raise AIProviderError(f"Ollama connection failed: {exc}") from exc

    return extract_json_object(raw_text), f"ollama:{chosen_model}"


async def fetch_wikipedia_facts(query: str, limit: int = 3) -> list[dict[str, str]]:
    """Fetch real encyclopedic facts from the free public Wikipedia API (no key required)."""
    search_url = "https://en.wikipedia.org/w/api.php"
    params = {
        "action": "query",
        "list": "search",
        "srsearch": query,
        "srlimit": limit,
        "format": "json",
        "utf8": 1,
    }
    try:
        async with httpx.AsyncClient(timeout=15.0, headers=WIKIPEDIA_HEADERS) as client:
            search_resp = await client.get(search_url, params=params)
            if search_resp.status_code != 200:
                raise AIProviderError(
                    f"Wikipedia search failed with HTTP {search_resp.status_code}."
                )
            results = search_resp.json().get("query", {}).get("search", [])
            articles: list[dict[str, str]] = []
            for item in results[:limit]:
                title = item.get("title", "")
                if not title:
                    continue
                summary_url = (
                    f"https://en.wikipedia.org/api/rest_v1/page/summary/{title.replace(' ', '_')}"
                )
                sum_resp = await client.get(summary_url, follow_redirects=True)
                if sum_resp.status_code == 200:
                    sdata = sum_resp.json()
                    extract = (sdata.get("extract") or "").strip()
                    if extract:
                        articles.append(
                            {
                                "title": sdata.get("title", title),
                                "description": (sdata.get("description") or "").strip(),
                                "extract": extract,
                                "url": sdata.get("content_urls", {})
                                .get("desktop", {})
                                .get("page", ""),
                            }
                        )
            return articles
    except AIProviderError:
        raise
    except Exception as exc:
        raise AIProviderError(f"Wikipedia API request failed: {exc}") from exc
