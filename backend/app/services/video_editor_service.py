"""FFmpeg clip analyzer, AI auto-arranger, and multi-aspect Video Editor render engine."""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Optional

from PIL import Image

from app.config import get_settings, resolve_ffmpeg_executable
from app.database import db_session, safe_json_loads, utc_now_iso
from app.models import (
    EditorTimelineOut,
    TimelineClipSegment,
)
from app.services.ai_provider import (
    AIProviderError,
    generate_json_with_gemini,
    generate_json_with_ollama,
    probe_ollama,
)
from app.services.job_manager import _RENDER_EXECUTOR
from app.services.music_service import ensure_builtin_music_track
from app.services.project_repo import _storage_url
from app.services.storage_service import storage_manager
from app.services.task_queue import dispatch_internal_task, is_cloud_tasks_enabled
from app.services.tts_service import get_audio_duration_seconds
from app.services.video_engine import (
    ASPECT_DIMENSIONS,
    COLOR_FILTER_MAP,
    EXPORT_PRESET_MAP,
    FPS,
    XFADE_SEC,
    _create_watermark_overlay_png,
    _run_ffmpeg,
    _zoompan_expr,
)

logger = logging.getLogger("reelfactory.editor")


def probe_media_metadata(file_path: Path, media_type: str) -> dict[str, Any]:
    """Extract real dimensions, duration, fps, and audio presence via Pillow/FFmpeg."""
    if media_type == "image":
        with Image.open(file_path) as img:
            w, h = img.size
        return {
            "duration_sec": 5.0,
            "width": int(w),
            "height": int(h),
            "fps": 30.0,
            "has_audio": False,
        }

    ffmpeg_exe = resolve_ffmpeg_executable(get_settings().ffmpeg_path_override)
    if not ffmpeg_exe:
        raise RuntimeError("FFmpeg executable not found for video clip inspection.")

    proc = subprocess.run(
        [ffmpeg_exe, "-i", str(file_path)],
        capture_output=True,
        text=True,
        timeout=20,
    )
    stderr = proc.stderr or ""
    dur = 5.0
    dm = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", stderr)
    if dm:
        hrs, mins, secs = int(dm.group(1)), int(dm.group(2)), float(dm.group(3))
        dur = max(0.5, round(hrs * 3600 + mins * 60 + secs, 3))

    width, height = 1080, 1920
    for line in stderr.splitlines():
        if "Video:" in line:
            rm = re.search(r"\b(\d{2,5})x(\d{2,5})\b", line)
            if rm:
                width, height = int(rm.group(1)), int(rm.group(2))
            break

    fps = 30.0
    fm = re.search(r"(\d+(?:\.\d+)?)\s*fps", stderr)
    if fm:
        fps = max(1.0, float(fm.group(1)))

    has_audio = "Audio:" in stderr
    return {
        "duration_sec": dur,
        "width": width,
        "height": height,
        "fps": fps,
        "has_audio": has_audio,
    }


def extract_media_thumbnail(file_path: Path, media_type: str, dest_png: Path, duration_sec: float) -> Path:
    dest_png.parent.mkdir(parents=True, exist_ok=True)
    if media_type == "image":
        with Image.open(file_path) as img:
            thumb = img.convert("RGB")
            thumb.thumbnail((540, 960), Image.Resampling.LANCZOS)
            thumb.save(dest_png, format="PNG")
        return dest_png

    ffmpeg_exe = resolve_ffmpeg_executable(get_settings().ffmpeg_path_override)
    if not ffmpeg_exe:
        raise RuntimeError("FFmpeg required to generate clip thumbnail.")
    seek = min(0.8, max(0.0, duration_sec * 0.2))
    _run_ffmpeg(
        [
            ffmpeg_exe,
            "-y",
            "-ss",
            f"{seek:.2f}",
            "-i",
            str(file_path.resolve()),
            "-vframes",
            "1",
            "-q:v",
            "2",
            str(dest_png.resolve()),
        ],
        cwd=dest_png.parent,
        timeout_sec=30,
        step_label="clip_thumb",
    )
    return dest_png


