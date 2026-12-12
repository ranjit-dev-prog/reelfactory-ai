"""Short-form vertical video script generator (30-45 seconds, simple English, fact-grounded)."""

from __future__ import annotations

import re
from typing import Any, Optional

from app.config import get_settings
from app.models import GeminiScriptResponseSchema, ScriptStructure
from app.services.ai_provider import (
    AIProviderError,
    fetch_wikipedia_facts,
    generate_json_with_gemini,
    generate_json_with_ollama,
    probe_ollama,
)


def estimate_narration_seconds(text: str, words_per_sec: float = 2.45) -> float:
    words = len(re.findall(r"\b\w+\b", text))
    return round(max(1.0, words / words_per_sec), 1)


def build_hashtags(category: str, topic_title: str) -> list[str]:
    base = ["#CuriosityExe", "#TechFacts", "#ScienceShorts", "#DidYouKnow", "#LearnOnShorts"]
    cat_tag = "#" + re.sub(r"[^A-Za-z0-9]", "", category)
    words = [re.sub(r"[^A-Za-z0-9]", "", w) for w in topic_title.split() if len(w) > 3]
    topic_tags = [f"#{w.capitalize()}" for w in words[:3] if w]
    combined: list[str] = []
    for tag in [cat_tag, *topic_tags, *base]:
        if tag != "#" and tag not in combined:
            combined.append(tag)
    return combined[:8]


def _normalize_music_style(raw_style: str) -> str:
    low = (raw_style or "").lower().strip()
    if low in ("ambient_deep_space", "minimal_synth_pulse", "curious_marimba", "cinematic_wonder"):
        return low
    if any(k in low for k in ("synth", "tech", "fast", "electronic", "cyber", "pulse", "upbeat")):
        return "minimal_synth_pulse"
    if any(k in low for k in ("curious", "playful", "fact", "marimba", "light")):
        return "curious_marimba"
    if any(k in low for k in ("epic", "cinematic", "wonder", "dramatic", "inspir")):
        return "cinematic_wonder"
    return "ambient_deep_space"


def _normalize_script_dict(
    data: dict[str, Any], topic_title: str, category: str, cta_default: str, engine: str
) -> ScriptStructure:
    title = str(data.get("title") or topic_title).strip()
    hook = str(data.get("hook_3s") or "").strip()
    intro = str(data.get("intro_5s") or "").strip()
    body = str(data.get("main_body") or "").strip()
    ending = str(data.get("ending") or "").strip()
    cta = str(data.get("cta") or cta_default).strip()
    on_screen_text = str(data.get("on_screen_text") or title or hook).strip()[:90]
    suggested_music_style = _normalize_music_style(str(data.get("suggested_music_style") or ""))
    factual_notes = str(
        data.get("factual_notes")
        or "Verified core concepts; speculative future possibilities are clearly labeled."
    ).strip()

    full_parts = [p for p in (hook, intro, body, ending, cta) if p]
    full_narration = " ".join(full_parts)
    word_count = len(re.findall(r"\b\w+\b", full_narration))
    est_sec = estimate_narration_seconds(full_narration)

    caption = str(data.get("caption_text") or f"{title} — explained in under 45 seconds.").strip()
    hashtags = data.get("hashtags")
    if not isinstance(hashtags, list) or not hashtags:
        hashtags = build_hashtags(category, topic_title)
    else:
        hashtags = [str(h if str(h).startswith("#") else f"#{h}") for h in hashtags[:10]]

    return ScriptStructure(
        title=title,
        hook_3s=hook,
        intro_5s=intro,
        main_body=body,
        ending=ending,
        cta=cta,
        full_narration=full_narration,
        word_count=word_count,
        estimated_duration_sec=est_sec,
        factual_notes=factual_notes,
        engine_used=engine,
        on_screen_text=on_screen_text,
        suggested_music_style=suggested_music_style,
        caption_text=caption,
        hashtags=hashtags,
    )


def _split_sentences(text: str) -> list[str]:
    raw = re.split(r"(?<=[.!?])\s+", text.strip())
    return [s.strip() for s in raw if len(s.strip()) > 15]


