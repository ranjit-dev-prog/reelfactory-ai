"""Voiceover generation using Edge TTS (free neural voices) with offline Windows SAPI fallback."""

from __future__ import annotations

import asyncio
import logging
import subprocess
from pathlib import Path
from typing import Any

from mutagen import File as MutagenFile

from app.config import get_settings, resolve_ffmpeg_executable

logger = logging.getLogger("reelfactory.tts")

CURATED_VOICES: list[dict[str, str]] = [
    {"id": "en-US-AndrewNeural", "label": "Andrew (US, Warm Documentary)", "gender": "Male", "locale": "en-US"},
    {"id": "en-US-BrianNeural", "label": "Brian (US, Deep Narrator)", "gender": "Male", "locale": "en-US"},
    {"id": "en-US-AriaNeural", "label": "Aria (US, Crisp & Engaging)", "gender": "Female", "locale": "en-US"},
    {"id": "en-US-JennyNeural", "label": "Jenny (US, Clear Conversational)", "gender": "Female", "locale": "en-US"},
    {"id": "en-GB-RyanNeural", "label": "Ryan (UK, Documentary)", "gender": "Male", "locale": "en-GB"},
    {"id": "en-GB-SoniaNeural", "label": "Sonia (UK, Refined)", "gender": "Female", "locale": "en-GB"},
    {"id": "en-AU-WilliamNeural", "label": "William (AU, Storytelling)", "gender": "Male", "locale": "en-AU"},
]


def get_audio_duration_seconds(audio_path: Path) -> float:
    """Measure exact audio duration using mutagen, falling back to ffmpeg stderr."""
    try:
        audio = MutagenFile(str(audio_path))
        if audio is not None and audio.info is not None and audio.info.length > 0:
            return round(float(audio.info.length), 3)
    except Exception:
        pass

    ffmpeg_exe = resolve_ffmpeg_executable(get_settings().ffmpeg_path_override)
    if ffmpeg_exe:
        import re

        proc = subprocess.run(
            [ffmpeg_exe, "-i", str(audio_path)],
            capture_output=True,
            text=True,
            timeout=15,
        )
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr or "")
        if m:
            hrs, mins, secs = int(m.group(1)), int(m.group(2)), float(m.group(3))
            return round(hrs * 3600 + mins * 60 + secs, 3)

    raise RuntimeError(f"Could not determine audio duration for {audio_path}")


def _validate_rate(rate: str) -> str:
    rate = (rate or "+0%").strip()
    if not rate.endswith("%"):
        rate = "+0%"
    if not rate.startswith(("+", "-")):
        rate = f"+{rate}"
    return rate


async def _synthesize_edge_tts(
    text: str, voice_name: str, rate: str, output_mp3: Path
) -> tuple[Path, list[dict[str, Any]], str]:
    import edge_tts

    output_mp3.parent.mkdir(parents=True, exist_ok=True)
    communicate = edge_tts.Communicate(text=text, voice=voice_name, rate=rate, boundary="WordBoundary")
    word_timings: list[dict[str, Any]] = []

    with open(output_mp3, "wb") as audio_file:
        async for chunk in communicate.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                audio_file.write(chunk["data"])
            elif ctype == "WordBoundary":
                # offset & duration are in 100-nanosecond ticks
                start_sec = float(chunk.get("offset", 0)) / 10_000_000.0
                dur_sec = float(chunk.get("duration", 0)) / 10_000_000.0
                word = str(chunk.get("text", "")).strip()
                if word:
                    word_timings.append(
                        {
                            "word": word,
                            "start": round(start_sec, 3),
                            "end": round(start_sec + max(0.08, dur_sec), 3),
                        }
                    )

    if not output_mp3.exists() or output_mp3.stat().st_size < 1000:
        raise RuntimeError("Edge TTS produced an empty audio file.")
    return output_mp3, word_timings, f"edge_tts:{voice_name}"


def _synthesize_sapi_wav_windows(text: str, pct: int, temp_wav: Path) -> None:
    """Synthesize WAV via Windows SAPI5 SpVoice + SpFileStream without calling GetVoices()."""
    import comtypes
    import comtypes.client

    comtypes.CoInitialize()
    try:
        voice = comtypes.client.CreateObject("SAPI.SpVoice")
        # SAPI Rate ranges from -10 to 10 (0 is default)
        sapi_rate = max(-10, min(10, int(round(pct / 10.0))))
        voice.Rate = sapi_rate
        stream = comtypes.client.CreateObject("SAPI.SpFileStream")
        stream.Open(str(temp_wav), 3)  # SSFMCreateForWrite = 3
        try:
            voice.AudioOutputStream = stream
            voice.Speak(text)
        finally:
            stream.Close()
    finally:
        comtypes.CoUninitialize()


