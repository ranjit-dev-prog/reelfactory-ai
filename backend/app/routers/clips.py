"""Clip library management (video & image uploads, metadata probe, AI auto-arrangement)."""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile

from app.config import get_settings
from app.database import db_session, utc_now_iso
from app.models import ClipAutoArrangeRequest, MediaClipOut
from app.security import (
    enforce_ai_rate_limit,
    get_request_user,
    require_resource_access,
    write_audit_log,
)
from app.services.ai_provider import AIProviderError
from app.services.project_repo import _storage_url
from app.services.storage_service import storage_manager
from app.services.video_editor_service import (
    auto_arrange_clips,
    extract_media_thumbnail,
    probe_media_metadata,
)

router = APIRouter(prefix="/clips", tags=["clips"])

VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def _row_to_clip(row) -> MediaClipOut:
    return MediaClipOut(
        id=row["id"],
        title=row["title"],
        filename=row["filename"],
        media_type=row["media_type"],
        media_url=_storage_url(row["file_path"]),
        thumbnail_url=_storage_url(row["thumbnail_path"]),
        storage_key=row["storage_key"],
        duration_sec=float(row["duration_sec"]),
        width=int(row["width"]),
        height=int(row["height"]),
        fps=float(row["fps"]),
        has_audio=bool(row["has_audio"]),
        tags=row["tags"] or "",
        created_at=row["created_at"],
    )


@router.get("", response_model=list[MediaClipOut])
def list_clips(request: Request) -> list[MediaClipOut]:
    user = get_request_user(request)
    with db_session() as conn:
        if user and user.get("role") != "admin":
            rows = conn.execute(
                "SELECT * FROM media_clips WHERE user_id = ? ORDER BY created_at DESC",
                (user["id"],),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM media_clips ORDER BY created_at DESC").fetchall()
    return [_row_to_clip(r) for r in rows]


@router.post("/upload", response_model=MediaClipOut)
async def upload_media_clip(
    request: Request,
    file: UploadFile = File(...),
    title: str = Form(default=""),
    tags: str = Form(default=""),
) -> MediaClipOut:
    settings = get_settings()
    ext = Path(file.filename or "").suffix.lower()
    if ext not in VIDEO_EXTS and ext not in IMAGE_EXTS:
        raise HTTPException(
            status_code=400,
            detail="Unsupported media format. Upload MP4, MOV, WebM, MKV, PNG, JPG, or WebP.",
        )

    media_type = "video" if ext in VIDEO_EXTS else "image"
    max_mb = settings.max_video_upload_mb if media_type == "video" else settings.max_upload_mb
    raw = await file.read()
    if not raw or len(raw) > max_mb * 1024 * 1024:
        raise HTTPException(
            status_code=400,
            detail=f"File must be non-empty and under {max_mb} MB.",
        )

    clip_id = str(uuid.uuid4())
    dest_file = settings.clips_dir / f"{clip_id}{ext}"
    dest_file.write_bytes(raw)
    thumb_png = settings.thumbnails_dir / f"clip_{clip_id}.png"

    try:
        meta = probe_media_metadata(dest_file, media_type)
        extract_media_thumbnail(dest_file, media_type, thumb_png, meta["duration_sec"])
    except Exception as exc:
        dest_file.unlink(missing_ok=True)
        thumb_png.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Invalid or corrupt media clip: {exc}") from exc

    clip_title = (title or Path(file.filename or "Untitled Clip").stem).strip()[:120]
    storage_key = f"clips/{clip_id}{ext}"
    storage_manager.upload_file(
        dest_file,
        storage_key,
        content_type="video/mp4" if media_type == "video" else "image/png",
    )
    storage_manager.upload_local_path(thumb_png, "image/png")

    user = get_request_user(request)
    uid = user["id"] if user else None
    now = utc_now_iso()
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO media_clips (
                id, user_id, title, filename, media_type, file_path, thumbnail_path, storage_key,
                duration_sec, width, height, fps, has_audio, tags, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                clip_id,
                uid,
                clip_title,
                file.filename or dest_file.name,
                media_type,
                str(dest_file),
                str(thumb_png),
                storage_key,
                meta["duration_sec"],
                meta["width"],
                meta["height"],
                meta["fps"],
                int(meta["has_audio"]),
                tags.strip()[:120],
                now,
            ),
        )
        row = conn.execute("SELECT * FROM media_clips WHERE id = ?", (clip_id,)).fetchone()
    write_audit_log("clip.upload", f"clip:{clip_id}", clip_title, request=request)
    return _row_to_clip(row)


@router.post("/auto-arrange", dependencies=[Depends(enforce_ai_rate_limit)])
async def auto_arrange_selected_clips(req: ClipAutoArrangeRequest, request: Request) -> dict[str, object]:
    ordered_ids = [cid for cid in req.clip_ids if cid]
    rows: list[dict[str, object]] = []
    if ordered_ids:
        placeholders = ", ".join("?" for _ in ordered_ids)
        with db_session() as conn:
            fetched = conn.execute(
                f"SELECT * FROM media_clips WHERE id IN ({placeholders})",
                tuple(ordered_ids),
            ).fetchall()
        by_id = {str(r["id"]): dict(r) for r in fetched}
        rows = [by_id[cid] for cid in ordered_ids if cid in by_id]
    for r in rows:
        require_resource_access(request, r.get("user_id"))
    if not rows:
        raise HTTPException(status_code=404, detail="No valid clips found for the requested IDs.")

    try:
        segments, engine = await auto_arrange_clips(
            topic_title=req.topic_title,
            script_text=req.script_text or req.topic_title,
            clips=rows,
            target_duration_sec=req.target_duration_sec,
            provider=req.provider,
        )
    except AIProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return {
        "engine_used": engine,
        "segments": [s.model_dump() for s in segments],
    }


@router.delete("/{clip_id}")
def delete_media_clip(clip_id: str, request: Request) -> dict[str, bool]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM media_clips WHERE id = ?", (clip_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Clip not found.")
        require_resource_access(request, row["user_id"])
        file_path = row["file_path"]
        thumb_path = row["thumbnail_path"]
        conn.execute("DELETE FROM media_clips WHERE id = ?", (clip_id,))
    write_audit_log("clip.delete", f"clip:{clip_id}", row["title"], request=request)
    if file_path:
        Path(file_path).unlink(missing_ok=True)
    if thumb_path:
        Path(thumb_path).unlink(missing_ok=True)
    return {"deleted": True}