async def auto_arrange_clips(
    topic_title: str,
    script_text: str,
    clips: list[dict[str, Any]],
    target_duration_sec: int = 30,
    provider: str = "auto",
) -> tuple[list[TimelineClipSegment], str]:
    """Analyze uploaded clips and arrange trimmed segments cleanly to fit target duration."""
    settings = get_settings()
    clip_summaries = [
        {
            "clip_id": c["id"],
            "title": c["title"],
            "media_type": c["media_type"],
            "duration_sec": round(float(c["duration_sec"]), 2),
        }
        for c in clips
    ]

    transitions = ["fade", "wipeleft", "smoothleft", "fadeblack", "slideleft"]
    per_dur = round(max(2.0, min(8.0, target_duration_sec / max(1, len(clips)))), 2)
    fallback_segments = [
        TimelineClipSegment(
            clip_id=c["id"],
            trim_start=0.0,
            trim_end=round(min(float(c["duration_sec"]), per_dur), 2),
            speed=1.0,
            transition=transitions[i % len(transitions)],
            text_label="",
        )
        for i, c in enumerate(clips)
    ]

    if provider == "rule_based":
        return fallback_segments, "rule_based_proportional"

    sys_inst = "You are a video editor planning clip trims and transitions. Return strict JSON only."
    prompt = f"""Select and order segments from these uploaded clips for a {target_duration_sec}s video about "{topic_title}".
Script focus: "{script_text[:350]}"
Clips: {json.dumps(clip_summaries)}

Return JSON with key "segments": array of objects each with:
- "clip_id": matching clip_id
- "trim_start": number (>=0)
- "trim_end": number (<= clip duration_sec, > trim_start)
- "speed": number between 0.8 and 1.5
- "transition": one of {transitions}
- "text_label": short optional 2-4 word label
"""
    valid_ids = {c["id"]: c for c in clips}
    parsed: list[dict[str, Any]] = []
    used_engine = "rule_based_proportional"

    if provider in ("auto", "gemini") and settings.gemini_api_key:
        try:
            data, used_engine = await generate_json_with_gemini(prompt, sys_inst)
            parsed = data.get("segments", [])
        except AIProviderError:
            if provider == "gemini":
                raise

    if not parsed and provider in ("auto", "ollama"):
        ok, _ = await probe_ollama()
        if ok:
            try:
                data, used_engine = await generate_json_with_ollama(prompt, sys_inst)
                parsed = data.get("segments", [])
            except AIProviderError:
                if provider == "ollama":
                    raise

    if not parsed:
        return fallback_segments, "rule_based_proportional"

    arranged: list[TimelineClipSegment] = []
    for i, item in enumerate(parsed):
        if not isinstance(item, dict):
            continue
        cid = str(item.get("clip_id") or "")
        clip = valid_ids.get(cid)
        if not clip:
            continue
        max_dur = max(1.0, float(clip["duration_sec"]))
        t_start = max(0.0, min(max_dur - 0.5, float(item.get("trim_start") or 0.0)))
        raw_end = float(item.get("trim_end") or min(max_dur, t_start + per_dur))
        t_end = max(t_start + 0.6, min(max_dur, raw_end))
        spd = max(0.5, min(2.0, float(item.get("speed") or 1.0)))
        tr = str(item.get("transition") or transitions[i % len(transitions)])
        if tr not in transitions:
            tr = transitions[i % len(transitions)]
        arranged.append(
            TimelineClipSegment(
                clip_id=cid,
                trim_start=round(t_start, 2),
                trim_end=round(t_end, 2),
                speed=round(spd, 2),
                transition=tr,  # type: ignore[arg-type]
                text_label=str(item.get("text_label") or "")[:80],
            )
        )
    return (arranged or fallback_segments), (used_engine if arranged else "rule_based_proportional")


