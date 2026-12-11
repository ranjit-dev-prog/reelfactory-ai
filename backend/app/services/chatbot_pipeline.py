"""Unified 4-stage asynchronous chatbot pipeline for single-prompt 9:16 Reel generation."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Optional

from app.config import get_settings
from app.database import db_session, safe_json_loads, utc_now_iso
from app.models import (
    ChatbotGenerateRequest,
    ChatbotJobCreatedOut,
    ChatbotJobStatusOut,
    ChatbotSceneOut,
    ChatbotStageItem,
)
from app.security import create_signed_media_token
from app.services.script_service import generate_script
from app.services.storage_service import storage_manager
from app.services.subtitle_service import generate_subtitles
from app.services.tts_service import CURATED_VOICES, generate_voiceover
from app.services.video_engine import assemble_vertical_reel
from app.services.visual_service import acquire_scene_visual, plan_scenes_for_script

logger = logging.getLogger("reelfactory.chatbot_pipeline")

_CHATBOT_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="chatbot-reel")

STAGE_DEFINITIONS: tuple[tuple[str, str], ...] = (
    ("script", "1. Story & Script"),
    ("audio", "2. Voiceover & BGM"),
    ("clips", "3. Visual Clips & Subtitles"),
    ("render", "4. Final 9:16 Render"),
)


def _initial_stages() -> list[dict[str, str]]:
    return [
        {"key": key, "label": label, "status": "pending"}
        for key, label in STAGE_DEFINITIONS
    ]


def _set_stage_state(
    stages: list[dict[str, str]],
    active_key: Optional[str] = None,
    completed_keys: tuple[str, ...] = (),
    failed_key: Optional[str] = None,
) -> list[dict[str, str]]:
    updated: list[dict[str, str]] = []
    for item in stages:
        key = item["key"]
        status = item.get("status", "pending")
        if key in completed_keys:
            status = "completed"
        elif failed_key and key == failed_key:
            status = "failed"
        elif active_key and key == active_key:
            status = "running"
        updated.append({"key": key, "label": item["label"], "status": status})
    return updated


def _resolve_client_media_url(file_path: str | Path | None) -> Optional[str]:
    """Return a playable URL (GCS signed/public, signed /media, or static /outputs /storage)."""
    if not file_path:
        return None
    settings = get_settings()
    if storage_manager.is_remote_configured():
        remote_url = storage_manager.get_access_url(file_path)
        if remote_url and remote_url.startswith("http"):
            return remote_url

    rel_key = storage_manager.object_key_for_path(file_path)
    if not rel_key:
        return None
    clean_key = rel_key.lstrip("/")

    if settings.require_user_auth or settings.api_auth_token:
        sig = create_signed_media_token(clean_key, ttl_seconds=3600)
        return f"/media/{clean_key}?sig={sig}"

    if clean_key.startswith("outputs/"):
        return f"/outputs/{clean_key[len('outputs/'):]}"
    return f"/storage/{clean_key}"


def _persist_job_state(
    job_id: str,
    status: str,
    progress: int,
    current_step: str,
    payload: dict[str, Any],
    error_message: Optional[str] = None,
) -> None:
    completed_at = utc_now_iso() if status in ("completed", "failed") else None
    payload["updated_at"] = utc_now_iso()
    with db_session() as conn:
        conn.execute(
            """
            UPDATE jobs
            SET status = ?, progress = ?, current_step = ?, metadata_json = ?, error_message = ?, completed_at = ?
            WHERE id = ?
            """,
            (
                status,
                int(progress),
                current_step,
                json.dumps(payload),
                error_message,
                completed_at,
                job_id,
            ),
        )


def _derive_topic_title(prompt: str) -> str:
    clean = " ".join(prompt.split()).strip()
    if len(clean) <= 90:
        return clean
    return clean[:87].rsplit(" ", 1)[0].strip() + "..."


def _detect_category(prompt: str) -> str:
    low = prompt.lower()
    if any(w in low for w in ("sleep", "brain", "psych", "mind", "habit", "memory")):
        return "Science"
    if any(w in low for w in ("space", "planet", "star", "black hole", "galaxy", "mars")):
        return "Space"
    if any(w in low for w in ("ai", "tech", "code", "robot", "software", "chip")):
        return "AI"
    if any(w in low for w in ("history", "ancient", "mystery", "secret", "empire")):
        return "Storytelling"
    return "Future Technology"


def _normalize_voice(voice_name: str) -> str:
    cleaned = voice_name.strip()
    if any(v.get("id") == cleaned for v in CURATED_VOICES):
        return cleaned
    return cleaned or CURATED_VOICES[0]["id"]


async def _run_chatbot_pipeline_async(
    job_id: str,
    project_id: str,
    req: ChatbotGenerateRequest,
) -> None:
    topic_title = _derive_topic_title(req.prompt)
    category = _detect_category(req.prompt)
    voice_name = _normalize_voice(req.voice_name)
    state: dict[str, Any] = {
        "kind": "chatbot_pipeline",
        "prompt": req.prompt,
        "tone": req.tone,
        "duration_seconds": req.duration_seconds,
        "voice_name": voice_name,
        "stages": _initial_stages(),
        "script": None,
        "audio_url": None,
        "clips": [],
        "video_url": None,
        "thumbnail_url": None,
        "storage_url": None,
        "duration_sec": None,
    }
    active_stage = "script"

    try:
        # Stage 1: Story & Scene-by-Scene Script
        active_stage = "script"
        state["stages"] = _set_stage_state(state["stages"], active_key="script")
        _persist_job_state(job_id, "script", 12, "Generating story & scene-by-scene script...", state)

        scene_count = 3 if req.duration_seconds <= 18 else (5 if req.duration_seconds <= 35 else 6)
        tone_notes = f"Style tone: {req.tone}. Keep narration crisp for a {req.duration_seconds}s reel."
        script_obj = await generate_script(
            topic_title=topic_title,
            category=category,
            target_duration_sec=req.duration_seconds,
            provider="auto",
            tone_notes=tone_notes,
        )
        script_parts = script_obj.model_dump()
        planned_scenes = await plan_scenes_for_script(
            topic_title=topic_title,
            category=category,
            script_parts=script_parts,
            scene_count=scene_count,
            provider="auto",
        )
        chatbot_script = dict(script_parts)
        chatbot_script["scenes"] = [
            {
                "scene_index": int(s["scene_index"]),
                "narration": str(s.get("narration_segment") or ""),
                "visual_prompt": str(s.get("image_prompt") or s.get("visual_description") or ""),
                "camera_movement": str(s.get("camera_movement") or "zoom_in"),
            }
            for s in planned_scenes
        ]
        state["script"] = chatbot_script
        state["stages"] = _set_stage_state(state["stages"], completed_keys=("script",))

        now = utc_now_iso()
        with db_session() as conn:
            conn.execute(
                """
                UPDATE projects
                SET script_json = ?, script_approved = 1, caption_text = ?, hashtags_json = ?,
                    voice_name = ?, music_track = ?, status = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    json.dumps(script_parts),
                    script_obj.caption_text,
                    json.dumps(script_obj.hashtags),
                    voice_name,
                    req.music_track,
                    "script_ready",
                    now,
                    project_id,
                ),
            )

        # Stage 2: AI Voiceover & Background Music
        active_stage = "audio"
        state["stages"] = _set_stage_state(state["stages"], active_key="audio", completed_keys=("script",))
        _persist_job_state(job_id, "audio", 35, "Synthesizing AI voiceover & background audio...", state)

        vo = await generate_voiceover(
            project_id=project_id,
            text=script_obj.full_narration,
            voice_name=voice_name,
            rate="+0%",
            engine="auto",
        )
        audio_path = Path(vo["audio_path"])
        audio_dur = float(vo["duration_sec"])
        storage_manager.upload_local_path(audio_path)
        audio_url = _resolve_client_media_url(audio_path)
        state["audio_url"] = audio_url
        state["duration_sec"] = round(audio_dur, 2)
        state["stages"] = _set_stage_state(state["stages"], completed_keys=("script", "audio"))

        with db_session() as conn:
            conn.execute(
                """
                UPDATE projects
                SET voiceover_path = ?, voiceover_duration_sec = ?, voiceover_word_timings_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    str(audio_path),
                    audio_dur,
                    json.dumps(vo.get("word_timings") or []),
                    utc_now_iso(),
                    project_id,
                ),
            )

        # Stage 3: Visual Video Clips & Word-Level Subtitles
        active_stage = "clips"
        state["stages"] = _set_stage_state(
            state["stages"], active_key="clips", completed_keys=("script", "audio")
        )
        _persist_job_state(job_id, "clips", 55, "Fetching visual clips & generating word-level subtitles...", state)

        used_urls: set[str] = set()
        per_scene_dur = round(max(1.8, audio_dur / max(1, len(planned_scenes))), 2)
        scene_rows_for_render: list[dict[str, Any]] = []
        clips_out: list[dict[str, Any]] = []

        with db_session() as conn:
            conn.execute("DELETE FROM scenes WHERE project_id = ?", (project_id,))

        for idx, s in enumerate(planned_scenes):
            dest_img, source_type, attribution = await acquire_scene_visual(
                project_id=project_id,
                scene=s,
                total_scenes=len(planned_scenes),
                topic_title=topic_title,
                category=category,
                source_mode="auto_free",
                used_urls=used_urls,
            )
            storage_manager.upload_local_path(dest_img)
            img_url = _resolve_client_media_url(dest_img)
            scene_id = uuid.uuid4().hex[:10]
            scene_record = {
                "id": scene_id,
                "project_id": project_id,
                "scene_index": idx,
                "narration_segment": str(s.get("narration_segment") or ""),
                "visual_description": str(s.get("visual_description") or ""),
                "search_keywords": str(s.get("search_keywords") or ""),
                "image_prompt": str(s.get("image_prompt") or ""),
                "camera_movement": str(s.get("camera_movement") or "zoom_in"),
                "image_path": str(dest_img),
                "image_source": source_type,
                "attribution": attribution,
                "duration_sec": per_scene_dur,
            }
            scene_rows_for_render.append(scene_record)
            clips_out.append(
                {
                    "scene_index": idx,
                    "narration": scene_record["narration_segment"],
                    "visual_prompt": scene_record["image_prompt"],
                    "camera_movement": scene_record["camera_movement"],
                    "image_url": img_url,
                    "duration_sec": per_scene_dur,
                    "source_attribution": attribution,
                }
            )
            with db_session() as conn:
                conn.execute(
                    """
                    INSERT INTO scenes (
                        id, project_id, scene_index, narration_segment, visual_description,
                        search_keywords, image_prompt, camera_movement, image_path,
                        image_source, attribution, duration_sec, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        scene_id,
                        project_id,
                        idx,
                        scene_record["narration_segment"],
                        scene_record["visual_description"],
                        scene_record["search_keywords"],
                        scene_record["image_prompt"],
                        scene_record["camera_movement"],
                        str(dest_img),
                        source_type,
                        attribution,
                        per_scene_dur,
                        utc_now_iso(),
                    ),
                )

        sub_res = await generate_subtitles(
            project_id=project_id,
            audio_path=audio_path,
            narration_text=script_obj.full_narration,
            audio_duration_sec=audio_dur,
            stored_word_timings=vo.get("word_timings") or [],
            engine="auto",
        )
        ass_path = Path(sub_res["ass_path"])
        srt_path = Path(sub_res["srt_path"])
        storage_manager.upload_local_path(ass_path)
        storage_manager.upload_local_path(srt_path)

        state["clips"] = clips_out
        state["stages"] = _set_stage_state(state["stages"], completed_keys=("script", "audio", "clips"))
        with db_session() as conn:
            conn.execute(
                """
                UPDATE projects
                SET subtitle_srt_path = ?, subtitle_ass_path = ?, subtitle_engine = ?,
                    subtitle_segments_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    str(srt_path),
                    str(ass_path),
                    sub_res["engine_used"],
                    json.dumps(sub_res["segments"]),
                    utc_now_iso(),
                    project_id,
                ),
            )

        # Stage 4: FFmpeg Final Reel Edit & Render
        active_stage = "render"
        state["stages"] = _set_stage_state(
            state["stages"], active_key="render", completed_keys=("script", "audio", "clips")
        )
        _persist_job_state(job_id, "render", 78, "Editing & rendering final 9:16 MP4 reel via FFmpeg...", state)

        def _render_progress(pct: int, msg: str) -> None:
            mapped = min(98, max(78, 78 + int(pct * 0.2)))
            _persist_job_state(job_id, "render", mapped, msg, state)

        render_res = assemble_vertical_reel(
            project_id=project_id,
            scenes=scene_rows_for_render,
            voiceover_path=audio_path,
            ass_subtitle_path=ass_path,
            music_track=req.music_track,
            music_volume=0.14,
            sfx_enabled=True,
            include_watermark=req.include_watermark,
            watermark_text="",
            logo_path=None,
            progress_cb=_render_progress,
            aspect_ratio=req.aspect_ratio,
            export_preset="high",
        )

        video_path = Path(render_res["video_path"])
        thumb_path = Path(render_res["thumbnail_path"])
        video_url = _resolve_client_media_url(video_path)
        thumbnail_url = _resolve_client_media_url(thumb_path)

        state["video_url"] = video_url
        state["thumbnail_url"] = thumbnail_url
        state["storage_url"] = render_res.get("storage_url") or video_url
        state["duration_sec"] = float(render_res["duration_sec"])
        state["stages"] = _set_stage_state(
            state["stages"], completed_keys=("script", "audio", "clips", "render")
        )

        done_at = utc_now_iso()
        with db_session() as conn:
            conn.execute(
                """
                UPDATE projects
                SET video_path = ?, thumbnail_path = ?, video_duration_sec = ?, status = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    str(video_path),
                    str(thumb_path),
                    float(render_res["duration_sec"]),
                    "completed",
                    done_at,
                    project_id,
                ),
            )
        _persist_job_state(job_id, "completed", 100, "Final 9:16 MP4 reel ready to preview & download.", state)
    except Exception as exc:
        logger.exception("Chatbot pipeline job %s failed", job_id)
        state["stages"] = _set_stage_state(state["stages"], failed_key=active_stage)
        with db_session() as conn:
            conn.execute(
                "UPDATE projects SET status = ?, error_message = ?, updated_at = ? WHERE id = ?",
                ("failed", str(exc), utc_now_iso(), project_id),
            )
        _persist_job_state(job_id, "failed", 0, "Generation failed.", state, error_message=str(exc))


