"""Single-worker background job runner (prevents duplicate jobs and protects 8 GB RAM)."""

from __future__ import annotations

import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.database import db_session, utc_now_iso
from app.models import JobOut, RenderRequest
from app.services.project_repo import get_brand_settings
from app.services.storage_service import storage_manager
from app.services.task_queue import dispatch_internal_task, is_cloud_tasks_enabled
from app.services.video_engine import assemble_vertical_reel

logger = logging.getLogger("reelfactory.jobs")

# Max 1 concurrent FFmpeg render keeps peak memory safely within 8 GB RAM
_RENDER_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ffmpeg-worker")


def recover_stale_jobs() -> int:
    """Mark any interrupted queued/running jobs from an unexpected restart as failed."""
    now = utc_now_iso()
    msg = "Render interrupted by server restart — click Re-Assemble to retry."
    with db_session() as conn:
        cur = conn.execute(
            """
            UPDATE jobs
            SET status = 'failed', current_step = 'Interrupted', error_message = ?, completed_at = ?
            WHERE status IN ('queued', 'running')
            """,
            (msg, now),
        )
        conn.execute(
            """
            UPDATE projects
            SET status = 'failed', error_message = ?, updated_at = ?
            WHERE status = 'rendering'
            """,
            (msg, now),
        )
        conn.execute(
            """
            UPDATE editor_timelines
            SET status = 'failed', current_step = 'Interrupted', error_message = ?, updated_at = ?
            WHERE status IN ('queued', 'rendering')
            """,
            (msg, now),
        )
        return cur.rowcount or 0


def enqueue_render_job(project_id: str, req: RenderRequest) -> JobOut:
    """Queue a vertical MP4 render job while blocking duplicate active jobs for the same project."""
    now = utc_now_iso()
    with db_session() as conn:
        proj = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not proj:
            raise KeyError("Project not found.")

        active = conn.execute(
            """
            SELECT * FROM jobs
            WHERE project_id = ? AND job_type = 'render_video' AND status IN ('queued', 'running')
            ORDER BY created_at DESC LIMIT 1
            """,
            (project_id,),
        ).fetchone()
        if active:
            return JobOut(
                id=active["id"],
                project_id=active["project_id"],
                job_type=active["job_type"],
                status=active["status"],
                progress=active["progress"],
                current_step=active["current_step"],
                error_message=active["error_message"],
                started_at=active["started_at"],
                completed_at=active["completed_at"],
                created_at=active["created_at"],
            )

        scene_rows = conn.execute(
            "SELECT * FROM scenes WHERE project_id = ? ORDER BY scene_index ASC",
            (project_id,),
        ).fetchall()
        if not scene_rows:
            raise ValueError("Generate or add scenes before rendering the video.")
        missing_imgs = [
            str(s["scene_index"] + 1)
            for s in scene_rows
            if not s["image_path"] or not storage_manager.ensure_local_file(s["image_path"])
        ]
        if missing_imgs:
            raise ValueError(
                f"Scene(s) {', '.join(missing_imgs)} are missing images. Generate or import all images first."
            )
        if not proj["voiceover_path"] or not storage_manager.ensure_local_file(proj["voiceover_path"]):
            raise ValueError("Generate a voiceover before rendering the video.")

        job_id = str(uuid.uuid4())
        conn.execute(
            """
            UPDATE projects
            SET music_track = ?, music_volume = ?, sfx_enabled = ?,
                status = 'rendering', error_message = NULL, updated_at = ?
            WHERE id = ?
            """,
            (req.music_track, req.music_volume, int(req.sfx_enabled), now, project_id),
        )
        conn.execute(
            """
            INSERT INTO jobs (id, project_id, job_type, status, progress, current_step, created_at)
            VALUES (?, ?, 'render_video', 'queued', 2, 'Queued for FFmpeg assembly', ?)
            """,
            (job_id, project_id, now),
        )

    if not (
        is_cloud_tasks_enabled()
        and dispatch_internal_task(
            "/internal/tasks/render-project",
            {"job_id": job_id, "project_id": project_id, "request": req.model_dump()},
        )
    ):
        _RENDER_EXECUTOR.submit(_execute_render_job, job_id, project_id, req)
    return JobOut(
        id=job_id,
        project_id=project_id,
        job_type="render_video",
        status="queued",
        progress=2,
        current_step="Queued for FFmpeg assembly",
        created_at=now,
    )