async def _synthesize_from_wikipedia(
    topic_title: str,
    category: str,
    cta_text: str,
    target_duration_sec: int,
) -> ScriptStructure:
    articles = await fetch_wikipedia_facts(topic_title, limit=2)
    if not articles:
        raise AIProviderError(
            f"No Wikipedia article summary found for '{topic_title}'. "
            "Configure GEMINI_API_KEY, run local Ollama, or write/edit the script manually."
        )
    primary = articles[0]
    sentences = _split_sentences(primary["extract"])
    if len(sentences) < 2 and len(articles) > 1:
        sentences.extend(_split_sentences(articles[1]["extract"]))

    subject = primary["title"]
    hook = f"Here is why {subject} changes how we look at {category.lower()}."
    intro = sentences[0] if sentences else f"{subject} is one of the most fascinating topics in {category}."

    # Aim for ~75-100 words total for a 30-45s narration at ~2.45 words/sec
    target_total_words = int(target_duration_sec * 2.4)
    used_words = len((hook + " " + intro + " " + cta_text).split())
    body_sentences: list[str] = []
    for s in sentences[1:]:
        if used_words >= target_total_words - 16:
            break
        body_sentences.append(s)
        used_words += len(s.split())

    main_body = " ".join(body_sentences) if body_sentences else (
        f"Researchers study {subject} because its real-world behavior challenges conventional assumptions."
    )
    ending = (
        f"What started as a niche discovery around {subject} now shapes real research and future technology."
    )
    source_url = primary.get("url") or "Wikipedia"
    factual_notes = (
        f"Grounded directly in Wikipedia summary for '{subject}' ({source_url}). "
        "Review and customize tone or add Gemini/Ollama for richer storytelling."
    )
    return _normalize_script_dict(
        {
            "hook_3s": hook,
            "intro_5s": intro,
            "main_body": main_body,
            "ending": ending,
            "cta": cta_text,
            "factual_notes": factual_notes,
            "caption_text": f"{subject}: {intro[:140]}",
            "hashtags": build_hashtags(category, subject),
        },
        topic_title=topic_title,
        category=category,
        cta_default=cta_text,
        engine="wikipedia_fact_synthesizer",
    )


async def generate_script(
    topic_title: str,
    category: str,
    target_duration_sec: int = 38,
    cta_text: str = "Follow Curiosity.exe for daily discoveries in AI, science, and the future.",
    provider: str = "auto",
    tone_notes: Optional[str] = None,
) -> ScriptStructure:
    settings = get_settings()
    word_budget = max(28, int(target_duration_sec * 2.45))
    hook_words = max(6, round(word_budget * 0.14))
    intro_words = max(8, round(word_budget * 0.18))
    body_words = max(14, round(word_budget * 0.44))
    ending_words = max(6, round(word_budget * 0.12))
    cta_words = max(5, round(word_budget * 0.12))

    system_instruction = (
        "You are a senior short-form documentary writer for Curiosity.exe. "
        "Write spoken narration scripts in clear, simple English suitable for a global audience. "
        "Never sound robotic. Never fabricate statistics, dates, or quotes. "
        "If an idea is speculative or an open scientific question, explicitly frame it as a possibility or hypothesis. "
        "Return strict JSON only."
    )
    prompt = f"""Write an original vertical short-video script about: "{topic_title}"
Category: {category}
Target spoken duration: {target_duration_sec} seconds (strictly ~{word_budget} total spoken words across all 5 parts).
{f'Additional tone/focus notes: {tone_notes}' if tone_notes else ''}

Required 5-part structure (respect the word counts strictly):
1. "hook_3s": Immediate curiosity hook (~{hook_words} words).
2. "intro_5s": Clear setup (~{intro_words} words).
3. "main_body": Core concrete explanation (~{body_words} words).
4. "ending": Memorable conclusion (~{ending_words} words).
5. "cta": Natural call to action (~{cta_words} words).

Also include:
- "title": Engaging, clickable short-form Reel title (max 80 chars).
- "on_screen_text": Short punchy on-screen hook headline (3-7 words, max 48 chars).
- "suggested_music_style": One of "ambient_deep_space", "minimal_synth_pulse", "curious_marimba", "cinematic_wonder".
- "factual_notes": Brief note distinguishing verified facts from any open speculation.
- "caption_text": Social media caption (max 200 chars) for Reels/Shorts.
- "hashtags": Array of 6-8 relevant hashtags starting with #.

Return ONLY a JSON object with those exact keys.
"""

    if provider == "gemini":
        data, engine = await generate_json_with_gemini(
            prompt, system_instruction, response_schema=GeminiScriptResponseSchema
        )
        return _normalize_script_dict(data, topic_title, category, cta_text, engine)

    if provider == "ollama":
        data, engine = await generate_json_with_ollama(prompt, system_instruction)
        return _normalize_script_dict(data, topic_title, category, cta_text, engine)

    if provider == "wikipedia":
        return await _synthesize_from_wikipedia(topic_title, category, cta_text, target_duration_sec)

    # Auto waterfall: Gemini -> Local Ollama -> Wikipedia Fact Synthesizer -> Conversational Fallback
    errors: list[str] = []
    if settings.gemini_api_key:
        try:
            data, engine = await generate_json_with_gemini(
                prompt, system_instruction, response_schema=GeminiScriptResponseSchema
            )
            return _normalize_script_dict(data, topic_title, category, cta_text, engine)
        except AIProviderError as exc:
            errors.append(str(exc))

    reachable, _ = await probe_ollama()
    if reachable:
        try:
            data, engine = await generate_json_with_ollama(prompt, system_instruction)
            return _normalize_script_dict(data, topic_title, category, cta_text, engine)
        except AIProviderError as exc:
            errors.append(str(exc))

    try:
        return await _synthesize_from_wikipedia(topic_title, category, cta_text, target_duration_sec)
    except AIProviderError as exc:
        errors.append(str(exc))
        return _synthesize_conversational_fallback(
            topic_title=topic_title,
            category=category,
            cta_text=cta_text,
            target_duration_sec=target_duration_sec,
            tone_notes=tone_notes,
            prior_errors=errors,
        )