def _execute_chatbot_pipeline_sync(
    job_id: str,
    project_id: str,
    req_data: dict[str, Any],
) -> None:
    req = ChatbotGenerateRequest(**req_data)
    asyncio.run(_run_chatbot_pipeline_async(job_id, project_id, req))


def dispatch_chatbot_job_worker(
    job_id: str,
    project_id: str,
    req_data: dict[str, Any],
) -> None:
    """FastAPI BackgroundTasks entrypoint that dispatches execution onto the worker pool."""
    _CHATBOT_EXECUTOR.submit(_execute_chatbot_pipeline_sync, job_id, project_id, req_data)


def create_chatbot_pipeline_job_record(
    req: ChatbotGenerateRequest,
    user_id: Optional[str] = None,
) -> tuple[ChatbotJobCreatedOut, dict[str, Any]]:
    """Persist initial queued job + project row immediately (<100ms) for BackgroundTasks dispatch."""
    settings = get_settings()
    settings.ensure_directories()

    project_id = uuid.uuid4().hex[:12]
    job_id = uuid.uuid4().hex[:12]
    now = utc_now_iso()
    topic_title = _derive_topic_title(req.prompt)
    category = _detect_category(req.prompt)
    normalized_voice = _normalize_voice(req.voice_name)

    initial_state = {
        "kind": "chatbot_pipeline",
        "prompt": req.prompt,
        "tone": req.tone,
        "duration_seconds": req.duration_seconds,
        "voice_name": normalized_voice,
        "stages": _initial_stages(),
        "script": None,
        "audio_url": None,
        "clips": [],
        "video_url": None,
        "thumbnail_url": None,
        "storage_url": None,
        "duration_sec": None,
        "updated_at": now,
    }

    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO projects (
                id, user_id, title, category, voice_name, music_track,
                status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                user_id,
                topic_title,
                category,
                normalized_voice,
                req.music_track,
                "queued",
                now,
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO jobs (
                id, project_id, job_type, status, progress, current_step, metadata_json, started_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                project_id,
                "chatbot_reel",
                "queued",
                0,
                "Queued for story & script generation",
                json.dumps(initial_state),
                now,
                now,
            ),
        )

    created = ChatbotJobCreatedOut(
        job_id=job_id,
        project_id=project_id,
        status="queued",
        progress=0,
        current_step="Queued for story & script generation",
    )
    return created, req.model_dump()


