"""Video Editor timelines CRUD, FFmpeg rendering, and downloadable exports."""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse

from app.database import db_session, utc_now_iso
from app.models import (
    EditorTimelineCreateRequest,
    EditorTimelineOut,
    EditorTimelineUpdateRequest,
)
from app.security import (
    enforce_ai_rate_limit,
    get_request_user,
    require_resource_access,
    write_audit_log,
)
from app.services.storage_service import storage_manager
from app.services.video_editor_service import enqueue_timeline_render, row_to_timeline_out

router = APIRouter(prefix="/editor/timelines", tags=["editor"])


@router.get("", response_model=list[EditorTimelineOut])
def list_timelines(request: Request) -> list[EditorTimelineOut]:
    user = get_request_user(request)
    with db_session() as conn:
        if user and user.get("role") != "admin":
            rows = conn.execute(
                "SELECT * FROM editor_timelines WHERE user_id = ? OR user_id IS NULL ORDER BY updated_at DESC",
                (user["id"],),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM editor_timelines ORDER BY updated_at DESC").fetchall()
    return [row_to_timeline_out(r) for r in rows]


@router.post("", response_model=EditorTimelineOut)
def create_timeline(req: EditorTimelineCreateRequest, request: Request) -> EditorTimelineOut:
    tid = str(uuid.uuid4())
    now = utc_now_iso()
    user = get_request_user(request)
    uid = user["id"] if user else None
    clips_json = json.dumps([c.model_dump() for c in req.clips])
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO editor_timelines (
                id, user_id, title, aspect_ratio, export_preset, color_preset,
                text_overlay_text, text_overlay_position, watermark_enabled, watermark_text,
                music_track, music_volume, clips_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tid,
                uid,
                req.title.strip(),
                req.aspect_ratio,
                req.export_preset,
                req.color_preset,
                req.text_overlay_text.strip(),
                req.text_overlay_position,
                int(req.watermark_enabled),
                req.watermark_text.strip(),
                req.music_track,
                req.music_volume,
                clips_json,
                now,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM editor_timelines WHERE id = ?", (tid,)).fetchone()
    write_audit_log("editor.create", f"timeline:{tid}", req.title.strip(), request=request)
    return row_to_timeline_out(row)


@router.get("/{timeline_id}", response_model=EditorTimelineOut)
def get_timeline(timeline_id: str, request: Request) -> EditorTimelineOut:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM editor_timelines WHERE id = ?", (timeline_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Editor timeline not found.")
    require_resource_access(request, row["user_id"])
    return row_to_timeline_out(row)


@router.put("/{timeline_id}", response_model=EditorTimelineOut)
def update_timeline(timeline_id: str, req: EditorTimelineUpdateRequest, request: Request) -> EditorTimelineOut:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM editor_timelines WHERE id = ?", (timeline_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Editor timeline not found.")
        require_resource_access(request, row["user_id"])

        clips_json = (
            json.dumps([c.model_dump() for c in req.clips])
            if req.clips is not None
            else row["clips_json"]
        )
        conn.execute(
            """
            UPDATE editor_timelines
            SET title = ?, aspect_ratio = ?, export_preset = ?, color_preset = ?,
                text_overlay_text = ?, text_overlay_position = ?,
                watermark_enabled = ?, watermark_text = ?,
                music_track = ?, music_volume = ?, clips_json = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                (req.title if req.title is not None else row["title"]).strip(),
                req.aspect_ratio if req.aspect_ratio is not None else row["aspect_ratio"],
                req.export_preset if req.export_preset is not None else row["export_preset"],
                req.color_preset if req.color_preset is not None else row["color_preset"],
                (req.text_overlay_text if req.text_overlay_text is not None else row["text_overlay_text"]).strip(),
                req.text_overlay_position if req.text_overlay_position is not None else row["text_overlay_position"],
                int(req.watermark_enabled) if req.watermark_enabled is not None else row["watermark_enabled"],
                (req.watermark_text if req.watermark_text is not None else row["watermark_text"]).strip(),
                req.music_track if req.music_track is not None else row["music_track"],
                req.music_volume if req.music_volume is not None else row["music_volume"],
                clips_json,
                utc_now_iso(),
                timeline_id,
            ),
        )
        updated = conn.execute("SELECT * FROM editor_timelines WHERE id = ?", (timeline_id,)).fetchone()
    return row_to_timeline_out(updated)


@router.delete("/{timeline_id}")
def delete_timeline(timeline_id: str, request: Request) -> dict[str, bool]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM editor_timelines WHERE id = ?", (timeline_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Editor timeline not found.")
        require_resource_access(request, row["user_id"])
        out_path = row["output_path"]
        thumb_path = row["thumbnail_path"]
        conn.execute("DELETE FROM editor_timelines WHERE id = ?", (timeline_id,))
    write_audit_log("editor.delete", f"timeline:{timeline_id}", row["title"], request=request)
    if out_path:
        Path(out_path).unlink(missing_ok=True)
    if thumb_path:
        Path(thumb_path).unlink(missing_ok=True)
    return {"deleted": True}


@router.post("/{timeline_id}/render", response_model=EditorTimelineOut, dependencies=[Depends(enforce_ai_rate_limit)])
def render_timeline(timeline_id: str, request: Request) -> EditorTimelineOut:
    with db_session() as conn:
        row = conn.execute("SELECT user_id FROM editor_timelines WHERE id = ?", (timeline_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Editor timeline not found.")
    require_resource_access(request, row["user_id"])
    try:
        out = enqueue_timeline_render(timeline_id)
        write_audit_log("editor.render", f"timeline:{timeline_id}", "Render started", request=request)
        return out
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{timeline_id}/download")
def download_timeline_export(timeline_id: str, request: Request) -> FileResponse:
    with db_session() as conn:
        row = conn.execute(
            "SELECT user_id, title, aspect_ratio, output_path FROM editor_timelines WHERE id = ?",
            (timeline_id,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Editor timeline not found.")
    require_resource_access(request, row["user_id"])
    out_path = storage_manager.ensure_local_file(row["output_path"])
    if not out_path or not out_path.exists():
        raise HTTPException(status_code=404, detail="Edited video has not been rendered yet.")
    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", row["title"]).strip("_") or "edited_video"
    ratio = str(row["aspect_ratio"]).replace(":", "x")
    return FileResponse(path=str(out_path), media_type="video/mp4", filename=f"{safe_name}_{ratio}.mp4")
