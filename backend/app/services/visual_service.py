"""Scene breakdown, image validation/normalization, free media fetch, and Pillow studio visual renderer."""

from __future__ import annotations

import hashlib
import math
import re
import textwrap
from io import BytesIO
from pathlib import Path
from typing import Any, Optional

import httpx
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from app.config import get_settings
from app.models import CAMERA_MOVEMENTS, GeminiStoryboardSchema
from app.services.ai_provider import (
    WIKIPEDIA_HEADERS,
    AIProviderError,
    generate_json_with_gemini,
    generate_json_with_ollama,
    probe_ollama,
)

# Guard against decompression bombs while allowing high-res photos
Image.MAX_IMAGE_PIXELS = 40_000_000

TARGET_WIDTH = 1080
TARGET_HEIGHT = 1920
SUPERSAMPLE_WIDTH = 1440
SUPERSAMPLE_HEIGHT = 2560

_GRAPHIC_SKIP_TERMS = (
    "patch",
    "emblem",
    "logo",
    "insignia",
    "diagram",
    "chart",
    "infographic",
    "poster",
    "collage",
    "lithograph",
    "comparison",
    "map of",
    "flag of",
    "coat of arms",
    "equation",
    "stamp",
    "signature",
    "blueprint",
    "sticker",
    "wellcome",
    "manuscript",
    "folio",
    "herbarium",
    "specimen",
    "trade card",
    "oil on canvas",
    "engraving",
    "woodcut",
    "etching",
    "fresco",
    "altarpiece",
    "painting",
    "watercolor",
    "drawing",
)

CATEGORY_PALETTES: dict[str, tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]] = {
    "Artificial Intelligence": ((8, 12, 26), (17, 34, 68), (56, 189, 248)),
    "Future Technology": ((10, 14, 24), (20, 44, 62), (34, 211, 238)),
    "Science": ((7, 16, 24), (16, 52, 64), (52, 211, 153)),
    "Space": ((6, 7, 20), (26, 22, 58), (129, 140, 248)),
    "Cybersecurity": ((8, 15, 18), (14, 48, 38), (16, 185, 129)),
    "Human Psychology": ((18, 10, 24), (52, 24, 66), (244, 114, 182)),
    "Historical Mysteries": ((20, 14, 10), (54, 38, 22), (245, 158, 11)),
    "Interesting Facts": ((10, 13, 25), (30, 41, 75), (96, 165, 250)),
}

CATEGORY_VISUAL_FALLBACKS: dict[str, list[str]] = {
    "Artificial Intelligence": [
        "artificial intelligence robot",
        "supercomputer server room",
        "microchip silicon wafer",
        "robotics laboratory",
        "circuit board processor",
        "data center corridor",
    ],
    "Future Technology": [
        "futuristic architecture glass",
        "quantum computer processor",
        "solar power plant",
        "robotics arm factory",
        "fiber optic light",
        "modern observatory night",
    ],
    "Science": [
        "physics laboratory experiment",
        "laboratory microscope research",
        "dna molecule model",
        "laser optics physics",
        "chemistry glass flask",
        "particle physics detector",
    ],
    "Space": [
        "nebula hubble telescope",
        "spiral galaxy stars",
        "mars planet surface",
        "astronaut spacewalk earth",
        "milky way night sky",
        "saturn rings spacecraft",
    ],
    "Cybersecurity": [
        "server rack data center",
        "computer code monitor",
        "fiber optic network cables",
        "printed circuit board",
        "ethernet switch hardware",
        "network cables server",
    ],
    "Human Psychology": [
        "human brain mri scan",
        "person thinking silhouette",
        "human eye iris closeup",
        "neuron microscope brain",
        "city street crowd",
        "library reading lamp",
    ],
    "Historical Mysteries": [
        "giza pyramid egypt",
        "machu picchu ruins",
        "roman colosseum ruins",
        "ancient temple columns",
        "ancient stone carvings",
        "stonehenge twilight",
    ],
    "Interesting Facts": [
        "earth globe from space",
        "natural canyon landscape",
        "aurora borealis night",
        "deep ocean coral reef",
        "lightning storm sky",
        "library antique books",
    ],
}

