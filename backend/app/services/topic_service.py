"""Topic discovery service with deduplication across Gemini, Ollama, and Wikipedia API."""

from __future__ import annotations

import random
import re
import uuid
from typing import Any, Optional

import httpx

from app.database import db_session, utc_now_iso
from app.models import TOPIC_CATEGORIES, TopicOut
from app.services.ai_provider import (
    WIKIPEDIA_HEADERS,
    AIProviderError,
    generate_json_with_gemini,
    generate_json_with_ollama,
    probe_ollama,
)
from app.config import get_settings

CATEGORY_SEARCH_SEEDS: dict[str, list[str]] = {
    "Artificial Intelligence": [
        "neural network breakthrough",
        "autonomous AI agents",
        "transformer architecture",
        "computer vision milestone",
        "generative AI science",
        "reinforcement learning robotics",
    ],
    "Future Technology": [
        "quantum computing processor",
        "nuclear fusion reactor",
        "brain computer interface",
        "solid state battery",
        "metamaterial optics",
        "space elevator nanotechnology",
    ],
    "Science": [
        "CRISPR gene editing",
        "superconductor physics",
        "extremophile biology",
        "bioluminescence deep sea",
        "particle accelerator discovery",
        "time crystal quantum",
    ],
    "Space": [
        "exoplanet atmosphere James Webb",
        "Voyager interstellar mission",
        "neutron star magnetar",
        "Europa subsurface ocean",
        "black hole event horizon",
        "orbital debris laser",
    ],
    "Cybersecurity": [
        "zero day vulnerability",
        "post quantum cryptography",
        "Stuxnet industrial malware",
        "hardware side channel attack",
        "end to end encryption protocol",
        "passkey WebAuthn authentication",
    ],
    "Human Psychology": [
        "cognitive bias decision making",
        "sleep REM memory consolidation",
        "flow state neuroscience",
        "placebo effect brain imaging",
        "bystander effect social psychology",
        "dopamine prediction error",
    ],
    "Historical Mysteries": [
        "Antikythera mechanism",
        "Voynich manuscript",
        "Bronze Age collapse",
        "Baghdad battery artifact",
        "Nazca lines Peru",
        "Phaistos disc undeciphered",
    ],
    "Interesting Facts": [
        "tardigrade survival space",
        "immortal jellyfish Turritopsis",
        "Fibonacci sequence nature",
        "cosmic microwave background",
        "piezoelectric quartz crystal",
        "deepest borehole Kola",
    ],
}


def normalize_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def get_existing_normalized_titles() -> set[str]:
    with db_session() as conn:
        rows = conn.execute("SELECT normalized_title FROM topics").fetchall()
        return {r["normalized_title"] for r in rows}


def _save_topics(
    items: list[dict[str, Any]],
    category: str,
    engine: str,
    owner_user_id: Optional[str] = None,
) -> list[TopicOut]:
    existing = get_existing_normalized_titles()
    saved: list[TopicOut] = []
    now = utc_now_iso()

    with db_session() as conn:
        for item in items:
            title = str(item.get("title") or "").strip()
            if not title:
                continue
            norm = normalize_title(title)
            if not norm or norm in existing:
                continue
            existing.add(norm)

            topic_id = str(uuid.uuid4())
            hook = str(item.get("hook") or f"Most people miss what is really happening with {title}.").strip()
            description = str(
                item.get("description") or f"A 38-second breakdown of {title} for {category}."
            ).strip()
            duration = int(item.get("suggested_duration_sec") or 38)
            duration = max(30, min(45, duration))
            audience = str(
                item.get("target_audience") or "Global curious viewers interested in science and tech"
            ).strip()

            conn.execute(
                """
                INSERT INTO topics (
                    id, user_id, title, normalized_title, hook, description, category,
                    suggested_duration_sec, target_audience, source_engine, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'discovered', ?)
                """,
                (topic_id, owner_user_id, title, norm, hook, description, category, duration, audience, engine, now),
            )
            saved.append(
                TopicOut(
                    id=topic_id,
                    title=title,
                    hook=hook,
                    description=description,
                    category=category,
                    suggested_duration_sec=duration,
                    target_audience=audience,
                    source_engine=engine,
                    status="discovered",
                    created_at=now,
                )
            )
            if len(saved) >= 10:
                break
    return saved


