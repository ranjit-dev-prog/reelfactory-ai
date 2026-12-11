"""Built-in royalty-free procedural ambient music & SFX generator + custom upload manager."""

from __future__ import annotations

import subprocess
import wave
from pathlib import Path
from typing import Any

from app.config import get_settings, resolve_ffmpeg_executable
from app.services.storage_service import storage_manager

BUILTIN_TRACKS: list[dict[str, Any]] = [
    {
        "id": "ambient_deep_space",
        "label": "Deep Space Synth (Warm Pad)",
        "bpm": 72,
        "notes_hz": [110.0, 164.81, 220.0, 261.63, 329.63],
    },
    {
        "id": "cyber_pulse",
        "label": "Cyber Pulse (Tech Documentary)",
        "bpm": 96,
        "notes_hz": [98.0, 146.83, 196.0, 233.08, 293.66],
    },
    {
        "id": "minimal_wonder",
        "label": "Minimal Wonder (Soft Sub-Harmonic)",
        "bpm": 68,
        "notes_hz": [130.81, 196.0, 246.94, 329.63],
    },
    {
        "id": "none",
        "label": "No Background Music (Voiceover Only)",
        "bpm": 0,
        "notes_hz": [],
    },
]


def _encode_wav_to_mp3(wav_path: Path, mp3_path: Path) -> Path:
    ffmpeg_exe = resolve_ffmpeg_executable(get_settings().ffmpeg_path_override)
    if not ffmpeg_exe:
        raise RuntimeError("FFmpeg not available to encode audio.")
    proc = subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-i",
            str(wav_path),
            "-codec:a",
            "libmp3lame",
            "-b:a",
            "160k",
            str(mp3_path),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg music encode failed: {proc.stderr[-300:]}")
    return mp3_path


def ensure_builtin_music_track(track_id: str, duration_sec: float = 55.0) -> Path | None:
    """Synthesize a clean, non-fatiguing ambient bed track locally if not already cached."""
    if track_id == "none":
        return None
    settings = get_settings()
    custom_candidate = settings.music_dir / f"{track_id}.mp3"
    storage_manager.ensure_local_file(custom_candidate)
    if custom_candidate.exists() and custom_candidate.stat().st_size > 2000:
        return custom_candidate

    spec = next((t for t in BUILTIN_TRACKS if t["id"] == track_id), BUILTIN_TRACKS[0])
    target_mp3 = settings.music_dir / f"{spec['id']}.mp3"
    if target_mp3.exists() and target_mp3.stat().st_size > 2000:
        return target_mp3

    import numpy as np

    sample_rate = 44100
    n_samples = int(sample_rate * duration_sec)
    t = np.linspace(0.0, duration_sec, n_samples, endpoint=False)

    signal = np.zeros(n_samples, dtype=np.float64)
    notes = spec["notes_hz"]
    for idx, freq in enumerate(notes):
        # Slow breathing LFO per harmonic voice
        lfo = 0.55 + 0.45 * np.sin(2.0 * np.pi * (0.07 + idx * 0.03) * t + idx)
        amp = 0.22 / (1.0 + idx * 0.45)
        signal += amp * lfo * np.sin(2.0 * np.pi * freq * t)
        # Subtle detuned shimmer
        signal += (amp * 0.35) * lfo * np.sin(2.0 * np.pi * (freq * 1.003) * t)

    # Gentle rhythmic sub-pulse if Cyber Pulse
    if spec["id"] == "cyber_pulse":
        pulse_hz = spec["bpm"] / 60.0
        envelope = np.power(0.5 + 0.5 * np.sin(2.0 * np.pi * pulse_hz * t), 4.0)
        signal += 0.10 * envelope * np.sin(2.0 * np.pi * 65.41 * t)

    # Smooth fade-in and fade-out
    fade_samples = min(n_samples // 6, int(sample_rate * 2.0))
    signal[:fade_samples] *= np.linspace(0.0, 1.0, fade_samples)
    signal[-fade_samples:] *= np.linspace(1.0, 0.0, fade_samples)

    # Normalize cleanly to avoid clipping
    peak = float(np.max(np.abs(signal))) or 1.0
    pcm = np.int16((signal / peak) * 0.72 * 32767)

    temp_wav = settings.temp_dir / f"{spec['id']}.wav"
    with wave.open(str(temp_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())

    try:
        _encode_wav_to_mp3(temp_wav, target_mp3)
    finally:
        temp_wav.unlink(missing_ok=True)
    return target_mp3


def ensure_transition_whoosh_sfx() -> Path:
    """Create a subtle soft transition whoosh sound effect locally."""
    settings = get_settings()
    sfx_path = settings.music_dir / "sfx_whoosh.mp3"
    if sfx_path.exists() and sfx_path.stat().st_size > 500:
        return sfx_path

    import numpy as np

    sample_rate = 44100
    duration = 0.42
    n = int(sample_rate * duration)
    t = np.linspace(0.0, duration, n, endpoint=False)
    rng = np.random.default_rng(42)
    noise = rng.normal(0.0, 1.0, n)

    # Simple low-pass smoothing by moving average for warm airy whoosh
    kernel = np.ones(28) / 28.0
    warm = np.convolve(noise, kernel, mode="same")
    env = np.sin(np.pi * (t / duration)) ** 1.8
    pcm = np.int16((warm / (np.max(np.abs(warm)) or 1.0)) * env * 0.45 * 32767)

    temp_wav = settings.temp_dir / "sfx_whoosh.wav"
    with wave.open(str(temp_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())

    try:
        _encode_wav_to_mp3(temp_wav, sfx_path)
    finally:
        temp_wav.unlink(missing_ok=True)
    return sfx_path
