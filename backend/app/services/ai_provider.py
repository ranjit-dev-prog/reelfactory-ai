"""Real AI & external knowledge provider integrations (Gemini Free Tier, Local Ollama, Wikipedia API)."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator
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


def _resolve_ollama_model_exact(configured_model: str, installed_models: list[str]) -> Optional[str]:
    """Match configured model strictly (or ':latest' if tag omitted); never silently swap unrelated models."""
    target = configured_model.strip()
    if not target:
        return None
    if target in installed_models:
        return target
    if ":" not in target and f"{target}:latest" in installed_models:
        return f"{target}:latest"
    return None


def _ollama_headers() -> dict[str, str]:
    api_key = get_settings().ollama_api_key
    if api_key:
        return {"Authorization": f"Bearer {api_key}"}
    return {}


async def probe_ollama_detailed() -> dict[str, Any]:
    """Inspect local/internal Ollama daemon reachability, version, and exact configured model availability."""
    settings = get_settings()
    base = settings.ollama_base_url.rstrip("/")
    configured = settings.ollama_model
    if settings.is_production and ("127.0.0.1" in base or "localhost" in base):
        return {
            "reachable": False,
            "configured_model": configured,
            "model_available": False,
            "installed_models": [],
            "version": None,
            "error": "Localhost Ollama disabled in cloud production mode; using Gemini/Wikipedia or configure remote OLLAMA_BASE_URL.",
        }
    headers = _ollama_headers()
    try:
        async with httpx.AsyncClient(timeout=3.0, headers=headers) as client:
            tags_res, ver_res = await asyncio.gather(
                client.get(f"{base}/api/tags"),
                client.get(f"{base}/api/version"),
                return_exceptions=True,
            )
            if isinstance(tags_res, Exception):
                raise tags_res
            if tags_res.status_code != 200:
                return {
                    "reachable": False,
                    "configured_model": configured,
                    "model_available": False,
                    "installed_models": [],
                    "version": None,
                    "error": f"Ollama returned HTTP {tags_res.status_code} on /api/tags.",
                }
            data = tags_res.json()
            models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]

            version: Optional[str] = None
            if not isinstance(ver_res, Exception) and ver_res.status_code == 200:
                version = ver_res.json().get("version")

            matched = _resolve_ollama_model_exact(configured, models)
            err = (
                None
                if matched
                else f"Configured model '{configured}' is not pulled in Ollama. Run: ollama pull {configured}"
            )
            return {
                "reachable": True,
                "configured_model": configured,
                "model_available": matched is not None,
                "installed_models": models,
                "version": version,
                "error": err,
            }
    except Exception as exc:
        return {
            "reachable": False,
            "configured_model": configured,
            "model_available": False,
            "installed_models": [],
            "version": None,
            "error": str(exc),
        }


async def probe_ollama() -> tuple[bool, list[str]]:
    """Check if local/internal Ollama server is reachable and list installed models."""
    info = await probe_ollama_detailed()
    return bool(info["reachable"]), list(info["installed_models"])


async def generate_json_with_gemini(
    prompt: str,
    system_instruction: str,
    response_schema: Optional[type[Any]] = None,
) -> tuple[Any, str]:
    """Call Google Gemini API via official google-genai SDK with structured JSON validation."""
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
        cfg_kwargs: dict[str, Any] = {
            "system_instruction": system_instruction,
            "response_mime_type": "application/json",
            "temperature": 0.7,
        }
        if response_schema is not None:
            cfg_kwargs["response_schema"] = response_schema
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(**cfg_kwargs),
        )
        return response.text or ""

    import asyncio

    last_err: Optional[Exception] = None
    for attempt in range(2):
        try:
            raw_text = await asyncio.wait_for(asyncio.to_thread(_call), timeout=45.0)
        except asyncio.TimeoutError as exc:
            last_err = AIProviderError("Gemini API request timed out after 45 seconds.")
            if attempt == 0:
                continue
            raise last_err from exc
        except Exception as exc:
            msg = str(exc)
            if "429" in msg or "RESOURCE_EXHAUSTED" in msg or "quota" in msg.lower():
                raise AIProviderError(
                    f"Gemini free-tier quota or rate limit reached ({settings.gemini_model}). "
                    "Wait a minute or switch to Local Ollama / Wikipedia Fact Mode."
                ) from exc
            raise AIProviderError(f"Gemini API error: {msg}") from exc

        try:
            parsed = extract_json_object(raw_text)
            if response_schema is not None:
                validated = response_schema.model_validate(parsed)
                parsed = validated.model_dump()
            return parsed, f"gemini:{settings.gemini_model}"
        except Exception as exc:
            last_err = AIProviderError(f"Gemini response failed structured schema validation: {exc}")
            if attempt == 0:
                continue
            raise last_err from exc

    raise last_err or AIProviderError("Gemini request failed.")


async def _prepare_ollama_request(
    prompt: str,
    system_instruction: str = "",
    temperature: float = 0.7,
    json_mode: bool = False,
    stream: bool = False,
) -> tuple[str, str, dict[str, Any]]:
    settings = get_settings()
    if len(prompt) + len(system_instruction) > settings.max_ai_prompt_chars:
        raise AIProviderError(
            f"Prompt length exceeds safety limit ({settings.max_ai_prompt_chars} characters)."
        )
    info = await probe_ollama_detailed()
    if not info["reachable"]:
        raise AIProviderError(
            f"Ollama server is not reachable at {settings.ollama_base_url} ({info.get('error') or 'offline'})."
        )
    chosen_model = _resolve_ollama_model_exact(settings.ollama_model, info["installed_models"])
    if not chosen_model:
        raise AIProviderError(
            f"Configured Ollama model '{settings.ollama_model}' is not installed. "
            f"Pull it with `ollama pull {settings.ollama_model}` (installed: {info['installed_models']})."
        )

    payload: dict[str, Any] = {
        "model": chosen_model,
        "prompt": prompt,
        "stream": stream,
        "options": {
            "temperature": temperature,
            "num_predict": 900 if json_mode else 700,
        },
    }
    if system_instruction.strip():
        payload["system"] = system_instruction.strip()
    if json_mode:
        payload["format"] = "json"
    return settings.ollama_base_url.rstrip("/"), chosen_model, payload


async def _call_ollama_generate(
    prompt: str,
    system_instruction: str = "",
    temperature: float = 0.7,
    json_mode: bool = False,
) -> tuple[str, str, Optional[str]]:
    """Invoke Ollama /api/generate with explicit timeout and transient retry handling."""
    settings = get_settings()
    base, chosen_model, payload = await _prepare_ollama_request(
        prompt=prompt,
        system_instruction=system_instruction,
        temperature=temperature,
        json_mode=json_mode,
        stream=False,
    )
    timeout = httpx.Timeout(
        connect=5.0,
        read=float(settings.ollama_timeout_seconds),
        write=15.0,
        pool=5.0,
    )
    last_exc: Optional[Exception] = None
    for attempt in range(max(1, settings.ollama_max_retries + 1)):
        try:
            async with httpx.AsyncClient(timeout=timeout, headers=_ollama_headers()) as client:
                resp = await client.post(f"{base}/api/generate", json=payload)
                if resp.status_code in (502, 503, 504) and attempt < settings.ollama_max_retries:
                    await asyncio.sleep(0.8 * (attempt + 1))
                    continue
                if resp.status_code != 200:
                    raise AIProviderError(
                        f"Ollama returned HTTP {resp.status_code}: {resp.text[:250]}"
                    )
                data = resp.json()
                return (
                    str(data.get("response", "")),
                    chosen_model,
                    data.get("done_reason"),
                )
        except (httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError) as exc:
            last_exc = exc
            if attempt < settings.ollama_max_retries:
                logger.warning("Transient Ollama error (attempt %d): %s", attempt + 1, exc)
                await asyncio.sleep(0.8 * (attempt + 1))
                continue
            raise AIProviderError(
                f"Ollama request failed after {attempt + 1} attempt(s): {exc}"
            ) from exc
        except AIProviderError:
            raise
        except Exception as exc:
            raise AIProviderError(f"Ollama connection failed: {exc}") from exc

    raise AIProviderError(f"Ollama request failed: {last_exc}")


async def generate_json_with_ollama(prompt: str, system_instruction: str) -> tuple[Any, str]:
    """Call local/internal Ollama server in JSON mode (zero-cost, no silent model swap)."""
    raw_text, chosen_model, _ = await _call_ollama_generate(
        prompt=prompt,
        system_instruction=system_instruction,
        temperature=0.7,
        json_mode=True,
    )
    return extract_json_object(raw_text), f"ollama:{chosen_model}"


async def generate_text_with_ollama(
    prompt: str, system_instruction: str = "", temperature: float = 0.7
) -> dict[str, Any]:
    """Generate text via backend-to-Ollama gateway without exposing Ollama publicly."""
    text, chosen_model, done_reason = await _call_ollama_generate(
        prompt=prompt,
        system_instruction=system_instruction,
        temperature=temperature,
        json_mode=False,
    )
    return {
        "model": chosen_model,
        "response": text,
        "engine_used": f"ollama:{chosen_model}",
        "done_reason": done_reason,
    }


async def stream_ollama_generate(
    prompt: str, system_instruction: str = "", temperature: float = 0.7
) -> AsyncIterator[str]:
    """Stream Ollama NDJSON chunks formatted safely as Server-Sent Events."""
    settings = get_settings()
    base, chosen_model, payload = await _prepare_ollama_request(
        prompt=prompt,
        system_instruction=system_instruction,
        temperature=temperature,
        json_mode=False,
        stream=True,
    )
    timeout = httpx.Timeout(
        connect=5.0,
        read=float(settings.ollama_timeout_seconds),
        write=15.0,
        pool=5.0,
    )
    try:
        async with httpx.AsyncClient(timeout=timeout, headers=_ollama_headers()) as client:
            async with client.stream("POST", f"{base}/api/generate", json=payload) as resp:
                if resp.status_code != 200:
                    body = await resp.aread()
                    raise AIProviderError(
                        f"Ollama streaming HTTP {resp.status_code}: {body.decode(errors='ignore')[:250]}"
                    )
                async for line in resp.aiter_lines():
                    if not line.strip():
                        continue
                    try:
                        chunk = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    event = {
                        "model": chosen_model,
                        "token": chunk.get("response", ""),
                        "done": bool(chunk.get("done", False)),
                        "done_reason": chunk.get("done_reason"),
                    }
                    yield f"data: {json.dumps(event)}\n\n"
    except httpx.TimeoutException as exc:
        yield f"data: {json.dumps({'error': f'Ollama stream timed out: {exc}', 'done': True})}\n\n"
    except AIProviderError as exc:
        yield f"data: {json.dumps({'error': str(exc), 'done': True})}\n\n"
    except Exception as exc:
        yield f"data: {json.dumps({'error': f'Ollama stream error: {exc}', 'done': True})}\n\n"


async def fetch_wikipedia_facts(query: str, limit: int = 3) -> list[dict[str, str]]:
    """Fetch real encyclopedic facts from the free public Wikipedia API (no key required)."""
    search_url = "https://en.wikipedia.org/w/api.php"
    stop_words = {
        "how", "why", "what", "when", "where", "who", "which", "the", "and", "for",
        "with", "that", "this", "from", "into", "about", "does", "can", "will", "are",
        "actually", "really", "most", "people", "secret", "behind",
    }
    keywords = " ".join(
        w for w in re.findall(r"[A-Za-z0-9]{3,}", query) if w.lower() not in stop_words
    )
    queries_to_try = [query] + ([keywords] if keywords and keywords.lower() != query.lower() else [])

    try:
        async with httpx.AsyncClient(timeout=15.0, headers=WIKIPEDIA_HEADERS) as client:
            results: list[dict[str, Any]] = []
            for candidate_query in queries_to_try:
                resp = await client.get(
                    search_url,
                    params={
                        "action": "query",
                        "list": "search",
                        "srsearch": candidate_query,
                        "srlimit": limit,
                        "format": "json",
                        "utf8": 1,
                    },
                )
                if resp.status_code != 200:
                    raise AIProviderError(
                        f"Wikipedia search failed with HTTP {resp.status_code}."
                    )
                results = resp.json().get("query", {}).get("search", [])
                if results:
                    break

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