def row_to_timeline_out(row) -> EditorTimelineOut:
    raw_clips = safe_json_loads(row["clips_json"], [])
    clips = [TimelineClipSegment(**c) for c in raw_clips if isinstance(c, dict)]
    return EditorTimelineOut(
        id=row["id"],
        title=row["title"],
        aspect_ratio=row["aspect_ratio"],
        export_preset=row["export_preset"],
        color_preset=row["color_preset"],
        text_overlay_text=row["text_overlay_text"],
        text_overlay_position=row["text_overlay_position"],
        watermark_enabled=bool(row["watermark_enabled"]),
        watermark_text=row["watermark_text"],
        music_track=row["music_track"],
        music_volume=float(row["music_volume"]),
        clips=clips,
        status=row["status"],
        progress=int(row["progress"]),
        current_step=row["current_step"],
        output_url=_storage_url(row["output_path"]),
        thumbnail_url=_storage_url(row["thumbnail_path"]),
        storage_url=row["storage_url"],
        output_duration_sec=row["output_duration_sec"],
        error_message=row["error_message"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _write_overlay_ass(
    dest_ass: Path,
    width: int,
    height: int,
    duration_sec: float,
    title_text: str,
    position: str,
    segment_labels: list[tuple[float, float, str]],
) -> Optional[Path]:
    entries: list[str] = []
    if title_text.strip():
        align = {"top": 8, "center": 5, "bottom": 2}.get(position, 8)
        margin_v = 110 if position != "center" else 0
        safe_txt = title_text.strip().replace("\\", "\\\\").replace("{", "").replace("}", "")
        entries.append(("main", align, margin_v, 0.0, max(1.5, duration_sec), f"{{\\fad(350,350)}}{safe_txt}"))

    label_events: list[str] = []
    for st, en, lbl in segment_labels:
        if lbl.strip():
            safe_lbl = lbl.strip().replace("\\", "\\\\").replace("{", "").replace("}", "")
            label_events.append((st, en, f"{{\\fad(200,200)}}{safe_lbl}"))

    if not entries and not label_events:
        return None

    def fmt(sec: float) -> str:
        cs_tot = max(0, int(round(sec * 100)))
        h, r = divmod(cs_tot, 360_000)
        m, r = divmod(r, 6000)
        s, cs = divmod(r, 100)
        return f"{h}:{m:02d}:{s:02d}.{cs:02d}"

    align = entries[0][1] if entries else 8
    margin_v = entries[0][2] if entries else 110
    header = f"""[Script Info]
Title: ReelFactory Editor Overlays
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: TitleOverlay,Segoe UI,52,&H00FFFFFF,&H0038BDF8,&H00070B14,&H80000000,-1,0,0,0,100,100,0,0,1,3,2,{align},60,60,{margin_v},1
Style: LabelOverlay,Segoe UI,40,&H00F8E838,&H00FFFFFF,&H00070B14,&H80000000,-1,0,0,0,100,100,0,0,1,3,1,2,60,60,160,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    for _, _, _, st, en, txt in entries:
        lines.append(f"Dialogue: 0,{fmt(st)},{fmt(en)},TitleOverlay,,0,0,0,,{txt}")
    for st, en, txt in label_events:
        lines.append(f"Dialogue: 1,{fmt(st)},{fmt(en)},LabelOverlay,,0,0,0,,{txt}")
    dest_ass.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    return dest_ass


def _update_timeline_progress(timeline_id: str, status: str, progress: int, step: str, error: Optional[str] = None) -> None:
    with db_session() as conn:
        conn.execute(
            """
            UPDATE editor_timelines
            SET status = ?, progress = ?, current_step = ?, error_message = ?, updated_at = ?
            WHERE id = ?
            """,
            (status, progress, step, error, utc_now_iso(), timeline_id),
        )


def enqueue_timeline_render(timeline_id: str) -> EditorTimelineOut:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM editor_timelines WHERE id = ?", (timeline_id,)).fetchone()
        if not row:
            raise KeyError("Editor timeline not found.")
        clips = safe_json_loads(row["clips_json"], [])
        if not clips:
            raise ValueError("Add at least one clip or image to the timeline before rendering.")
        if row["status"] in ("queued", "rendering"):
            return row_to_timeline_out(row)
        conn.execute(
            """
            UPDATE editor_timelines
            SET status = 'queued', progress = 3, current_step = 'Queued for FFmpeg Video Editor',
                error_message = NULL, updated_at = ?
            WHERE id = ?
            """,
            (utc_now_iso(), timeline_id),
        )
        updated = conn.execute("SELECT * FROM editor_timelines WHERE id = ?", (timeline_id,)).fetchone()

    if not (
        is_cloud_tasks_enabled()
        and dispatch_internal_task(
            "/internal/tasks/render-timeline",
            {"timeline_id": timeline_id},
        )
    ):
        _RENDER_EXECUTOR.submit(_execute_timeline_render, timeline_id)
    return row_to_timeline_out(updated)


def _execute_timeline_render(timeline_id: str) -> None:
    settings = get_settings()
    ffmpeg_exe = resolve_ffmpeg_executable(settings.ffmpeg_path_override)
    if not ffmpeg_exe:
        _update_timeline_progress(timeline_id, "failed", 0, "Failed", "FFmpeg executable is missing.")
        return

    work_dir = settings.temp_dir / f"editor_{timeline_id}"
    if work_dir.exists():
        shutil.rmtree(work_dir, ignore_errors=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    try:
        _update_timeline_progress(timeline_id, "rendering", 8, "Loading clips & timeline config")
        with db_session() as conn:
            row = conn.execute("SELECT * FROM editor_timelines WHERE id = ?", (timeline_id,)).fetchone()
            if not row:
                raise RuntimeError("Timeline deleted during render.")
            tl = row_to_timeline_out(row)
            clip_ids = [c.clip_id for c in tl.clips]
            clip_map: dict[str, Any] = {}
            for cid in clip_ids:
                crow = conn.execute("SELECT * FROM media_clips WHERE id = ?", (cid,)).fetchone()
                if crow:
                    clip_map[cid] = dict(crow)

        target_w, target_h = ASPECT_DIMENSIONS.get(tl.aspect_ratio, (1080, 1920))
        color_filter = COLOR_FILTER_MAP.get(tl.color_preset, "")
        crf, ff_preset = EXPORT_PRESET_MAP.get(tl.export_preset, ("18", "medium"))
        timeout_sec = settings.ffmpeg_timeout_seconds

        segment_files: list[Path] = []
        segment_durations: list[float] = []
        segment_labels: list[tuple[float, float, str]] = []
        t_cursor = 0.0

        for idx, seg in enumerate(tl.clips):
            clip = clip_map.get(seg.clip_id)
            clip_file = storage_manager.ensure_local_file(clip["file_path"]) if clip else None
            if not clip or not clip_file or not clip_file.exists():
                raise RuntimeError(f"Clip {seg.clip_id} file is missing from storage.")

            pct = 12 + int((idx / max(1, len(tl.clips))) * 48)
            _update_timeline_progress(
                timeline_id, "rendering", pct, f"Processing clip {idx + 1}/{len(tl.clips)} ({clip['title']})"
            )
            seg_mp4 = work_dir / f"seg_{idx:02d}.mp4"
            raw_dur = float(clip["duration_sec"])
            trim_start = max(0.0, min(max(0.0, raw_dur - 0.3), seg.trim_start))
            trim_end = min(raw_dur, seg.trim_end) if seg.trim_end else raw_dur
            src_len = max(0.6, trim_end - trim_start)
            speed = max(0.5, min(2.0, seg.speed))
            out_dur = round(max(0.6, src_len / speed), 2)

            if clip["media_type"] == "image":
                frames = max(24, int(round(out_dur * FPS)))
                super_w, super_h = int(target_w * 4 / 3), int(target_h * 4 / 3)
                vf_parts = [
                    f"scale={super_w}:{super_h}:force_original_aspect_ratio=increase:flags=lanczos",
                    f"crop={super_w}:{super_h}",
                    "setsar=1",
                    _zoompan_expr("zoom_in", frames, target_w, target_h),
                ]
                if color_filter:
                    vf_parts.append(color_filter)
                vf_parts.append("format=yuv420p")
                _run_ffmpeg(
                    [
                        ffmpeg_exe,
                        "-y",
                        "-loop",
                        "1",
                        "-i",
                        str(clip_file.resolve()),
                        "-f",
                        "lavfi",
                        "-i",
                        "anullsrc=channel_layout=stereo:sample_rate=44100",
                        "-vf",
                        ",".join(vf_parts),
                        "-t",
                        f"{out_dur:.2f}",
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
                        "-c:a",
                        "aac",
                        "-b:a",
                        "192k",
                        "-shortest",
                        seg_mp4.name,
                    ],
                    cwd=work_dir,
                    timeout_sec=timeout_sec,
                    step_label=f"editor_seg_img_{idx + 1}",
                )
            else:
                vf_parts = [
                    f"setpts=PTS/{speed:.3f}",
                    f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase:flags=lanczos",
                    f"crop={target_w}:{target_h}",
                    "setsar=1",
                ]
                if color_filter:
                    vf_parts.append(color_filter)
                vf_parts.append("format=yuv420p")
                cmd = [
                    ffmpeg_exe,
                    "-y",
                    "-ss",
                    f"{trim_start:.2f}",
                    "-t",
                    f"{src_len:.2f}",
                    "-i",
                    str(clip_file.resolve()),
                ]
                if clip["has_audio"]:
                    cmd.extend(
                        [
                            "-vf",
                            ",".join(vf_parts),
                            "-af",
                            f"atempo={speed:.3f},aresample=44100,aformat=channel_layouts=stereo",
                        ]
                    )
                else:
                    cmd.extend(
                        [
                            "-f",
                            "lavfi",
                            "-i",
                            "anullsrc=channel_layout=stereo:sample_rate=44100",
                            "-vf",
                            ",".join(vf_parts),
                            "-map",
                            "0:v",
                            "-map",
                            "1:a",
                        ]
                    )
                cmd.extend(
                    [
                        "-t",
                        f"{out_dur:.2f}",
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
                        "-c:a",
                        "aac",
                        "-b:a",
                        "192k",
                        "-shortest",
                        seg_mp4.name,
                    ]
                )
                _run_ffmpeg(cmd, cwd=work_dir, timeout_sec=timeout_sec, step_label=f"editor_seg_vid_{idx + 1}")

            segment_files.append(seg_mp4)
            actual_seg_dur = get_audio_duration_seconds(seg_mp4)
            segment_durations.append(actual_seg_dur)
            if seg.text_label.strip():
                segment_labels.append((t_cursor, t_cursor + actual_seg_dur, seg.text_label))
            t_cursor += max(0.3, actual_seg_dur - (XFADE_SEC if idx < len(tl.clips) - 1 else 0.0))

        # Stage 2: Merge video transitions + audio
        _update_timeline_progress(timeline_id, "rendering", 68, "Merging timeline transitions & audio")
        merged_mp4 = work_dir / "merged.mp4"
        if len(segment_files) == 1:
            shutil.copy2(segment_files[0], merged_mp4)
        else:
            inputs: list[str] = []
            for sf in segment_files:
                inputs.extend(["-i", sf.name])
            v_parts: list[str] = []
            a_parts: list[str] = []
            prev_v = "[0:v]"
            prev_a = "[0:a]"
            offset_cursor = max(0.3, segment_durations[0] - XFADE_SEC)
            for idx in range(1, len(segment_files)):
                v_out = "[vout]" if idx == len(segment_files) - 1 else f"[vx{idx}]"
                a_out = "[aout]" if idx == len(segment_files) - 1 else f"[ax{idx}]"
                tr = tl.clips[idx].transition or "fade"
                v_parts.append(
                    f"{prev_v}[{idx}:v]xfade=transition={tr}:duration={XFADE_SEC:.2f}:offset={offset_cursor:.2f}{v_out}"
                )
                a_parts.append(
                    f"{prev_a}[{idx}:a]acrossfade=d={XFADE_SEC:.2f}{a_out}"
                )
                prev_v = v_out
                prev_a = a_out
                offset_cursor += max(0.3, segment_durations[idx] - XFADE_SEC)

            _run_ffmpeg(
                [
                    ffmpeg_exe,
                    "-y",
                    *inputs,
                    "-filter_complex",
                    ";".join([*v_parts, *a_parts]),
                    "-map",
                    "[vout]",
                    "-map",
                    "[aout]",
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
                    "-c:a",
                    "aac",
                    "-b:a",
                    "192k",
                    merged_mp4.name,
                ],
                cwd=work_dir,
                timeout_sec=timeout_sec,
                step_label="editor_merge",
            )

        # Stage 3: Mix music + overlays + watermark -> Final preset export
        _update_timeline_progress(timeline_id, "rendering", 84, f"Exporting {tl.aspect_ratio} ({tl.export_preset}) MP4")
        total_dur = get_audio_duration_seconds(merged_mp4)
        music_path = ensure_builtin_music_track(tl.music_track, duration_sec=max(40.0, total_dur + 5.0))

        output_mp4 = settings.editor_dir / f"edit_{timeline_id}.mp4"
        thumb_png = settings.thumbnails_dir / f"edit_{timeline_id}.png"

        final_inputs = ["-i", merged_mp4.name]
        fc_nodes: list[str] = []
        v_in = "[0:v]"
        v_map = "0:v"
        a_map = "0:a"
        next_idx = 1

        if music_path and music_path.exists() and tl.music_volume > 0:
            final_inputs.extend(["-stream_loop", "-1", "-i", str(music_path.resolve())])
            fc_nodes.append(
                f"[{next_idx}:a]atrim=0:{total_dur:.2f},aresample=44100,aformat=channel_layouts=stereo,"
                f"volume={tl.music_volume:.3f}[bgm]"
            )
            fc_nodes.append(f"[0:a][bgm]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[afinal]")
            a_map = "[afinal]"
            next_idx += 1

        ass_file = _write_overlay_ass(
            work_dir / "overlays.ass",
            target_w,
            target_h,
            total_dur,
            tl.text_overlay_text,
            tl.text_overlay_position,
            segment_labels,
        )
        if tl.watermark_enabled and tl.watermark_text.strip():
            wm_path = work_dir / "watermark.png"
            _create_watermark_overlay_png(wm_path, tl.watermark_text, None)
            final_inputs.extend(["-i", wm_path.name])
            fc_nodes.append(f"{v_in}[{next_idx}:v]overlay=0:0[vwm]")
            v_in = "[vwm]"
            v_map = "[vwm]"
            next_idx += 1

        if ass_file:
            fc_nodes.append(f"{v_in}ass=overlays.ass[vtext]")
            v_map = "[vtext]"

        cmd = [ffmpeg_exe, "-y", *final_inputs]
        if fc_nodes:
            cmd.extend(["-filter_complex", ";".join(fc_nodes), "-map", v_map, "-map", a_map])
        else:
            cmd.extend(["-map", "0:v", "-map", "0:a"])
        cmd.extend(
            [
                "-c:v",
                "libx264",
                "-preset",
                ff_preset,
                "-crf",
                crf,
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
        _run_ffmpeg(cmd, cwd=work_dir, timeout_sec=timeout_sec, step_label="editor_export")

        extract_media_thumbnail(output_mp4, "video", thumb_png, total_dur)
        final_dur = get_audio_duration_seconds(output_mp4)
        remote_url = storage_manager.upload_file(output_mp4, f"editor/{output_mp4.name}", "video/mp4")
        storage_manager.upload_local_path(thumb_png, "image/png")

        with db_session() as conn:
            conn.execute(
                """
                UPDATE editor_timelines
                SET status = 'completed', progress = 100, current_step = 'Export ready for download',
                    output_path = ?, thumbnail_path = ?, storage_url = ?, output_duration_sec = ?,
                    error_message = NULL, updated_at = ?
                WHERE id = ?
                """,
                (
                    str(output_mp4),
                    str(thumb_png),
                    remote_url,
                    final_dur,
                    utc_now_iso(),
                    timeline_id,
                ),
            )
    except Exception as exc:
        logger.exception("Editor timeline %s failed", timeline_id)
        _update_timeline_progress(timeline_id, "failed", 0, "Render failed", str(exc))
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
