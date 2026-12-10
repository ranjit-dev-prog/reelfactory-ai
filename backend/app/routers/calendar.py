"""Editorial calendar & scheduled publishing slots backed by PostgreSQL/SQLite."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Request

from app.database import db_session, utc_now_iso
from app.models import ScheduledPostCreateRequest, ScheduledPostOut
from app.security import get_request_user, require_resource_access, write_audit_log

router = APIRouter(prefix="/calendar", tags=["calendar"])


def _row_to_schedule(row) -> ScheduledPostOut:
    return ScheduledPostOut(
        id=row["id"],
        user_id=row["user_id"],
        project_id=row["project_id"],
        title=row["title"],
        scheduled_date=row["scheduled_date"],
        slot_label=row["slot_label"],
        platform=row["platform"],
        status=row["status"],
        notes=row["notes"] or "",
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


@router.get("", response_model=list[ScheduledPostOut])
def list_scheduled_posts(request: Request) -> list[ScheduledPostOut]:
    user = get_request_user(request)
    with db_session() as conn:
        if user and user.get("role") != "admin":
            rows = conn.execute(
                "SELECT * FROM scheduled_posts WHERE user_id = ? OR user_id IS NULL ORDER BY scheduled_date ASC, created_at DESC",
                (user["id"],),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM scheduled_posts ORDER BY scheduled_date ASC, created_at DESC"
            ).fetchall()
    return [_row_to_schedule(r) for r in rows]


@router.post("", response_model=ScheduledPostOut)
def create_scheduled_post(req: ScheduledPostCreateRequest, request: Request) -> ScheduledPostOut:
    user = get_request_user(request)
    uid = user["id"] if user else None
    post_id = str(uuid.uuid4())
    now = utc_now_iso()

    with db_session() as conn:
        if req.project_id:
            proj = conn.execute("SELECT id, user_id FROM projects WHERE id = ?", (req.project_id,)).fetchone()
            if not proj:
                raise HTTPException(status_code=404, detail="Referenced project not found.")
            require_resource_access(request, proj["user_id"])

        conn.execute(
            """
            INSERT INTO scheduled_posts (
                id, user_id, project_id, title, scheduled_date, slot_label,
                platform, status, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'scheduled', ?, ?, ?)
            """,
            (
                post_id,
                uid,
                req.project_id,
                req.title.strip(),
                req.scheduled_date.strip(),
                req.slot_label.strip() or "10:00 AM",
                req.platform.strip() or "Instagram Reels",
                req.notes.strip(),
                now,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM scheduled_posts WHERE id = ?", (post_id,)).fetchone()

    write_audit_log("calendar.create", f"schedule:{post_id}", req.scheduled_date, request=request)
    return _row_to_schedule(row)


@router.delete("/{schedule_id}")
def delete_scheduled_post(schedule_id: str, request: Request) -> dict[str, bool]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM scheduled_posts WHERE id = ?", (schedule_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Scheduled entry not found.")
        require_resource_access(request, row["user_id"])
        conn.execute("DELETE FROM scheduled_posts WHERE id = ?", (schedule_id,))
    write_audit_log("calendar.delete", f"schedule:{schedule_id}", "", request=request)
    return {"deleted": True}