def _update_job(job_id: str, status: str, progress: int, step: str, error: str | None = None) -> None:
    now = utc_now_iso()
    with db_session() as conn:
        if status == "running":
            conn.execute(
                """
                UPDATE jobs
                SET status = ?, progress = ?, current_step = ?, started_at = COALESCE(started_at, ?)
                WHERE id = ?
                """,
                (status, progress, step, now, job_id),
            )
        elif status in ("completed", "failed"):
            conn.execute(
                """
                UPDATE jobs
                SET status = ?, progress = ?, current_step = ?, error_message = ?, completed_at = ?
                WHERE id = ?
                """,
                (status, progress, step, error, now, job_id),
            )


def _execute_render_job(job_id: str, project_id: str, req: RenderRequest) -> None:
    try:
        _update_job(job_id, "running", 5, "Loading project assets")
        with db_session() as conn:
            proj = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            scene_rows = conn.execute(
                "SELECT * FROM scenes WHERE project_id = ? ORDER BY scene_index ASC",
                (project_id,),
            ).fetchall()

        if not proj:
            raise RuntimeError("Project disappeared before render started.")

        brand = get_brand_settings()
        scenes = [dict(s) for s in scene_rows]
        vo_path = Path(proj["voiceover_path"])
        ass_path = Path(proj["subtitle_ass_path"]) if (req.burn_subtitles and proj["subtitle_ass_path"]) else None
        logo_path = Path(brand.logo_path) if brand.logo_path else None
        on_screen_text = ""
        if proj["script_json"]:
            try:
                import json

                script_meta = json.loads(proj["script_json"])
                if isinstance(script_meta, dict):
                    on_screen_text = str(script_meta.get("on_screen_text") or "").strip()
            except Exception:
                on_screen_text = ""

        result = assemble_vertical_reel(
            project_id=project_id,
            scenes=scenes,
            voiceover_path=vo_path,
            ass_subtitle_path=ass_path,
            music_track=req.music_track,
            music_volume=req.music_volume,
            sfx_enabled=req.sfx_enabled,
            include_watermark=req.include_watermark and brand.watermark_enabled,
            watermark_text=brand.watermark_text,
            logo_path=logo_path,
            progress_cb=lambda pct, msg: _update_job(job_id, "running", pct, msg),
            aspect_ratio=req.aspect_ratio,
            color_preset=req.color_preset,
            export_preset=req.export_preset,
            on_screen_text=on_screen_text,
        )

        now = utc_now_iso()
        with db_session() as conn:
            for sc, dur in zip(scenes, result["scene_durations"]):
                conn.execute(
                    "UPDATE scenes SET duration_sec = ? WHERE id = ?",
                    (dur, sc["id"]),
                )
            conn.execute(
                """
                UPDATE projects
                SET video_path = ?, thumbnail_path = ?, video_duration_sec = ?,
                    status = 'completed', error_message = NULL, updated_at = ?
                WHERE id = ?
                """,
                (
                    str(result["video_path"]),
                    str(result["thumbnail_path"]),
                    result["duration_sec"],
                    now,
                    project_id,
                ),
            )
            if proj["topic_id"]:
                conn.execute(
                    "UPDATE topics SET status = 'completed' WHERE id = ?",
                    (proj["topic_id"],),
                )

        _update_job(job_id, "completed", 100, "Vertical MP4 ready for download")
        logger.info("Render job %s completed for project %s", job_id, project_id)
    except Exception as exc:
        logger.exception("Render job %s failed", job_id)
        err_text = str(exc)
        with db_session() as conn:
            conn.execute(
                "UPDATE projects SET status = 'failed', error_message = ?, updated_at = ? WHERE id = ?",
                (err_text, utc_now_iso(), project_id),
            )
        _update_job(job_id, "failed", 0, "Render failed", error=err_text)