_TOPIC_DOMAIN_FALLBACKS: tuple[tuple[tuple[str, ...], list[str]], ...] = (
    (
        ("credit card", "debit card", "payment", "finance", "bank", "banking", "wallet", "money", "currency", "fintech", "crypto", "bitcoin", "stock", "invest", "loan"),
        [
            "credit card payment",
            "contactless payment terminal",
            "smartphone mobile payment",
            "stock market exchange",
            "banknote currency",
            "financial district skyline",
        ],
    ),
    (
        ("cyber", "hack", "phish", "malware", "ransom", "firewall", "encrypt", "breach", "password", "secur"),
        CATEGORY_VISUAL_FALLBACKS["Cybersecurity"],
    ),
    (
        ("quantum", "chip", "semiconductor", "processor", "robot", "neural", "algorithm", "ai", "gpt", "llm"),
        CATEGORY_VISUAL_FALLBACKS["Artificial Intelligence"],
    ),
    (
        ("galaxy", "nebula", "cosmos", "planet", "star", "black hole", "telescope", "astronaut", "mars", "moon", "universe", "webb"),
        CATEGORY_VISUAL_FALLBACKS["Space"],
    ),
    (
        ("brain", "dopamine", "mind", "memory", "sleep", "dream", "psycholog", "emotion", "habit", "focus", "stress"),
        CATEGORY_VISUAL_FALLBACKS["Human Psychology"],
    ),
    (
        ("pyramid", "ancient", "egypt", "rome", "medieval", "mystery", "ruins", "temple", "relic", "civilization"),
        CATEGORY_VISUAL_FALLBACKS["Historical Mysteries"],
    ),
    (
        ("dna", "cell", "atom", "physics", "biology", "vaccine", "chemistry", "gene", "molecule", "experiment"),
        CATEGORY_VISUAL_FALLBACKS["Science"],
    ),
)

_SEARCH_STOP_WORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "about", "what",
    "why", "how", "most", "people", "scene", "illustrating", "your", "their", "have",
    "more", "than", "follow", "curiosity", "discover", "future", "science",
    "cinematic", "dark", "futuristic", "editorial", "moody", "neon", "cyan", "slate",
    "lighting", "vertical", "framing", "detail", "embedded", "text", "visual",
    "style", "shot", "closeup", "close", "ultra", "sleek", "glowing", "vibrant",
    "atmosphere", "dramatic", "symbolic", "depicting", "showing", "view", "image",
    "photo", "high", "resolution", "background", "abstract", "concept",
    "two", "opposing", "lone", "guardian", "portal", "pure", "massive", "rapidly",
    "brightly", "subtly", "sophisticated", "minimalist", "holographic", "intertwined",
    "against", "streams", "cascading", "across", "clashing", "shields", "before",
    "beyond", "within", "every", "daily", "discoveries", "subscribe", "logo",
    "floats", "floating", "flashing", "shifting", "pulsing", "pulse", "formed",
    "framed", "question", "mark", "subtle", "interconnected", "highlights", "mid",
    "air", "amidst", "behind", "silhouette", "activity",
}


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _is_likely_graphic_or_diagram(text: str) -> bool:
    lowered = text.lower()
    return any(term in lowered for term in _GRAPHIC_SKIP_TERMS)


def _image_quality_ok(
    raw_bytes: bytes, min_short_side: int = 750, max_aspect: float = 2.5
) -> bool:
    """Verify downloaded image meets resolution and framing thresholds before accepting."""
    try:
        with Image.open(BytesIO(raw_bytes)) as img:
            w, h = img.size
        if w <= 0 or h <= 0:
            return False
        short_side = min(w, h)
        long_side = max(w, h)
        aspect = long_side / short_side
        return short_side >= min_short_side and long_side >= 1000 and aspect <= max_aspect
    except Exception:
        return False


def normalize_image_bytes_to_vertical(raw_bytes: bytes, dest_path: Path) -> Path:
    """Validate uploaded/downloaded image bytes, enhance clarity, and fit to vertical 9:16 PNG."""
    try:
        with Image.open(BytesIO(raw_bytes)) as probe:
            probe.verify()
        with Image.open(BytesIO(raw_bytes)) as img:
            transposed = ImageOps.exif_transpose(img).convert("RGB")
            src_w, src_h = transposed.size
            # Preserve 1440x2560 supersampled detail for HD sources so Ken Burns zoompan never upscales
            out_size = (
                (SUPERSAMPLE_WIDTH, SUPERSAMPLE_HEIGHT)
                if min(src_w, src_h) >= 900
                else (TARGET_WIDTH, TARGET_HEIGHT)
            )
            fitted = ImageOps.fit(
                transposed,
                out_size,
                method=Image.Resampling.LANCZOS,
                centering=(0.5, 0.5),
            )
            fitted = ImageEnhance.Contrast(fitted).enhance(1.06)
            fitted = ImageEnhance.Color(fitted).enhance(1.08)
            fitted = ImageEnhance.Sharpness(fitted).enhance(1.12)
            fitted = fitted.filter(ImageFilter.UnsharpMask(radius=1.1, percent=90, threshold=3))
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            fitted.save(dest_path, format="PNG", optimize=True)
            return dest_path
    except Exception as exc:
        raise ValueError(f"Invalid or unsupported image file: {exc}") from exc