def enqueue_chatbot_pipeline_job(
    req: ChatbotGenerateRequest,
    user_id: Optional[str] = None,
) -> ChatbotJobCreatedOut:
    """Persist initial queued job + project row immediately and launch async worker thread."""
    created, req_data = create_chatbot_pipeline_job_record(req, user_id=user_id)
    dispatch_chatbot_job_worker(created.job_id, created.project_id, req_data)
    return created


def get_chatbot_job_status(job_id: str) -> tuple[Optional[ChatbotJobStatusOut], Optional[str]]:
    """Return structured chatbot job progress, stages, script, audio, clips, and video URLs + owner user_id."""
    with db_session() as conn:
        row = conn.execute(
            """
            SELECT j.*, p.user_id AS owner_user_id, p.video_path AS proj_video_path,
                   p.voiceover_path AS proj_audio_path, p.thumbnail_path AS proj_thumb_path
            FROM jobs j
            LEFT JOIN projects p ON p.id = j.project_id
            WHERE j.id = ?
            """,
            (job_id,),
        ).fetchone()
    if not row:
        return None, None

    raw_meta = row["metadata_json"] if "metadata_json" in row.keys() else None
    state = safe_json_loads(raw_meta, {})
    if not isinstance(state, dict):
        state = {}

    stages_raw = state.get("stages") or _initial_stages()
    stages = [ChatbotStageItem(**s) for s in stages_raw if isinstance(s, dict)]
    clips_raw = state.get("clips") or []
    clips = [ChatbotSceneOut(**c) for c in clips_raw if isinstance(c, dict)]

    video_url = state.get("video_url") or _resolve_client_media_url(row["proj_video_path"])
    audio_url = state.get("audio_url") or _resolve_client_media_url(row["proj_audio_path"])
    thumbnail_url = state.get("thumbnail_url") or _resolve_client_media_url(row["proj_thumb_path"])

    return (
        ChatbotJobStatusOut(
            job_id=row["id"],
            project_id=row["project_id"],
            status=row["status"],
            progress=int(row["progress"] or 0),
            current_step=row["current_step"] or "",
            tone=str(state.get("tone") or "Engaging"),
            duration_seconds=int(state.get("duration_seconds") or 30),
            voice_name=str(state.get("voice_name") or "en-US-AndrewNeural"),
            stages=stages,
            script=state.get("script"),
            audio_url=audio_url,
            clips=clips,
            video_url=video_url,
            thumbnail_url=thumbnail_url,
            storage_url=state.get("storage_url"),
            duration_sec=state.get("duration_sec"),
            error_message=row["error_message"],
            created_at=row["created_at"],
            updated_at=state.get("updated_at") or row["completed_at"] or row["created_at"],
        ),
        row["owner_user_id"],
    )
