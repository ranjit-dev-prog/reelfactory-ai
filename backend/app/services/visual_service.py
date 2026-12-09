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
from app.models import CAMERA_MOVEMENTS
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
    draw = ImageDraw.Draw(canvas)

    # Subtle geometric grid + concentric rings
    grid_color = (255, 255, 255, 18)
    for gx in range(90, TARGET_WIDTH, 90):
        draw.line([(gx, 0), (gx, TARGET_HEIGHT)], fill=grid_color, width=1)
    for gy in range(90, TARGET_HEIGHT, 90):
        draw.line([(0, gy), (TARGET_WIDTH, gy)], fill=grid_color, width=1)

    for ring in (180, 290, 410):
        draw.ellipse(
            [orb_x - ring, orb_y - ring, orb_x + ring, orb_y + ring],
            outline=(accent[0], accent[1], accent[2], 70),
            width=2,
        )

    # Center editorial glass panel (stays cleanly above bottom subtitle safe zone)
    card_left, card_top, card_right, card_bottom = 96, 420, TARGET_WIDTH - 96, 1260
    draw.rounded_rectangle(
        [card_left, card_top, card_right, card_bottom],
        radius=36,
        fill=(10, 15, 28, 205),
        outline=(accent[0], accent[1], accent[2], 140),
        width=3,
    )

    badge_font = _load_font(28, bold=True)
    title_font = _load_font(54, bold=True)
    body_font = _load_font(36, bold=False)
    meta_font = _load_font(26, bold=False)

    # Category pill + Scene number
    pill_text = f"{category.upper()}  •  SCENE {scene_index + 1}/{total_scenes}"
    draw.rounded_rectangle(
        [card_left + 44, card_top + 44, card_left + 580, card_top + 102],
        radius=20,
        fill=(accent[0], accent[1], accent[2], 40),
        outline=(accent[0], accent[1], accent[2], 160),
        width=2,
    )
    draw.text((card_left + 68, card_top + 56), pill_text, font=badge_font, fill=accent)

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

    draw.text(
        (card_left + 48, card_bottom - 72),
        "CURIOSITY.EXE  //  VISUAL ENGINE",
        font=meta_font,
        fill=(148, 163, 184),
    )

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
    scene_count = max(5, min(8, scene_count))
    full_narration = str(script_parts.get("full_narration") or "").strip()
    segments = _split_narration_into_scenes(full_narration, scene_count)
    settings = get_settings()

    system_instruction = (
        "You are a visual director creating vertical 9:16 short-video storyboards. "
        "Maintain visual consistency across all scenes. Return strict JSON only."
    )
    prompt = f"""Create exactly {scene_count} sequential visual scenes for a 9:16 vertical short video about "{topic_title}" (category: {category}).
Consistent visual style: "{visual_style}".
Narration segments per scene:
{chr(10).join(f'{i+1}. "{seg}"' for i, seg in enumerate(segments))}

Return a JSON object with key "scenes" containing an array of {scene_count} objects, each with:
- "narration_segment": exact matching narration segment
- "visual_description": concise 1-sentence scene description
- "image_prompt": detailed vertical 9:16 composition prompt matching the visual style, no text overlays in image
- "camera_movement": one of {CAMERA_MOVEMENTS}
- "visual_style": "{visual_style}"
"""

    parsed_scenes: list[dict[str, Any]] = []
    if provider in ("auto", "gemini") and settings.gemini_api_key:
        try:
            data, _ = await generate_json_with_gemini(prompt, system_instruction)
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
        results.append(
            {
                "scene_index": idx,
                "narration_segment": seg,
                "visual_description": vis_desc,
                "image_prompt": img_prompt,
                "camera_movement": cam,
                "visual_style": visual_style,
            }
        )
    return results


def _extract_search_keywords(topic_title: str, visual_description: str, scene_index: int) -> str:
    stop = {
        "the", "and", "for", "with", "that", "this", "from", "into", "about", "what",
        "why", "how", "most", "people", "scene", "illustrating", "your", "their", "have",
        "more", "than", "follow", "curiosity", "discover", "future", "science",
    }
    combined = f"{topic_title} {visual_description}"
    words = [
        w for w in re.findall(r"[A-Za-z0-9]{3,}", combined)
        if w.lower() not in stop
    ]
    unique_words = list(dict.fromkeys(words))
    # Rotate extra context words across scenes to avoid fetching the exact same photo
    base = unique_words[:3]
    extra = unique_words[3 + scene_index : 5 + scene_index]
    return " ".join([*base, *extra]) or topic_title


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


async def acquire_scene_visual(
    project_id: str,
    scene: dict[str, Any],
    total_scenes: int,
    topic_title: str,
    category: str,
    source_mode: str,
    used_urls: set[str],
) -> tuple[Path, str, str]:
    """Acquire or render one 1080x1920 vertical scene image cleanly without fake APIs."""
    settings = get_settings()
    idx = int(scene["scene_index"])
    dest = settings.scenes_dir / project_id / f"scene_{idx + 1}.png"
    query = _extract_search_keywords(topic_title, scene.get("visual_description", ""), idx)

    if source_mode == "huggingface":
        await generate_huggingface_image(scene["image_prompt"], dest)
        return dest, "huggingface", f"Hugging Face ({settings.hf_image_model})"

    if source_mode == "nasa":
        hit = await fetch_nasa_image(query, dest, used_urls)
        if not hit:
            hit = await fetch_nasa_image(topic_title, dest, used_urls)
        if hit:
            return hit[0], "nasa_api", hit[2]
        raise AIProviderError(f"No NASA public domain images found for '{query}'.")

    if source_mode == "wikimedia":
        hit = await fetch_wikimedia_image(query, dest, used_urls)
        if not hit:
            hit = await fetch_wikimedia_image(topic_title, dest, used_urls)
        if hit:
            return hit[0], "wikimedia", hit[2]
        raise AIProviderError(f"No Wikimedia Commons images found for '{query}'.")

    if source_mode == "auto_free":
        if settings.hf_api_token:
            try:
                await generate_huggingface_image(scene["image_prompt"], dest)
                return dest, "huggingface", f"Hugging Face ({settings.hf_image_model})"
            except Exception:
                pass
        if category in ("Space", "Science", "Future Technology"):
            hit = await fetch_nasa_image(query, dest, used_urls)
            if hit:
                return hit[0], "nasa_api", hit[2]
        hit = await fetch_wikimedia_image(query, dest, used_urls)
        if hit:
            return hit[0], "wikimedia", hit[2]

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