def render_pillow_studio_card(
    scene_index: int,
    total_scenes: int,
    title: str,
    category: str,
    visual_description: str,
    narration_segment: str,
    dest_path: Path,
) -> Path:
    """Generate a high-craft 1080x1920 dark-mode editorial graphic locally (no GPU required)."""
    bg_dark, bg_mid, accent = CATEGORY_PALETTES.get(
        category, CATEGORY_PALETTES["Artificial Intelligence"]
    )
    canvas = Image.new("RGB", (TARGET_WIDTH, TARGET_HEIGHT), bg_dark)
    draw = ImageDraw.Draw(canvas)

    # Vertical gradient backdrop
    for y in range(0, TARGET_HEIGHT, 4):
        ratio = y / TARGET_HEIGHT
        wave = 0.5 + 0.5 * math.sin(ratio * math.pi + scene_index * 0.6)
        r = int(bg_dark[0] * (1 - wave * 0.65) + bg_mid[0] * (wave * 0.65))
        g = int(bg_dark[1] * (1 - wave * 0.65) + bg_mid[1] * (wave * 0.65))
        b = int(bg_dark[2] * (1 - wave * 0.65) + bg_mid[2] * (wave * 0.65))
        draw.rectangle([0, y, TARGET_WIDTH, y + 4], fill=(r, g, b))

    # Glowing atmospheric orb positioned uniquely per scene
    overlay = Image.new("RGBA", (TARGET_WIDTH, TARGET_HEIGHT), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    seed_bytes = hashlib.sha256(f"{title}-{scene_index}".encode()).digest()
    orb_x = 220 + (seed_bytes[0] / 255.0) * 640
    orb_y = 380 + (seed_bytes[1] / 255.0) * 520
    radius = 320 + (seed_bytes[2] % 140)
    odraw.ellipse(
        [orb_x - radius, orb_y - radius, orb_x + radius, orb_y + radius],
        fill=(accent[0], accent[1], accent[2], 70),
    )
    odraw.ellipse(
        [orb_x - radius * 0.5, orb_y - radius * 0.5, orb_x + radius * 0.5, orb_y + radius * 0.5],
        fill=(accent[0], accent[1], accent[2], 95),
    )
    overlay = overlay.filter(ImageFilter.GaussianBlur(radius=65))
    canvas = Image.alpha_composite(canvas.convert("RGBA"), overlay)

    # Composite geometric grid, concentric rings, glass card, and category pill with proper alpha blending
    ui_layer = Image.new("RGBA", (TARGET_WIDTH, TARGET_HEIGHT), (0, 0, 0, 0))
    udraw = ImageDraw.Draw(ui_layer)

    grid_color = (255, 255, 255, 18)
    for gx in range(90, TARGET_WIDTH, 90):
        udraw.line([(gx, 0), (gx, TARGET_HEIGHT)], fill=grid_color, width=1)
    for gy in range(90, TARGET_HEIGHT, 90):
        udraw.line([(0, gy), (TARGET_WIDTH, gy)], fill=grid_color, width=1)

    for ring in (180, 290, 410):
        udraw.ellipse(
            [orb_x - ring, orb_y - ring, orb_x + ring, orb_y + ring],
            outline=(accent[0], accent[1], accent[2], 70),
            width=2,
        )

    # Center editorial glass panel (stays cleanly above bottom subtitle safe zone)
    card_left, card_top, card_right, card_bottom = 96, 420, TARGET_WIDTH - 96, 1260
    udraw.rounded_rectangle(
        [card_left, card_top, card_right, card_bottom],
        radius=36,
        fill=(10, 15, 28, 205),
        outline=(accent[0], accent[1], accent[2], 140),
        width=3,
    )

    pill_text = f"{category.upper()}  •  SCENE {scene_index + 1}/{total_scenes}"
    max_pill_w = (card_right - card_left) - 88
    badge_font = _load_font(26, bold=True)
    for font_size in (26, 23, 20, 18):
        candidate_font = _load_font(font_size, bold=True)
        bbox = udraw.textbbox((0, 0), pill_text, font=candidate_font)
        if (bbox[2] - bbox[0]) + 48 <= max_pill_w or font_size == 18:
            badge_font = candidate_font
            break

    bbox = udraw.textbbox((0, 0), pill_text, font=badge_font)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]
    pill_x1 = card_left + 44
    pill_y1 = card_top + 44
    pill_x2 = min(card_right - 44, pill_x1 + text_w + 48)
    pill_y2 = pill_y1 + max(56, text_h + 26)
    udraw.rounded_rectangle(
        [pill_x1, pill_y1, pill_x2, pill_y2],
        radius=20,
        fill=(accent[0], accent[1], accent[2], 36),
        outline=(accent[0], accent[1], accent[2], 180),
        width=2,
    )

    canvas = Image.alpha_composite(canvas, ui_layer).convert("RGB")
    draw = ImageDraw.Draw(canvas)
    title_font = _load_font(54, bold=True)
    body_font = _load_font(36, bold=False)

    text_y = pill_y1 + (pill_y2 - pill_y1 - text_h) // 2 - bbox[1]
    draw.text((pill_x1 + 24, text_y), pill_text, font=badge_font, fill=(224, 242, 254))

    # Topic headline
    wrapped_title = textwrap.wrap(title, width=22)[:3]
    y_cursor = card_top + 145
    for line in wrapped_title:
        draw.text((card_left + 48, y_cursor), line, font=title_font, fill=(248, 250, 252))
        y_cursor += 68

    # Divider bar
    y_cursor += 20
    draw.rounded_rectangle(
        [card_left + 48, y_cursor, card_left + 210, y_cursor + 7],
        radius=4,
        fill=accent,
    )
    y_cursor += 40

    # Visual cue / focus excerpt
    excerpt = visual_description.strip() or narration_segment.strip()
    wrapped_desc = textwrap.wrap(excerpt, width=34)[:7]
    for line in wrapped_desc:
        draw.text((card_left + 48, y_cursor), line, font=body_font, fill=(203, 213, 225))
        y_cursor += 50

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(dest_path, format="PNG", optimize=True)
    return dest_path