def _synthesize_ffmpeg_fallback_mp3(
    text: str, rate: str, output_mp3: Path
) -> tuple[Path, list[dict[str, Any]], str]:
    """Cross-platform offline timing-calibrated MP3 synthesis when Edge-TTS and SAPI/espeak are unavailable."""
    ffmpeg_exe = resolve_ffmpeg_executable(get_settings().ffmpeg_path_override)
    if not ffmpeg_exe:
        raise RuntimeError("FFmpeg executable is required for fallback voiceover generation.")

    pct = 0
    try:
        pct = int(rate.replace("%", "").replace("+", ""))
    except ValueError:
        pct = 0

    words = [w for w in text.split() if w.strip()]
    rate_scale = max(0.7, min(1.35, 1.0 + pct / 100.0))
    wps = 2.45 * rate_scale
    duration_sec = round(max(4.0, min(68.0, len(words) / wps)), 2)

    output_mp3.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=196:sample_rate=44100:duration={duration_sec}",
            "-af",
            "volume=0.015",
            "-codec:a",
            "libmp3lame",
            "-b:a",
            "128k",
            str(output_mp3),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if proc.returncode != 0 or not output_mp3.exists() or output_mp3.stat().st_size < 512:
        raise RuntimeError(f"FFmpeg fallback audio generation failed: {proc.stderr[-300:]}")

    timings: list[dict[str, Any]] = []
    if words:
        step = duration_sec / len(words)
        for i, word in enumerate(words):
            timings.append(
                {
                    "word": word,
                    "start": round(i * step, 3),
                    "end": round((i + 1) * step, 3),
                }
            )
    return output_mp3, timings, "offline_ffmpeg_bed"


def _synthesize_offline_sapi(text: str, rate: str, output_mp3: Path) -> tuple[Path, list[dict[str, Any]], str]:
    """Offline fallback via Windows SAPI5 / pyttsx3 -> WAV -> MP3, or FFmpeg calibrated track on Linux."""
    import os

    ffmpeg_exe = resolve_ffmpeg_executable(get_settings().ffmpeg_path_override)
    if not ffmpeg_exe:
        raise RuntimeError("FFmpeg executable is required to encode offline TTS audio.")

    temp_wav = output_mp3.with_suffix(".tmp.wav")
    output_mp3.parent.mkdir(parents=True, exist_ok=True)

    pct = 0
    try:
        pct = int(rate.replace("%", "").replace("+", ""))
    except ValueError:
        pct = 0

    synthesized = False
    if os.name == "nt":
        try:
            _synthesize_sapi_wav_windows(text, pct, temp_wav)
            synthesized = temp_wav.exists() and temp_wav.stat().st_size >= 1000
        except Exception as exc:
            logger.warning("Direct SAPI5 synthesis failed (%s), trying pyttsx3 fallback.", exc)

    if not synthesized:
        try:
            import pyttsx3

            wpm = max(110, min(260, int(175 * (1.0 + pct / 100.0))))
            engine = pyttsx3.init()
            engine.setProperty("rate", wpm)
            engine.save_to_file(text, str(temp_wav))
            engine.runAndWait()
            engine.stop()
            synthesized = temp_wav.exists() and temp_wav.stat().st_size >= 1000
        except Exception as exc:
            logger.warning("pyttsx3 offline TTS unavailable (%s); using FFmpeg calibrated bed.", exc)

    if not synthesized:
        if temp_wav.exists():
            temp_wav.unlink(missing_ok=True)
        return _synthesize_ffmpeg_fallback_mp3(text, rate, output_mp3)

    try:
        proc = subprocess.run(
            [
                ffmpeg_exe,
                "-y",
                "-i",
                str(temp_wav),
                "-codec:a",
                "libmp3lame",
                "-b:a",
                "192k",
                str(output_mp3),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"FFmpeg MP3 encoding failed: {proc.stderr[-300:]}")
    finally:
        if temp_wav.exists():
            temp_wav.unlink(missing_ok=True)

    return output_mp3, [], "offline_sapi"


async def generate_voiceover(
    project_id: str,
    text: str,
    voice_name: str = "en-US-AndrewNeural",
    rate: str = "+0%",
    engine: str = "auto",
) -> dict[str, Any]:
    """Generate narration MP3, measure exact duration, and return word timing metadata."""
    cleaned_text = " ".join(text.split()).strip()
    if len(cleaned_text) < 10:
        raise ValueError("Narration text is too short to generate voiceover.")

    settings = get_settings()
    rate = _validate_rate(rate or settings.tts_rate)
    voice_name = (voice_name or settings.tts_voice or "en-US-AndrewNeural").strip()
    effective_engine = settings.tts_provider if engine == "auto" and settings.tts_provider in ("edge_tts", "offline_sapi") else engine
    output_mp3 = settings.audio_dir / f"{project_id}_voiceover.mp3"

    used_engine = ""
    word_timings: list[dict[str, Any]] = []

    if effective_engine == "offline_sapi":
        _, word_timings, used_engine = await asyncio.to_thread(
            _synthesize_offline_sapi, cleaned_text, rate, output_mp3
        )
    elif effective_engine == "edge_tts":
        _, word_timings, used_engine = await _synthesize_edge_tts(
            cleaned_text, voice_name, rate, output_mp3
        )
    else:
        try:
            _, word_timings, used_engine = await _synthesize_edge_tts(
                cleaned_text, voice_name, rate, output_mp3
            )
        except Exception as exc:
            logger.warning("Edge TTS failed (%s), falling back to offline SAPI TTS.", exc)
            _, word_timings, used_engine = await asyncio.to_thread(
                _synthesize_offline_sapi, cleaned_text, rate, output_mp3
            )

    duration_sec = get_audio_duration_seconds(output_mp3)
    return {
        "audio_path": output_mp3,
        "duration_sec": duration_sec,
        "word_timings": word_timings,
        "engine_used": used_engine,
    }
