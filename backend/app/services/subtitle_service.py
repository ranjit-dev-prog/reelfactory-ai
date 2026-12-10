"""Subtitle transcription (faster-whisper CPU int8) + word-highlighted ASS & SRT generation."""

from __future__ import annotations

import asyncio
import logging
import re
import subprocess
from pathlib import Path
from typing import Any, Optional

import numpy as np

from app.config import get_settings, resolve_ffmpeg_executable

logger = logging.getLogger("reelfactory.subtitles")

_WHISPER_MODEL_CACHE: dict[str, Any] = {}


def _format_srt_ts(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hrs, rem = divmod(ms_total, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def _format_ass_ts(seconds: float) -> str:
    cs_total = max(0, int(round(seconds * 100)))
    hrs, rem = divmod(cs_total, 360_000)
    mins, rem = divmod(rem, 6000)
    secs, cs = divmod(rem, 100)
    return f"{hrs:d}:{mins:02d}:{secs:02d}.{cs:02d}"


def _hex_to_ass_bgr(hex_color: str, alpha_hex: str = "00") -> str:
    """Convert #RRGGBB to ASS &HAABBGGRR format."""
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) != 6:
        cleaned = "FFFFFF"
    rr, gg, bb = cleaned[0:2], cleaned[2:4], cleaned[4:6]
    return f"&H{alpha_hex}{bb}{gg}{rr}".upper()


def _escape_ass(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def _chunk_words_into_lines(
    word_timings: list[dict[str, Any]], max_words_per_line: int = 4
) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    buf: list[dict[str, Any]] = []
    for item in word_timings:
        buf.append(item)
        word = item["word"]
        ends_sentence = word.endswith((".", "!", "?", ","))
        if len(buf) >= max_words_per_line or (ends_sentence and len(buf) >= 2):
            chunks.append(
                {
                    "start": buf[0]["start"],
                    "end": max(buf[-1]["end"], buf[0]["start"] + 0.25),
                    "text": " ".join(w["word"] for w in buf),
                    "words": list(buf),
                }
            )
            buf = []
    if buf:
        chunks.append(
            {
                "start": buf[0]["start"],
                "end": max(buf[-1]["end"], buf[0]["start"] + 0.25),
                "text": " ".join(w["word"] for w in buf),
                "words": list(buf),
            }
        )
    return chunks


def _build_proportional_word_timings(text: str, total_duration: float) -> list[dict[str, Any]]:
    """Deterministic fallback timing when neither Whisper nor WordBoundary metadata is available."""
    words = [w for w in re.split(r"\s+", text.strip()) if w]
    if not words:
        return []
    weights = [max(2, len(re.sub(r"\W", "", w))) for w in words]
    total_weight = sum(weights)
    usable_dur = max(1.0, total_duration - 0.15)
    cursor = 0.05
    timings: list[dict[str, Any]] = []
    for word, weight in zip(words, weights):
        dur = usable_dur * (weight / total_weight)
        timings.append(
            {
                "word": word,
                "start": round(cursor, 3),
                "end": round(cursor + dur, 3),
            }
        )
        cursor += dur
    return timings


def _decode_audio_ffmpeg_float32(audio_path: Path, ffmpeg_path: Optional[str] = None) -> np.ndarray:
    """Decode audio to 16kHz mono float32 PCM via FFmpeg, bypassing PyAV open() kwarg mismatches."""
    ffmpeg_exe = resolve_ffmpeg_executable(ffmpeg_path)
    proc = subprocess.run(
        [
            ffmpeg_exe,
            "-nostdin",
            "-threads",
            "0",
            "-i",
            str(audio_path),
            "-f",
            "f32le",
            "-ac",
            "1",
            "-acodec",
            "pcm_f32le",
            "-ar",
            "16000",
            "-",
        ],
        capture_output=True,
        check=True,
    )
    return np.frombuffer(proc.stdout, dtype=np.float32).copy()


def _transcribe_with_faster_whisper(audio_path: Path) -> list[dict[str, Any]]:
    from faster_whisper import WhisperModel

    settings = get_settings()
    audio_samples = _decode_audio_ffmpeg_float32(audio_path, settings.ffmpeg_path_override)
    if audio_samples.size == 0:
        return []

    cache_key = f"{settings.whisper_model}:{settings.whisper_compute_type}"
    if cache_key not in _WHISPER_MODEL_CACHE:
        logger.info(
            "Loading faster-whisper model '%s' (%s on CPU)...",
            settings.whisper_model,
            settings.whisper_compute_type,
        )
        _WHISPER_MODEL_CACHE[cache_key] = WhisperModel(
            settings.whisper_model,
            device="cpu",
            compute_type=settings.whisper_compute_type,
            cpu_threads=4,
        )

    model = _WHISPER_MODEL_CACHE[cache_key]
    segments, _ = model.transcribe(
        audio_samples,
        language="en",
        word_timestamps=True,
        vad_filter=True,
    )
    words: list[dict[str, Any]] = []
    for segment in segments:
        if segment.words:
            for w in segment.words:
                token = (w.word or "").strip()
                if token:
                    words.append(
                        {
                            "word": token,
                            "start": round(float(w.start), 3),
                            "end": round(float(w.end), 3),
                        }
                    )
        else:
            # Split segment evenly if word timestamps empty
            seg_words = segment.text.strip().split()
            if seg_words:
                step = (segment.end - segment.start) / len(seg_words)
                for idx, token in enumerate(seg_words):
                    words.append(
                        {
                            "word": token,
                            "start": round(float(segment.start + idx * step), 3),
                            "end": round(float(segment.start + (idx + 1) * step), 3),
                        }
                    )
    return words


def write_srt_and_ass(
    segments: list[dict[str, Any]],
    srt_path: Path,
    ass_path: Path,
    subtitle_style: str = "bold_highlight",
    primary_color_hex: str = "#FFFFFF",
    highlight_color_hex: str = "#38BDF8",
) -> tuple[Path, Path]:
    """Write standard SRT plus 1080x1920 safe-positioned ASS with word highlighting."""
    srt_path.parent.mkdir(parents=True, exist_ok=True)

    # 1. Standard SRT
    srt_lines: list[str] = []
    for idx, seg in enumerate(segments, start=1):
        srt_lines.append(str(idx))
        srt_lines.append(f"{_format_srt_ts(seg['start'])} --> {_format_srt_ts(seg['end'])}")
        srt_lines.append(seg["text"])
        srt_lines.append("")
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    # 2. ASS subtitle (1080x1920 PlayRes, safe MarginV=370 above Shorts/Reels UI)
    primary_ass = _hex_to_ass_bgr(primary_color_hex)
    highlight_ass = _hex_to_ass_bgr(highlight_color_hex)
    back_ass = "&H80050814" if subtitle_style == "clean_boxed" else "&H60000000"
    border_style = 3 if subtitle_style == "clean_boxed" else 1
    outline_px = 4 if subtitle_style != "minimal_caption" else 2
    font_size = 64 if subtitle_style == "bold_highlight" else 56

    header = f"""[Script Info]
Title: ReelFactory AI Subtitles
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Segoe UI,{font_size},{primary_ass},{highlight_ass},&H00060B18,{back_ass},-1,0,0,0,100,100,0,0,{border_style},{outline_px},2,2,90,90,375,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []
    for seg in segments:
        words = seg.get("words") or []
        if subtitle_style == "bold_highlight" and words:
            # Generate per-word highlighted dialogue slices so the spoken word glows cleanly
            for active_idx, active_word in enumerate(words):
                w_start = active_word["start"]
                w_end = (
                    words[active_idx + 1]["start"]
                    if active_idx + 1 < len(words)
                    else seg["end"]
                )
                w_end = max(w_start + 0.05, w_end)
                rendered_tokens: list[str] = []
                for idx, w in enumerate(words):
                    tok = _escape_ass(w["word"])
                    if idx == active_idx:
                        rendered_tokens.append(
                            f"{{\\c{highlight_ass}\\fscx108\\fscy108}}{tok}{{\\c{primary_ass}\\fscx100\\fscy100}}"
                        )
                    else:
                        rendered_tokens.append(tok)
                events.append(
                    f"Dialogue: 0,{_format_ass_ts(w_start)},{_format_ass_ts(w_end)},Default,,0,0,0,,{' '.join(rendered_tokens)}"
                )
        else:
            events.append(
                f"Dialogue: 0,{_format_ass_ts(seg['start'])},{_format_ass_ts(seg['end'])},Default,,0,0,0,,{_escape_ass(seg['text'])}"
            )

    ass_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return srt_path, ass_path


async def generate_subtitles(
    project_id: str,
    audio_path: Path,
    narration_text: str,
    audio_duration_sec: float,
    stored_word_timings: Optional[list[dict[str, Any]]] = None,
    engine: str = "auto",
    max_words_per_line: int = 4,
    subtitle_style: str = "bold_highlight",
    primary_color_hex: str = "#FFFFFF",
    highlight_color_hex: str = "#38BDF8",
) -> dict[str, Any]:
    """Generate synchronized word-level subtitles using faster-whisper or word timing fallback."""
    settings = get_settings()
    word_timings: list[dict[str, Any]] = []
    used_engine = ""

    if engine in ("auto", "faster_whisper"):
        if not settings.enable_local_whisper:
            if engine == "faster_whisper":
                raise RuntimeError("Local Whisper transcription is disabled in low-memory mode (ENABLE_LOCAL_WHISPER=false).")
        else:
            try:
                word_timings = await asyncio.to_thread(_transcribe_with_faster_whisper, audio_path)
                if word_timings:
                    used_engine = f"faster_whisper:{settings.whisper_model}"
            except Exception as exc:
                logger.warning("faster-whisper failed (%s), falling back to word timings.", exc)
                if engine == "faster_whisper":
                    raise RuntimeError(f"Whisper transcription failed: {exc}") from exc

    if not word_timings and stored_word_timings:
        word_timings = stored_word_timings
        used_engine = "edge_tts_word_boundary"

    if not word_timings:
        word_timings = _build_proportional_word_timings(narration_text, audio_duration_sec)
        used_engine = "proportional_script_alignment"

    segments = _chunk_words_into_lines(word_timings, max_words_per_line=max_words_per_line)
    srt_path = settings.subtitles_dir / f"{project_id}.srt"
    ass_path = settings.subtitles_dir / f"{project_id}.ass"
    write_srt_and_ass(
        segments=segments,
        srt_path=srt_path,
        ass_path=ass_path,
        subtitle_style=subtitle_style,
        primary_color_hex=primary_color_hex,
        highlight_color_hex=highlight_color_hex,
    )

    return {
        "srt_path": srt_path,
        "ass_path": ass_path,
        "segments": segments,
        "engine_used": used_engine,
    }