def _split_narration_into_scenes(full_narration: str, count: int) -> list[str]:
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", full_narration.strip()) if s.strip()]
    if not sentences:
        return [f"Scene {i + 1}" for i in range(count)]

    # Expand by splitting long sentences on commas if fewer sentences than desired scenes
    chunks = list(sentences)
    while len(chunks) < count:
        longest_idx = max(range(len(chunks)), key=lambda i: len(chunks[i]))
        longest = chunks[longest_idx]
        words = longest.split()
        if len(words) < 6:
            break
        mid = len(words) // 2
        chunks[longest_idx : longest_idx + 1] = [" ".join(words[:mid]), " ".join(words[mid:])]

    # Merge down if more chunks than scenes
    buckets: list[list[str]] = [[] for _ in range(count)]
    for idx, chunk in enumerate(chunks):
        target_bucket = min(count - 1, int(idx * count / max(1, len(chunks))))
        buckets[target_bucket].append(chunk)

    return [" ".join(b) if b else chunks[min(i, len(chunks) - 1)] for i, b in enumerate(buckets)]


async def plan_scenes_for_script(
    topic_title: str,
    category: str,
    script_parts: dict[str, Any],
    scene_count: int = 6,
    visual_style: str = "cinematic dark futuristic editorial, moody neon cyan & slate lighting",
    provider: str = "auto",
) -> list[dict[str, Any]]:
    """Break script into 5-8 cohesive visual scenes with camera movements and image prompts."""
    scene_count = max(3, min(8, scene_count))
    full_narration = str(script_parts.get("full_narration") or "").strip()
    segments = _split_narration_into_scenes(full_narration, scene_count)
    settings = get_settings()

    system_instruction = (
        "You are a visual director creating vertical 9:16 short-video storyboards. "
        "Maintain visual consistency across all scenes. Return strict JSON only."
    )
    prompt = f"""Create {scene_count} sequential visual scenes for a short video about "{topic_title}" ({category}).
Narration per scene:
{chr(10).join(f'{i+1}. "{seg}"' for i, seg in enumerate(segments))}

Return JSON with key "scenes" containing {scene_count} objects (concise strings, <=14 words each):
- "narration_segment": exact narration line for this scene
- "visual_description": concise 1-sentence visual shot description
- "search_keywords": 2 to 3 English photography nouns for stock search
- "image_prompt": short vertical composition prompt (no text overlays)
- "on_screen_text": crisp 2 to 4 word headline label for this scene
- "camera_movement": one of {CAMERA_MOVEMENTS}
"""

    parsed_scenes: list[dict[str, Any]] = []
    if provider in ("auto", "gemini") and settings.gemini_api_key:
        try:
            data, _ = await generate_json_with_gemini(
                prompt, system_instruction, response_schema=GeminiStoryboardSchema
            )
            parsed_scenes = data.get("scenes", [])
        except AIProviderError:
            if provider == "gemini":
                raise

    if not parsed_scenes and provider in ("auto", "ollama"):
        reachable, _ = await probe_ollama()
        if reachable:
            try:
                data, _ = await generate_json_with_ollama(prompt, system_instruction)
                parsed_scenes = data.get("scenes", [])
            except AIProviderError:
                if provider == "ollama":
                    raise

    results: list[dict[str, Any]] = []
    for idx in range(scene_count):
        ai_item = parsed_scenes[idx] if idx < len(parsed_scenes) and isinstance(parsed_scenes[idx], dict) else {}
        seg = str(ai_item.get("narration_segment") or segments[idx]).strip()
        cam = str(ai_item.get("camera_movement") or CAMERA_MOVEMENTS[idx % len(CAMERA_MOVEMENTS)])
        if cam not in CAMERA_MOVEMENTS:
            cam = CAMERA_MOVEMENTS[idx % len(CAMERA_MOVEMENTS)]
        vis_desc = str(
            ai_item.get("visual_description")
            or f"Scene {idx + 1} illustrating: {seg[:110]}"
        ).strip()
        img_prompt = str(
            ai_item.get("image_prompt")
            or f"{topic_title}, {vis_desc}, {visual_style}, vertical 9:16 framing, high detail, no embedded text"
        ).strip()
        raw_kw = ai_item.get("search_keywords")
        kw_str = (
            " ".join(str(x).strip() for x in raw_kw if str(x).strip())
            if isinstance(raw_kw, list)
            else str(raw_kw or "").strip()
        )
        results.append(
            {
                "scene_index": idx,
                "narration_segment": seg,
                "visual_description": vis_desc,
                "search_keywords": kw_str,
                "image_prompt": img_prompt,
                "camera_movement": cam,
                "visual_style": visual_style,
            }
        )
    return results


