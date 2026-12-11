"""Automated FFmpeg vertical 9:16 (1080x1920, H.264, 30 FPS) video assembly engine.

Optimized for 8 GB RAM laptops without GPU:
- Pre-normalized 1080x1920 inputs
- Scene-by-scene sequential rendering (low peak memory)
- Lightweight transition stitching
- Safe-zoned ASS subtitle burn-in, brand watermark, ducked music, and transition SFX
- Automatic temp cleanup and subprocess timeout protection
"""

from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable, Optional

from PIL import Image, ImageDraw, ImageFont

from app.config import get_settings, resolve_ffmpeg_executable
from app.services.music_service import ensure_builtin_music_track, ensure_transition_whoosh_sfx
from app.services.storage_service import storage_manager
from app.services.tts_service import get_audio_duration_seconds

logger = logging.getLogger("reelfactory.video")

WIDTH = 1080
HEIGHT = 1920
FPS = 30
XFADE_SEC = 0.35

ASPECT_DIMENSIONS: dict[str, tuple[int, int]] = {
    "9:16": (1080, 1920),
    "16:9": (1920, 1080),
    "1:1": (1080, 1080),
}

COLOR_FILTER_MAP: dict[str, str] = {
    "none": "",
    "cinematic_cool": "eq=contrast=1.08:saturation=1.12,colorbalance=bs=0.06:rs=-0.04",
    "warm_contrast": "eq=contrast=1.10:saturation=1.18:brightness=0.02,colorbalance=rs=0.07:bs=-0.05",
    "vibrant_pop": "eq=contrast=1.12:saturation=1.32:brightness=0.03",
    "mono_noir": "hue=s=0,eq=contrast=1.22:brightness=-0.02",
}

EXPORT_PRESET_MAP: dict[str, tuple[str, str]] = {
    "high": ("18", "medium"),
    "balanced": ("20", "veryfast"),
    "compact": ("24", "faster"),
}