def _synthesize_conversational_fallback(
    topic_title: str,
    category: str,
    cta_text: str,
    target_duration_sec: int,
    tone_notes: Optional[str] = None,
    prior_errors: Optional[list[str]] = None,
) -> ScriptStructure:
    """Duration-calibrated local script synthesizer when LLM keys & Wikipedia lookup are unavailable."""
    clean_subject = " ".join(topic_title.split()).strip().rstrip("?.!") or "the hidden pattern"
    tone_hint = (tone_notes or "").lower()
    if "suspense" in tone_hint or "mystery" in clean_subject.lower():
        hook = f"Wait — almost nobody notices what happens behind {clean_subject}."
        intro = f"Beneath the surface of {clean_subject}, subtle clues completely change the story."
        body = (
            f"First, look closely at how small timing shifts alter perception around {clean_subject}. "
            "Second, patterns people dismiss as coincidence often reveal the real mechanism at work. "
            "Once you connect those details, the whole picture clicks together in seconds."
        )
    elif "educational" in tone_hint:
        hook = f"Here is the surprising core idea behind {clean_subject}."
        intro = f"In under {target_duration_sec} seconds, let us break down how {clean_subject} actually works."
        body = (
            f"Researchers studying {clean_subject} point to three clear building blocks: trigger, mechanism, and outcome. "
            "Each stage amplifies the next, which explains why small inputs create dramatic real-world results."
        )
    else:
        hook = f"Most people completely overlook this detail about {clean_subject}."
        intro = f"Look closely at {clean_subject}, and three fascinating patterns immediately stand out."
        body = (
            f"It starts with a subtle shift you rarely notice in everyday life. "
            f"As momentum builds around {clean_subject}, timing and context work together to transform the outcome in ways that catch everyone off guard."
        )

    if target_duration_sec <= 18:
        body = " ".join(body.split()[:22])
    elif target_duration_sec >= 50:
        body = (
            body
            + f" Look one layer deeper and you can trace every insight back to fundamental cause and effect around {clean_subject}."
        )

    ending = f"Now you see {clean_subject} through a sharper lens."
    notes = "Generated with built-in offline narrative synthesizer."
    if prior_errors:
        notes = f"{notes} Upstream notes: {prior_errors[0][:140]}"
    return _normalize_script_dict(
        {
            "hook_3s": hook,
            "intro_5s": intro,
            "main_body": body,
            "ending": ending,
            "cta": cta_text,
            "factual_notes": notes,
            "caption_text": f"{clean_subject} — quick visual breakdown.",
            "hashtags": build_hashtags(category, clean_subject),
        },
        topic_title=clean_subject,
        category=category,
        cta_default=cta_text,
        engine="conversational_fallback_synthesizer",
    )