def _extract_subject_words(text: str) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for w in re.findall(r"[A-Za-z0-9]{3,}", text):
        low = w.lower()
        if low in _SEARCH_STOP_WORDS or w.isdigit() or low in seen:
            continue
        seen.add(low)
        unique.append(w)
    return unique


def _extract_search_keywords(topic_title: str, visual_description: str, scene_index: int) -> str:
    unique_words = _extract_subject_words(f"{topic_title} {visual_description}")
    # Rotate extra context words across scenes to avoid fetching the exact same photo
    base = unique_words[:3]
    extra = unique_words[3 + scene_index : 5 + scene_index]
    return " ".join([*base, *extra]) or topic_title


def _matches_domain_trigger(text: str, triggers: tuple[str, ...]) -> bool:
    for t in triggers:
        pattern = rf"\b{re.escape(t)}\b" if (" " in t or len(t) <= 3) else rf"\b{re.escape(t)}"
        if re.search(pattern, text):
            return True
    return False


def _find_domain_seeds(topic_title: str, visual_description: str, narration_segment: str) -> Optional[list[str]]:
    title_lower = topic_title.lower()
    full_context = f"{topic_title} {visual_description} {narration_segment}".lower()
    for text in (title_lower, full_context):
        for triggers, seeds in _TOPIC_DOMAIN_FALLBACKS:
            if _matches_domain_trigger(text, triggers):
                return seeds
    return None


def _build_visual_search_queries(
    topic_title: str,
    category: str,
    visual_description: str,
    narration_segment: str,
    scene_index: int,
    explicit_keywords: str = "",
) -> list[str]:
    """Build prioritized photo-search queries: AI keywords -> topic+visual -> domain seeds -> category seeds."""
    candidates: list[str] = []

    if explicit_keywords.strip():
        cleaned = " ".join(_extract_subject_words(explicit_keywords)[:4])
        if cleaned:
            candidates.append(cleaned)

    combined = _extract_search_keywords(topic_title, visual_description, scene_index)
    if combined:
        candidates.append(combined)

    domain_seeds = _find_domain_seeds(topic_title, visual_description, narration_segment)
    if domain_seeds:
        candidates.append(domain_seeds[scene_index % len(domain_seeds)])
        candidates.append(domain_seeds[(scene_index + 3) % len(domain_seeds)])

    vis_words = _extract_subject_words(visual_description)
    if len(vis_words) >= 3:
        candidates.append(" ".join(vis_words[:3]))

    cat_seeds = CATEGORY_VISUAL_FALLBACKS.get(category) or CATEGORY_VISUAL_FALLBACKS["Interesting Facts"]
    candidates.append(cat_seeds[scene_index % len(cat_seeds)])
    candidates.append(cat_seeds[(scene_index + 3) % len(cat_seeds)])

    seen: set[str] = set()
    ordered: list[str] = []
    for q in candidates:
        norm = " ".join(q.strip().split())
        if len(norm) >= 3 and norm.lower() not in seen:
            seen.add(norm.lower())
            ordered.append(norm)
    return ordered


def _select_nasa_asset_urls(asset_urls: list[str], fallback_links: list[dict[str, Any]]) -> list[str]:
    """Order NASA collection URLs from crisp ~large/~medium down to ~orig/<thumb>."""
    preferred: list[str] = []
    for suffix in ("~large.jpg", "~large.png", "~medium.jpg", "~medium.png"):
        for url in asset_urls:
            if isinstance(url, str) and url.lower().endswith(suffix) and url not in preferred:
                preferred.append(url)
    for url in asset_urls:
        if (
            isinstance(url, str)
            and url.lower().endswith((".jpg", ".jpeg", ".png"))
            and "~thumb" not in url.lower()
            and "~small" not in url.lower()
            and url not in preferred
        ):
            preferred.append(url)
    for link in fallback_links:
        href = link.get("href", "")
        if href and href.lower().endswith((".jpg", ".jpeg", ".png")) and href not in preferred:
            preferred.append(href)
    return preferred


