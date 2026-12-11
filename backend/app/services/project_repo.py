"""Shared SQLite read/serialization helpers and temporary file hygiene."""

from __future__ import annotations

import shutil
import time
from typing import Any, Optional

from app.config import get_settings
from app.database import db_session, safe_json_loads
from app.security import create_signed_media_token
from app.services.storage_service import storage_manager
from app.models import (
    BrandSettingsModel,
    JobOut,
    ProjectOut,
    SceneOut,
    ScriptStructure,
)


def _storage_url(file_path: Optional[str]) -> Optional[str]:
    if not file_path:
        return None
    key = storage_manager.object_key_for_path(file_path)
    if key:
        settings = get_settings()
        if settings.api_auth_token or settings.require_user_auth:
            return f"/media/{key}?sig={create_signed_media_token(key)}"
        return f"/media/{key}"
    return None


def get_brand_settings() -> BrandSettingsModel:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM brand_settings WHERE id = 1").fetchone()
    if not row:
        return BrandSettingsModel(
            brand_name="Curiosity.exe",
            positioning="Interesting technology, science, AI and the future.",
        )
    return BrandSettingsModel(
        brand_name=row["brand_name"],
        positioning=row["positioning"],
        logo_path=row["logo_path"],
        watermark_text=row["watermark_text"],
        watermark_enabled=bool(row["watermark_enabled"]),
        subtitle_style=row["subtitle_style"],
        subtitle_primary_color=row["subtitle_primary_color"],
        subtitle_highlight_color=row["subtitle_highlight_color"],
        default_voice=row["default_voice"],
        default_voice_rate=row["default_voice_rate"],
        default_music_track=row["default_music_track"],
        outro_text=row["outro_text"],
        cta_text=row["cta_text"],
    )


def _build_project_out(row: Any, scene_rows: list[Any], job_row: Any) -> ProjectOut:
    pid = row["id"]
    scenes = [
        SceneOut(
            id=s["id"],
            project_id=s["project_id"],
            scene_index=s["scene_index"],
            narration_segment=s["narration_segment"],
            visual_description=s["visual_description"],
            search_keywords=(s["search_keywords"] if "search_keywords" in s.keys() else "") or "",
            image_prompt=s["image_prompt"],
            camera_movement=s["camera_movement"],
            visual_style=s["visual_style"],
            image_path=s["image_path"],
            image_url=_storage_url(s["image_path"]),
            image_source=s["image_source"],
            attribution=s["attribution"],
            duration_sec=s["duration_sec"],
        )
        for s in scene_rows
    ]

    latest_job = (
        JobOut(
            id=job_row["id"],
            project_id=job_row["project_id"],
            job_type=job_row["job_type"],
            status=job_row["status"],
            progress=job_row["progress"],
            current_step=job_row["current_step"],
            error_message=job_row["error_message"],
            started_at=job_row["started_at"],
            completed_at=job_row["completed_at"],
            created_at=job_row["created_at"],
        )
        if job_row
        else None
    )

    script_dict = safe_json_loads(row["script_json"], None)
    script_obj = ScriptStructure(**script_dict) if isinstance(script_dict, dict) else None
    hashtags = safe_json_loads(row["hashtags_json"], [])
    if not isinstance(hashtags, list):
        hashtags = []
    subtitle_segments = safe_json_loads(row["subtitle_segments_json"], [])
    if not isinstance(subtitle_segments, list):
        subtitle_segments = []

    return ProjectOut(
        id=pid,
        topic_id=row["topic_id"],
        title=row["title"],
        category=row["category"],
        target_audience=row["target_audience"],
        status=row["status"],
        script=script_obj,
        script_approved=bool(row["script_approved"]),
        voice_name=row["voice_name"],
        voice_rate=row["voice_rate"],
        voiceover_url=_storage_url(row["voiceover_path"]),
        voiceover_duration_sec=row["voiceover_duration_sec"],
        music_track=row["music_track"],
        music_volume=row["music_volume"],
        sfx_enabled=bool(row["sfx_enabled"]),
        subtitle_srt_url=_storage_url(row["subtitle_srt_path"]),
        subtitle_ass_url=_storage_url(row["subtitle_ass_path"]),
        subtitle_engine=row["subtitle_engine"],
        subtitle_segments=subtitle_segments,
        video_url=_storage_url(row["video_path"]),
        thumbnail_url=_storage_url(row["thumbnail_path"]),
        video_duration_sec=row["video_duration_sec"],
        caption_text=row["caption_text"],
        hashtags=hashtags,
        error_message=row["error_message"],
        scenes=scenes,
        latest_job=latest_job,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def get_project_out(project_id: str) -> Optional[ProjectOut]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not row:
            return None
        scene_rows = conn.execute(
            "SELECT * FROM scenes WHERE project_id = ? ORDER BY scene_index ASC",
            (project_id,),
        ).fetchall()
        job_row = conn.execute(
            "SELECT * FROM jobs WHERE project_id = ? ORDER BY created_at DESC LIMIT 1",
            (project_id,),
        ).fetchone()
        return _build_project_out(row, scene_rows, job_row)


def list_projects_out(
    status_filter: Optional[str] = None,
    owner_user_id: Optional[str] = None,
    limit: Optional[int] = None,
    offset: int = 0,
) -> list[ProjectOut]:
    with db_session() as conn:
        clauses: list[str] = []
        params: list[object] = []
        if status_filter:
            clauses.append("status = ?")
            params.append(status_filter)
        if owner_user_id:
            clauses.append("user_id = ?")
            params.append(owner_user_id)
        where_sql = f"WHERE {' AND '.join(clauses)} " if clauses else ""
        limit_sql = ""
        if limit is not None:
            limit_sql = " LIMIT ? OFFSET ?"
            params.extend([int(limit), max(0, int(offset))])
        rows = conn.execute(
            f"SELECT * FROM projects {where_sql}ORDER BY updated_at DESC{limit_sql}",
            tuple(params),
        ).fetchall()
        if not rows:
            return []

        project_ids = [r["id"] for r in rows]
        placeholders = ", ".join("?" for _ in project_ids)
        all_scenes = conn.execute(
            f"SELECT * FROM scenes WHERE project_id IN ({placeholders}) ORDER BY scene_index ASC",
            tuple(project_ids),
        ).fetchall()
        all_jobs = conn.execute(
            f"SELECT * FROM jobs WHERE project_id IN ({placeholders}) ORDER BY created_at DESC",
            tuple(project_ids),
        ).fetchall()

        scenes_by_pid: dict[str, list[Any]] = {}
        for s in all_scenes:
            scenes_by_pid.setdefault(str(s["project_id"]), []).append(s)

        latest_job_by_pid: dict[str, Any] = {}
        for j in all_jobs:
            pid_key = str(j["project_id"])
            if pid_key not in latest_job_by_pid:
                latest_job_by_pid[pid_key] = j

        return [
            _build_project_out(
                row,
                scenes_by_pid.get(str(row["id"]), []),
                latest_job_by_pid.get(str(row["id"])),
            )
            for row in rows
        ]


def cleanup_old_temp_files() -> int:
    """Remove expired temporary working directories older than TEMP_RETENTION_HOURS."""
    settings = get_settings()
    cutoff = time.time() - settings.temp_retention_hours * 3600
    removed = 0
    if not settings.temp_dir.exists():
        return 0
    for child in settings.temp_dir.iterdir():
        try:
            if child.stat().st_mtime < cutoff:
                if child.is_dir():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    child.unlink(missing_ok=True)
                removed += 1
        except Exception:
            continue
    return removed