async def _discover_via_wikipedia(
    category: str, count: int, seed_keyword: Optional[str], existing: set[str]
) -> tuple[list[dict[str, Any]], str]:
    seeds = list(CATEGORY_SEARCH_SEEDS.get(category, [category]))
    random.shuffle(seeds)
    if seed_keyword:
        seeds.insert(0, seed_keyword.strip())

    candidates: list[dict[str, Any]] = []
    seen_local: set[str] = set(existing)

    try:
        async with httpx.AsyncClient(timeout=15.0, headers=WIKIPEDIA_HEADERS) as client:
            for query in seeds:
                if len(candidates) >= count:
                    break
                offset = random.randint(0, 6)
                resp = await client.get(
                    "https://en.wikipedia.org/w/api.php",
                    params={
                        "action": "query",
                        "list": "search",
                        "srsearch": query,
                        "srlimit": 8,
                        "sroffset": offset,
                        "format": "json",
                        "utf8": 1,
                    },
                )
                if resp.status_code != 200:
                    continue
                for row in resp.json().get("query", {}).get("search", []):
                    title = (row.get("title") or "").strip()
                    norm = normalize_title(title)
                    if not title or not norm or norm in seen_local:
                        continue
                    if title.startswith(("List of ", "Index of ", "Timeline of ")):
                        continue
                    summary_url = (
                        f"https://en.wikipedia.org/api/rest_v1/page/summary/{title.replace(' ', '_')}"
                    )
                    sum_resp = await client.get(summary_url, follow_redirects=True)
                    if sum_resp.status_code != 200:
                        continue
                    sdata = sum_resp.json()
                    extract = (sdata.get("extract") or "").strip()
                    if len(extract) < 60:
                        continue
                    first_sentence = extract.split(". ")[0].strip()
                    if not first_sentence.endswith("."):
                        first_sentence += "."
                    seen_local.add(norm)
                    candidates.append(
                        {
                            "title": title,
                            "hook": f"What most people never realize about {title}...",
                            "description": first_sentence[:240],
                            "suggested_duration_sec": random.choice([34, 36, 38, 40, 42]),
                            "target_audience": f"Global audience curious about {category}",
                        }
                    )
                    if len(candidates) >= count:
                        break
    except Exception as exc:
        raise AIProviderError(f"Wikipedia topic discovery failed: {exc}") from exc

    if not candidates:
        raise AIProviderError(
            "Could not discover new topics from Wikipedia (check network or try a different keyword)."
        )
    return candidates, "wikipedia_public_api"


async def generate_topics(
    category: str,
    count: int = 10,
    seed_keyword: Optional[str] = None,
    provider: str = "auto",
    owner_user_id: Optional[str] = None,
) -> list[TopicOut]:
    if category not in TOPIC_CATEGORIES and not seed_keyword:
        category = "Artificial Intelligence"

    existing = get_existing_normalized_titles()
    avoid_sample = sorted(existing)[:40]

    system_instruction = (
        "You are an editorial producer for Curiosity.exe, a faceless educational short-video "
        "channel covering technology, science, AI, space, psychology, and mysteries. "
        "Return strict JSON only."
    )
    prompt = f"""Generate {count} unique, engaging short-video topics (30-45s Reels/Shorts) for category "{category}".
{f'Focus keyword: "{seed_keyword}".' if seed_keyword else ''}
Avoid duplicating any of these existing normalized titles: {avoid_sample}.
Rules:
- Ground every topic in real phenomena, real technology, or real historical mysteries (no fabricated claims).
- Simple, clear English suitable for an international audience.
Return a JSON object with key "topics" containing an array of objects, each with:
- "title": concise compelling title (max 10 words)
- "hook": powerful opening 3-second hook question or statement
- "description": 1-2 sentence summary of what the reel explains
- "suggested_duration_sec": integer between 32 and 44
- "target_audience": concise audience description
"""

    settings = get_settings()
    raw_topics: list[dict[str, Any]] = []
    engine_used = ""

    if provider == "gemini":
        data, engine_used = await generate_json_with_gemini(prompt, system_instruction)
        raw_topics = data.get("topics", data if isinstance(data, list) else [])
    elif provider == "ollama":
        data, engine_used = await generate_json_with_ollama(prompt, system_instruction)
        raw_topics = data.get("topics", data if isinstance(data, list) else [])
    elif provider == "wikipedia":
        raw_topics, engine_used = await _discover_via_wikipedia(
            category, count, seed_keyword, existing
        )
    else:
        # Auto mode: Gemini -> Ollama -> Wikipedia public API
        errors: list[str] = []
        if settings.gemini_api_key:
            try:
                data, engine_used = await generate_json_with_gemini(prompt, system_instruction)
                raw_topics = data.get("topics", data if isinstance(data, list) else [])
            except AIProviderError as exc:
                errors.append(str(exc))

        if not raw_topics:
            reachable, _ = await probe_ollama()
            if reachable:
                try:
                    data, engine_used = await generate_json_with_ollama(prompt, system_instruction)
                    raw_topics = data.get("topics", data if isinstance(data, list) else [])
                except AIProviderError as exc:
                    errors.append(str(exc))

        if not raw_topics:
            try:
                raw_topics, engine_used = await _discover_via_wikipedia(
                    category, count, seed_keyword, existing
                )
            except AIProviderError as exc:
                errors.append(str(exc))
                raise AIProviderError(" | ".join(errors)) from exc

    saved = _save_topics(raw_topics, category, engine_used, owner_user_id=owner_user_id)
    if not saved:
        raise AIProviderError("All returned topics were duplicates or empty. Try again with a fresh keyword.")
    return saved