async def fetch_nasa_image(
    query: str, dest_path: Path, skip_urls: set[str]
) -> Optional[tuple[Path, str, str]]:
    """Fetch a high-resolution public-domain photo from NASA Images API (free, no key)."""
    try:
        async with httpx.AsyncClient(timeout=18.0) as client:
            resp = await client.get(
                "https://images-api.nasa.gov/search",
                params={"q": query, "media_type": "image"},
            )
            if resp.status_code != 200:
                return None
            items = resp.json().get("collection", {}).get("items", [])

            fallback_candidate: Optional[tuple[bytes, str, str]] = None
            for item in items[:20]:
                links = item.get("links") or []
                data_list = item.get("data") or [{}]
                meta = data_list[0] if isinstance(data_list[0], dict) else {}
                title = str(meta.get("title") or "NASA Image")
                desc = str(meta.get("description") or "")
                if _is_likely_graphic_or_diagram(f"{title} {desc[:200]}"):
                    continue

                asset_urls: list[str] = []
                manifest_href = item.get("href")
                if isinstance(manifest_href, str) and manifest_href.startswith("http"):
                    try:
                        m_resp = await client.get(manifest_href, follow_redirects=True)
                        if m_resp.status_code == 200:
                            parsed = m_resp.json()
                            if isinstance(parsed, list):
                                asset_urls = parsed
                    except Exception:
                        asset_urls = []

                candidates = _select_nasa_asset_urls(asset_urls, links)
                for href in candidates[:3]:
                    if href in skip_urls:
                        continue
                    img_resp = await client.get(href, follow_redirects=True)
                    if img_resp.status_code != 200:
                        continue
                    content = img_resp.content
                    if len(content) < 40_000 or len(content) > 18_000_000:
                        continue
                    if _image_quality_ok(content, min_short_side=750, max_aspect=2.5):
                        normalize_image_bytes_to_vertical(content, dest_path)
                        skip_urls.add(href)
                        return dest_path, href, f"NASA Public Domain ({title})"
                    if fallback_candidate is None and _image_quality_ok(
                        content, min_short_side=500, max_aspect=3.0
                    ):
                        fallback_candidate = (content, href, f"NASA Public Domain ({title})")

            if fallback_candidate is not None:
                content, href, attribution = fallback_candidate
                normalize_image_bytes_to_vertical(content, dest_path)
                skip_urls.add(href)
                return dest_path, href, attribution
    except Exception:
        return None
    return None


async def fetch_wikimedia_image(
    query: str, dest_path: Path, skip_urls: set[str]
) -> Optional[tuple[Path, str, str]]:
    """Fetch a high-resolution photo from Wikimedia Commons API (free, no key)."""
    try:
        async with httpx.AsyncClient(timeout=18.0, headers=WIKIPEDIA_HEADERS) as client:
            resp = await client.get(
                "https://commons.wikimedia.org/w/api.php",
                params={
                    "action": "query",
                    "generator": "search",
                    "gsrsearch": f"{query} filetype:bitmap",
                    "gsrnamespace": 6,
                    "gsrlimit": 20,
                    "prop": "imageinfo",
                    "iiprop": "url|size|mime",
                    "iiurlwidth": 2400,
                    "format": "json",
                },
            )
            if resp.status_code != 200:
                return None
            pages = resp.json().get("query", {}).get("pages", {})

            scored: list[tuple[float, str, str]] = []
            for page in pages.values():
                page_title = str(page.get("title") or "Wikimedia Commons")
                if _is_likely_graphic_or_diagram(page_title):
                    continue
                infos = page.get("imageinfo") or []
                if not infos:
                    continue
                info = infos[0]
                mime = info.get("mime", "")
                width = int(info.get("width") or 0)
                height = int(info.get("height") or 0)
                file_bytes = int(info.get("size") or 0)
                if mime not in ("image/jpeg", "image/png") or min(width, height) < 600:
                    continue
                aspect = max(width, height) / max(1, min(width, height))
                if aspect > 2.8:
                    continue

                # Use original URL when already reasonable (<12 MB and <=2600px), else 2400px thumb
                orig_url = info.get("url")
                thumb_url = info.get("thumburl")
                url = (
                    orig_url
                    if (orig_url and max(width, height) <= 2600 and file_bytes <= 12_000_000)
                    else (thumb_url or orig_url)
                )
                if not url or url in skip_urls:
                    continue
                # Rank portrait / balanced high-res photos highest
                portrait_bonus = 1.35 if height >= width else 1.0
                score = min(min(width, height), 1800) * portrait_bonus / max(1.0, aspect)
                scored.append((score, url, f"Wikimedia Commons ({page_title})"))

            scored.sort(key=lambda x: x[0], reverse=True)
            fallback_candidate: Optional[tuple[bytes, str, str]] = None
            for _, url, attribution in scored:
                img_resp = await client.get(url, follow_redirects=True)
                if img_resp.status_code != 200:
                    continue
                content = img_resp.content
                if len(content) < 40_000 or len(content) > 18_000_000:
                    continue
                if _image_quality_ok(content, min_short_side=750, max_aspect=2.5):
                    normalize_image_bytes_to_vertical(content, dest_path)
                    skip_urls.add(url)
                    return dest_path, url, attribution
                if fallback_candidate is None and _image_quality_ok(
                    content, min_short_side=500, max_aspect=2.8
                ):
                    fallback_candidate = (content, url, attribution)

            if fallback_candidate is not None:
                content, url, attribution = fallback_candidate
                normalize_image_bytes_to_vertical(content, dest_path)
                skip_urls.add(url)
                return dest_path, url, attribution
    except Exception:
        return None
    return None