def _run_ffmpeg(cmd: list[str], cwd: Path, timeout_sec: int, step_label: str) -> None:
    exec_cmd = list(cmd)
    ffmpeg_threads = get_settings().ffmpeg_threads
    if ffmpeg_threads > 0 and "-threads" not in exec_cmd and "-c:v" in exec_cmd:
        idx = exec_cmd.index("-c:v")
        exec_cmd[idx:idx] = ["-threads", str(ffmpeg_threads)]
    logger.info("FFmpeg [%s]: %s", step_label, " ".join(exec_cmd))
    try:
        proc = subprocess.run(
            exec_cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(
            f"FFmpeg timed out during '{step_label}' after {timeout_sec}s."
        ) from exc

    if proc.returncode != 0:
        tail = (proc.stderr or "")[-800:]
        raise RuntimeError(f"FFmpeg failed at '{step_label}': {tail}")


def _zoompan_expr(movement: str, frames: int, width: int = WIDTH, height: int = HEIGHT) -> str:
    """Build smooth zoompan expression for target dimensions @ 30fps."""
    f = max(30, frames)
    if movement == "zoom_out":
        return (
            f"zoompan=z='max(1.16-0.16*on/{f},1.0)':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={f}:s={width}x{height}:fps={FPS}"
        )
    if movement == "pan_left":
        return (
            f"zoompan=z='1.12':"
            f"x='(iw-iw/zoom)*(1-on/{f})':y='ih/2-(ih/zoom/2)':d={f}:s={width}x{height}:fps={FPS}"
        )
    if movement == "pan_right":
        return (
            f"zoompan=z='1.12':"
            f"x='(iw-iw/zoom)*(on/{f})':y='ih/2-(ih/zoom/2)':d={f}:s={width}x{height}:fps={FPS}"
        )
    if movement == "pan_up":
        return (
            f"zoompan=z='1.12':"
            f"x='iw/2-(iw/zoom/2)':y='(ih-ih/zoom)*(1-on/{f})':d={f}:s={width}x{height}:fps={FPS}"
        )
    if movement == "pan_down":
        return (
            f"zoompan=z='1.12':"
            f"x='iw/2-(iw/zoom/2)':y='(ih-ih/zoom)*(on/{f})':d={f}:s={width}x{height}:fps={FPS}"
        )
    # Default zoom_in
    return (
        f"zoompan=z='min(1.0+0.16*on/{f},1.16)':"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={f}:s={width}x{height}:fps={FPS}"
    )


def _resolve_bold_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ):
        if Path(candidate).exists():
            try:
                return ImageFont.truetype(candidate, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _create_watermark_overlay_png(
    dest_path: Path, watermark_text: str, logo_path: Optional[Path] = None
) -> Path:
    """Render a subtle semi-transparent badge PNG for FFmpeg overlay."""
    canvas = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    font = _resolve_bold_font(28)

    x0, y0 = 48, 86
    if logo_path and logo_path.exists():
        try:
            with Image.open(logo_path) as logo_img:
                logo = logo_img.convert("RGBA").resize((52, 52), Image.Resampling.LANCZOS)
                canvas.paste(logo, (x0, y0), logo)
                x0 += 64
        except Exception:
            pass

    if watermark_text.strip():
        bbox = draw.textbbox((0, 0), watermark_text, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        draw.rounded_rectangle(
            [x0 - 16, y0 - 6, x0 + tw + 18, y0 + th + 18],
            radius=16,
            fill=(10, 15, 30, 130),
            outline=(56, 189, 248, 120),
            width=2,
        )
        draw.text((x0, y0 + 2), watermark_text, font=font, fill=(241, 245, 249, 220))

    canvas.save(dest_path, format="PNG")
    return dest_path


def _create_on_screen_text_png(
    dest_path: Path, on_screen_text: str, width: int = WIDTH, height: int = HEIGHT
) -> Path:
    """Render crisp high-contrast on-screen headline overlay PNG positioned safely inside frame."""
    import textwrap

    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    cleaned = " ".join(on_screen_text.split()).strip()[:90]
    if not cleaned:
        canvas.save(dest_path, format="PNG")
        return dest_path

    font_size = max(34, min(52, int(width * 0.044)))
    font = _resolve_bold_font(font_size)
    lines = textwrap.wrap(cleaned, width=26)[:2]
    line_heights: list[int] = []
    line_widths: list[int] = []
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        line_widths.append(bbox[2] - bbox[0])
        line_heights.append(bbox[3] - bbox[1])

    pad_x, pad_y = 34, 22
    gap = 10
    box_w = min(width - 96, max(line_widths) + pad_x * 2)
    box_h = sum(line_heights) + gap * max(0, len(lines) - 1) + pad_y * 2
    box_x = (width - box_w) // 2
    box_y = int(height * 0.11)

    draw.rounded_rectangle(
        [box_x, box_y, box_x + box_w, box_y + box_h],
        radius=24,
        fill=(10, 15, 30, 195),
        outline=(56, 189, 248, 175),
        width=3,
    )

    cur_y = box_y + pad_y
    for line, lw, lh in zip(lines, line_widths, line_heights):
        tx = (width - lw) // 2
        draw.text((tx, cur_y), line, font=font, fill=(248, 250, 252, 245))
        cur_y += lh + gap

    canvas.save(dest_path, format="PNG")
    return dest_path


def compute_scene_durations(
    scenes: list[dict[str, Any]], total_narration_sec: float, tail_pad_sec: float = 1.0
) -> list[float]:
    """Allocate scene durations proportional to narration words, compensating for xfade overlap."""
    n = len(scenes)
    target_final = max(10.0, total_narration_sec + tail_pad_sec)
    total_with_xfades = target_final + max(0, n - 1) * XFADE_SEC

    weights = [max(4, len((s.get("narration_segment") or "").split())) for s in scenes]
    sum_w = sum(weights) or n
    raw = [max(3.2, total_with_xfades * (w / sum_w)) for w in weights]
    scale = total_with_xfades / sum(raw)
    return [round(d * scale, 2) for d in raw]


def assemble_vertical_reel(
    project_id: str,
    scenes: list[dict[str, Any]],
    voiceover_path: Path,
    ass_subtitle_path: Optional[Path],
    music_track: str,
    music_volume: float,
    sfx_enabled: bool,
    include_watermark: bool,
    watermark_text: str,
    logo_path: Optional[Path],
    progress_cb: Optional[Callable[[int, str], None]] = None,
    aspect_ratio: str = "9:16",
    color_preset: str = "none",
    export_preset: str = "high",
    on_screen_text: str = "",
) -> dict[str, Any]:
    """Assemble final H.264 30fps MP4 (9:16, 16:9, or 1:1) and thumbnail."""
    target_w, target_h = ASPECT_DIMENSIONS.get(aspect_ratio, (WIDTH, HEIGHT))
    super_w, super_h = (int(target_w * 4 / 3), int(target_h * 4 / 3))
    color_filter = COLOR_FILTER_MAP.get(color_preset, "")
    export_crf, export_ff_preset = EXPORT_PRESET_MAP.get(export_preset, ("18", "medium"))
    settings = get_settings()
    ffmpeg_exe = resolve_ffmpeg_executable(settings.ffmpeg_path_override)
    if not ffmpeg_exe:
        raise RuntimeError("FFmpeg executable not found. Install FFmpeg or imageio-ffmpeg.")

    if not scenes or len(scenes) < 1:
        raise ValueError("At least one scene is required to assemble video.")
    for idx, sc in enumerate(scenes):
        hydrated_img = storage_manager.ensure_local_file(sc.get("image_path"))
        if not hydrated_img or not hydrated_img.exists():
            raise ValueError(f"Scene {idx + 1} is missing an image file.")
        sc["image_path"] = str(hydrated_img)
    hydrated_vo = storage_manager.ensure_local_file(voiceover_path)
    if not hydrated_vo or not hydrated_vo.exists():
        raise ValueError("Voiceover MP3 file is missing.")
    voiceover_path = hydrated_vo
    if ass_subtitle_path:
        ass_subtitle_path = storage_manager.ensure_local_file(ass_subtitle_path) or ass_subtitle_path
    if logo_path:
        logo_path = storage_manager.ensure_local_file(logo_path) or logo_path

    def report(pct: int, step: str) -> None:
        if progress_cb:
            progress_cb(pct, step)

    work_dir = settings.temp_dir / f"render_{project_id}"
    if work_dir.exists():
        shutil.rmtree(work_dir, ignore_errors=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    output_mp4 = settings.outputs_dir / f"{project_id}.mp4"
    thumbnail_png = settings.thumbnails_dir / f"{project_id}.png"
    timeout_sec = settings.ffmpeg_timeout_seconds

    try:
        report(8, "Measuring narration & scene timings")
        vo_duration = get_audio_duration_seconds(voiceover_path)
        scene_durations = compute_scene_durations(scenes, vo_duration)

        # Stage 1: Render each scene individually (keeps peak memory small on 8 GB RAM)
        scene_clips: list[Path] = []
        for idx, (sc, dur) in enumerate(zip(scenes, scene_durations)):
            pct = 12 + int((idx / len(scenes)) * 45)
            report(pct, f"Animating scene {idx + 1}/{len(scenes)} ({sc.get('camera_movement', 'zoom_in')})")
            clip_path = work_dir / f"scene_{idx:02d}.mp4"
            frames = max(30, int(round(dur * FPS)))
            zp = _zoompan_expr(str(sc.get("camera_movement") or "zoom_in"), frames, target_w, target_h)
            vf_parts = [
                f"scale={super_w}:{super_h}:force_original_aspect_ratio=increase:flags=lanczos",
                f"crop={super_w}:{super_h}",
                "setsar=1",
                zp,
            ]
            if color_filter:
                vf_parts.append(color_filter)
            vf_parts.append("format=yuv420p")
            vf = ",".join(vf_parts)
            _run_ffmpeg(
                [
                    ffmpeg_exe,
                    "-y",
                    "-loop",
                    "1",
                    "-i",
                    str(Path(sc["image_path"]).resolve()),
                    "-vf",
                    vf,
                    "-t",
                    f"{dur:.2f}",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "15",
                    "-pix_fmt",
                    "yuv420p",
                    "-r",
                    str(FPS),
                    "-an",
                    str(clip_path.name),
                ],
                cwd=work_dir,
                timeout_sec=timeout_sec,
                step_label=f"scene_{idx + 1}",
            )
            scene_clips.append(clip_path)

        # Stage 2: Crossfade scene clips into a unified visual track
        report(62, "Applying scene transitions")
        visual_track = work_dir / "visual_track.mp4"
        if len(scene_clips) == 1:
            shutil.copy2(scene_clips[0], visual_track)
        else:
            inputs: list[str] = []
            for clip in scene_clips:
                inputs.extend(["-i", clip.name])

            xfade_parts: list[str] = []
            prev_label = "[0:v]"
            offset_cursor = scene_durations[0] - XFADE_SEC
            transitions = ["fade", "wipeleft", "smoothleft", "fadeblack", "slideleft", "fade"]
            for idx in range(1, len(scene_clips)):
                out_label = "[vout]" if idx == len(scene_clips) - 1 else f"[vx{idx}]"
                tr = transitions[(idx - 1) % len(transitions)]
                xfade_parts.append(
                    f"{prev_label}[{idx}:v]xfade=transition={tr}:duration={XFADE_SEC:.2f}:offset={max(0.5, offset_cursor):.2f}{out_label}"
                )
                prev_label = out_label
                offset_cursor += scene_durations[idx] - XFADE_SEC

            _run_ffmpeg(
                [
                    ffmpeg_exe,
                    "-y",
                    *inputs,
                    "-filter_complex",
                    ";".join(xfade_parts),
                    "-map",
                    "[vout]",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "16",
                    "-pix_fmt",
                    "yuv420p",
                    "-r",
                    str(FPS),
                    visual_track.name,
                ],
                cwd=work_dir,
                timeout_sec=timeout_sec,
                step_label="xfade_merge",
            )

        # Stage 3: Mix voiceover + background music + transition SFX
        report(76, "Mixing voiceover, music & transition audio")
        mixed_audio = work_dir / "mixed_audio.m4a"
        total_video_dur = get_audio_duration_seconds(visual_track)
        music_path = ensure_builtin_music_track(music_track, duration_sec=max(60.0, total_video_dur + 5.0))

        audio_inputs: list[str] = ["-i", str(voiceover_path.resolve())]
        filter_nodes: list[str] = ["[0:a]aresample=44100,aformat=channel_layouts=stereo[vo]"]
        mix_labels: list[str] = ["[vo]"]
        input_idx = 1

        if music_path and music_path.exists() and music_volume > 0:
            audio_inputs.extend(["-stream_loop", "-1", "-i", str(music_path.resolve())])
            fade_out_start = max(0.5, total_video_dur - 1.5)
            filter_nodes.append(
                f"[{input_idx}:a]atrim=0:{total_video_dur:.2f},aresample=44100,"
                f"aformat=channel_layouts=stereo,volume={music_volume:.3f},"
                f"afade=t=in:st=0:d=0.6,afade=t=out:st={fade_out_start:.2f}:d=1.5[bg]"
            )
            mix_labels.append("[bg]")
            input_idx += 1

        if sfx_enabled and len(scene_clips) > 1:
            sfx_path = ensure_transition_whoosh_sfx()
            if sfx_path.exists():
                t_cursor = scene_durations[0] - (XFADE_SEC / 2.0)
                for idx in range(1, min(len(scene_clips), 8)):
                    audio_inputs.extend(["-i", str(sfx_path.resolve())])
                    delay_ms = max(0, int(round(t_cursor * 1000)))
                    lbl = f"[sfx{idx}]"
                    filter_nodes.append(
                        f"[{input_idx}:a]aresample=44100,aformat=channel_layouts=stereo,"
                        f"volume=0.22,adelay={delay_ms}|{delay_ms}{lbl}"
                    )
                    mix_labels.append(lbl)
                    input_idx += 1
                    t_cursor += scene_durations[idx] - XFADE_SEC

        if len(mix_labels) == 1:
            filter_nodes.append(
                f"[vo]apad=pad_dur=1.2,atrim=0:{total_video_dur:.2f},alimiter=limit=0.95[aout]"
            )
        else:
            filter_nodes.append(
                f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=longest:normalize=0,"
                f"atrim=0:{total_video_dur:.2f},alimiter=limit=0.95[aout]"
            )

        _run_ffmpeg(
            [
                ffmpeg_exe,
                "-y",
                *audio_inputs,
                "-filter_complex",
                ";".join(filter_nodes),
                "-map",
                "[aout]",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                mixed_audio.name,
            ],
            cwd=work_dir,
            timeout_sec=timeout_sec,
            step_label="audio_mix",
        )

        # Stage 4: Overlay on-screen text + watermark + burn ASS subtitles -> Final MP4
        report(88, "Burning overlays, subtitles & exporting MP4")
        final_inputs = ["-i", visual_track.name, "-i", mixed_audio.name]
        v_chain = "[0:v]"
        filter_v: list[str] = []
        next_overlay_idx = 2

        if on_screen_text.strip():
            ost_path = work_dir / "on_screen_text.png"
            _create_on_screen_text_png(ost_path, on_screen_text.strip(), target_w, target_h)
            final_inputs.extend(["-i", ost_path.name])
            filter_v.append(
                f"{v_chain}[{next_overlay_idx}:v]overlay=0:0:enable='between(t,0,4.2)'[vost]"
            )
            v_chain = "[vost]"
            next_overlay_idx += 1

        if include_watermark and (watermark_text.strip() or (logo_path and logo_path.exists())):
            wm_path = work_dir / "watermark.png"
            _create_watermark_overlay_png(wm_path, watermark_text, logo_path)
            final_inputs.extend(["-i", wm_path.name])
            filter_v.append(f"{v_chain}[{next_overlay_idx}:v]overlay=0:0[vwm]")
            v_chain = "[vwm]"
            next_overlay_idx += 1

        if ass_subtitle_path and ass_subtitle_path.exists():
            local_ass = work_dir / "subtitles.ass"
            shutil.copy2(ass_subtitle_path, local_ass)
            # Relative filename inside work_dir avoids Windows drive-letter colon escaping pitfalls
            filter_v.append(f"{v_chain}ass=subtitles.ass[vfinal]")
            v_chain = "[vfinal]"

        final_cmd = [ffmpeg_exe, "-y", *final_inputs]
        if filter_v:
            final_cmd.extend(["-filter_complex", ";".join(filter_v), "-map", v_chain, "-map", "1:a"])
        else:
            final_cmd.extend(["-map", "0:v", "-map", "1:a"])

        final_cmd.extend(
            [
                "-c:v",
                "libx264",
                "-profile:v",
                "high",
                "-level",
                "4.1",
                "-preset",
                export_ff_preset,
                "-crf",
                export_crf,
                "-pix_fmt",
                "yuv420p",
                "-r",
                str(FPS),
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                "-shortest",
                str(output_mp4.resolve()),
            ]
        )
        _run_ffmpeg(final_cmd, cwd=work_dir, timeout_sec=timeout_sec, step_label="final_export")

        # Extract thumbnail frame at 1.2s (or 0.2s)
        report(96, "Generating thumbnail")
        _run_ffmpeg(
            [
                ffmpeg_exe,
                "-y",
                "-ss",
                "0.8",
                "-i",
                str(output_mp4.resolve()),
                "-vframes",
                "1",
                "-q:v",
                "2",
                str(thumbnail_png.resolve()),
            ],
            cwd=work_dir,
            timeout_sec=30,
            step_label="thumbnail",
        )

        final_duration = get_audio_duration_seconds(output_mp4)
        storage_manager.upload_file(output_mp4, f"outputs/{output_mp4.name}", "video/mp4")
        storage_manager.upload_local_path(thumbnail_png, "image/png")
        report(100, f"Completed {aspect_ratio} ({target_w}x{target_h}) MP4")
        return {
            "video_path": output_mp4,
            "thumbnail_path": thumbnail_png,
            "duration_sec": final_duration,
            "scene_durations": scene_durations,
        }
    finally:
        # Clean up temporary per-scene renders to save disk space
        shutil.rmtree(work_dir, ignore_errors=True)