async def generate_huggingface_image(prompt: str, dest_path: Path) -> Path:
    """Call Hugging Face free inference endpoint ONLY when HF_API_TOKEN is configured."""
    settings = get_settings()
    if not settings.hf_api_token:
        raise AIProviderError("HF_API_TOKEN is not configured.")
    endpoint = f"https://router.huggingface.co/hf-inference/models/{settings.hf_image_model}"
    headers = {"Authorization": f"Bearer {settings.hf_api_token}"}
    payload = {"inputs": prompt, "parameters": {"width": 768, "height": 1344}}
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(endpoint, headers=headers, json=payload)
        if resp.status_code == 429:
            raise AIProviderError("Hugging Face free-tier rate limit reached.")
        if resp.status_code != 200:
            raise AIProviderError(
                f"Hugging Face image API failed ({resp.status_code}): {resp.text[:220]}"
            )
        normalize_image_bytes_to_vertical(resp.content, dest_path)
        return dest_path


async def fetch_pixabay_image(
    query: str, dest_path: Path, skip_urls: set[str]
) -> Optional[tuple[Path, str, str]]:
    """Fetch a vertical stock photo from Pixabay API when PIXABAY_API_KEY is configured."""
    settings = get_settings()
    if not settings.pixabay_api_key:
        return None
    try:
        async with httpx.AsyncClient(timeout=18.0) as client:
            resp = await client.get(
                "https://pixabay.com/api/",
                params={
                    "key": settings.pixabay_api_key,
                    "q": query[:100],
                    "image_type": "photo",
                    "orientation": "vertical",
                    "safesearch": "true",
                    "per_page": 8,
                },
            )
            if resp.status_code != 200:
                return None
            hits = resp.json().get("hits") or []
            for hit in hits:
                url = hit.get("largeImageURL") or hit.get("fullHDURL") or hit.get("webformatURL")
                if not url or url in skip_urls:
                    continue
                img_resp = await client.get(url, follow_redirects=True)
                if img_resp.status_code != 200 or len(img_resp.content) < 25_000:
                    continue
                if _image_quality_ok(img_resp.content, min_short_side=500, max_aspect=2.8):
                    normalize_image_bytes_to_vertical(img_resp.content, dest_path)
                    skip_urls.add(url)
                    user_name = hit.get("user") or "Pixabay"
                    return dest_path, url, f"Pixabay ({user_name})"
    except Exception:
        return None
    return None


async def fetch_pexels_image(
    query: str, dest_path: Path, skip_urls: set[str]
) -> Optional[tuple[Path, str, str]]:
    """Fetch a high-resolution portrait photo from Pexels API when PEXELS_API_KEY is configured."""
    settings = get_settings()
    if not settings.pexels_api_key:
        return None
    try:
        async with httpx.AsyncClient(
            timeout=18.0,
            headers={"Authorization": settings.pexels_api_key},
        ) as client:
            resp = await client.get(
                "https://api.pexels.com/v1/search",
                params={"query": query, "orientation": "portrait", "per_page": 8},
            )
            if resp.status_code != 200:
                return None
            photos = resp.json().get("photos") or []
            for photo in photos:
                src = photo.get("src") or {}
                url = src.get("large2x") or src.get("portrait") or src.get("original")
                if not url or url in skip_urls:
                    continue
                img_resp = await client.get(url, follow_redirects=True)
                if img_resp.status_code != 200 or len(img_resp.content) < 25_000:
                    continue
                if _image_quality_ok(img_resp.content, min_short_side=500, max_aspect=2.8):
                    normalize_image_bytes_to_vertical(img_resp.content, dest_path)
                    skip_urls.add(url)
                    photographer = photo.get("photographer") or "Pexels"
                    return dest_path, url, f"Pexels ({photographer})"
    except Exception:
        return None
    return None


async def generate_gemini_imagen_image(prompt: str, dest_path: Path) -> Path:
    """Call Google Gemini Imagen API via google-genai SDK when GEMINI_API_KEY supports Imagen."""
    settings = get_settings()
    if not settings.gemini_api_key:
        raise AIProviderError("GEMINI_API_KEY is not configured for Imagen.")
    try:
        import asyncio
        from google import genai
        from google.genai import types
    except ImportError as exc:
        raise AIProviderError("google-genai package is not installed.") from exc

    def _generate() -> bytes:
        client = genai.Client(api_key=settings.gemini_api_key)
        res = client.models.generate_images(
            model="imagen-3.0-fast-generate-001",
            prompt=prompt,
            config=types.GenerateImagesConfig(number_of_images=1, aspect_ratio="9:16"),
        )
        images = getattr(res, "generated_images", None) or []
        if not images or not getattr(images[0], "image", None) or not images[0].image.image_bytes:
            raise AIProviderError("Gemini Imagen returned no image bytes.")
        return images[0].image.image_bytes

    raw_bytes = await asyncio.to_thread(_generate)
    normalize_image_bytes_to_vertical(raw_bytes, dest_path)
    return dest_path


async def acquire_scene_visual(
    project_id: str,
    scene: dict[str, Any],
    total_scenes: int,
    topic_title: str,
    category: str,
    source_mode: str,
    used_urls: set[str],
) -> tuple[Path, str, str]:
    """Acquire or render one supersampled vertical scene image cleanly without fake APIs."""
    settings = get_settings()
    effective_mode = (
        settings.visual_provider
        if source_mode == "auto_free" and settings.visual_provider in (
            "pexels", "wikimedia", "nasa", "huggingface", "gemini_imagen", "pillow_studio"
        )
        else source_mode
    )
    idx = int(scene["scene_index"])
    dest = settings.scenes_dir / project_id / f"scene_{idx + 1}.png"
    queries = _build_visual_search_queries(
        topic_title=topic_title,
        category=category,
        visual_description=str(scene.get("visual_description") or ""),
        narration_segment=str(scene.get("narration_segment") or ""),
        scene_index=idx,
        explicit_keywords=str(scene.get("search_keywords") or ""),
    )

    if effective_mode == "gemini_imagen":
        await generate_gemini_imagen_image(scene["image_prompt"], dest)
        return dest, "gemini_imagen", "Google Gemini Imagen 3"

    if effective_mode == "huggingface":
        await generate_huggingface_image(scene["image_prompt"], dest)
        return dest, "huggingface", f"Hugging Face ({settings.hf_image_model})"

    if effective_mode == "nasa":
        for q in [*queries[:3], topic_title]:
            hit = await fetch_nasa_image(q, dest, used_urls)
            if hit:
                return hit[0], "nasa_api", hit[2]
        raise AIProviderError(f"No NASA public domain images found for '{queries[0] if queries else topic_title}'.")

    if effective_mode == "wikimedia":
        for q in [*queries[:4], topic_title]:
            hit = await fetch_wikimedia_image(q, dest, used_urls)
            if hit:
                return hit[0], "wikimedia", hit[2]
        raise AIProviderError(f"No Wikimedia Commons images found for '{queries[0] if queries else topic_title}'.")

    if effective_mode == "pexels":
        for q in [*queries[:3], topic_title]:
            hit = await fetch_pexels_image(q, dest, used_urls)
            if hit:
                return hit[0], "pexels", hit[2]
        raise AIProviderError(f"No Pexels photos found for '{queries[0] if queries else topic_title}'.")

    if effective_mode == "auto_free":
        if settings.pexels_api_key:
            for q in [*queries[:3], topic_title]:
                hit = await fetch_pexels_image(q, dest, used_urls)
                if hit:
                    return hit[0], "pexels", hit[2]
        if settings.pixabay_api_key:
            for q in [*queries[:3], topic_title]:
                hit = await fetch_pixabay_image(q, dest, used_urls)
                if hit:
                    return hit[0], "pixabay", hit[2]
        if settings.hf_api_token:
            try:
                await generate_huggingface_image(scene["image_prompt"], dest)
                return dest, "huggingface", f"Hugging Face ({settings.hf_image_model})"
            except Exception:
                pass
        if category in ("Space", "Science", "Future Technology"):
            for q in queries[:3]:
                hit = await fetch_nasa_image(q, dest, used_urls)
                if hit:
                    return hit[0], "nasa_api", hit[2]
        for q in queries[:6]:
            hit = await fetch_wikimedia_image(q, dest, used_urls)
            if hit:
                return hit[0], "wikimedia", hit[2]
        for q in queries[-2:]:
            hit = await fetch_nasa_image(q, dest, used_urls)
            if hit:
                return hit[0], "nasa_api", hit[2]

    # Reliable zero-cost local Pillow studio fallback (never pretends to be AI diffusion)
    render_pillow_studio_card(
        scene_index=idx,
        total_scenes=total_scenes,
        title=topic_title,
        category=category,
        visual_description=scene.get("visual_description", ""),
        narration_segment=scene.get("narration_segment", ""),
        dest_path=dest,
    )
    return dest, "pillow_studio", "Local Pillow Studio Renderer (zero-GPU)"
