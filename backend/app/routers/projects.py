"""Video project lifecycle & script generation/approval endpoints."""

from __future__ import annotations

import json
import re
import shutil
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.config import get_settings
from app.database import db_session, safe_json_loads, utc_now_iso
from app.models import (
    ProjectCreateRequest,
    ProjectOut,
    ScriptGenerateRequest,
    ScriptStructure,
    ScriptUpdateRequest,
)
from app.security import (
    enforce_ai_rate_limit,
    get_request_user,
    require_resource_access,
    write_audit_log,
)
from app.services.ai_provider import AIProviderError
from app.services.project_repo import get_brand_settings, get_project_out, list_projects_out
from app.services.script_service import (
    build_hashtags,
    estimate_narration_seconds,
    generate_script,
)

router = APIRouter(prefix="/projects", tags=["projects"])


def _authorize_project(project_id: str, request: Request) -> None:
    with db_session() as conn:
        row = conn.execute("SELECT user_id FROM projects WHERE id = ?", (project_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Project not found.")
    require_resource_access(request, row["user_id"])


@router.get("", response_model=list[ProjectOut])
def get_all_projects(
    request: Request,
    status: str | None = None,
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[ProjectOut]:
    user = get_request_user(request)
    owner = user["id"] if (user and user.get("role") != "admin") else None
    return list_projects_out(status_filter=status, owner_user_id=owner, limit=limit, offset=offset)


@router.post("", response_model=ProjectOut)
def create_project(req: ProjectCreateRequest, request: Request) -> ProjectOut:
    brand = get_brand_settings()
    project_id = str(uuid.uuid4())
    now = utc_now_iso()
    user = get_request_user(request)
    uid = user["id"] if user else None
    with db_session() as conn:
        if req.topic_id:
            conn.execute(
                "UPDATE topics SET status = 'in_production' WHERE id = ?",
                (req.topic_id,),
            )
        conn.execute(
            """
            INSERT INTO projects (
                id, user_id, topic_id, title, category, target_audience, status,
                voice_name, voice_rate, music_track, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                uid,
                req.topic_id,
                req.title.strip(),
                req.category.strip(),
                req.target_audience.strip(),
                brand.default_voice,
                brand.default_voice_rate,
                brand.default_music_track,
                now,
                now,
            ),
        )
    write_audit_log("project.create", f"project:{project_id}", req.title.strip(), request=request)
    proj = get_project_out(project_id)
    assert proj is not None
    return proj


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: str, request: Request) -> ProjectOut:
    _authorize_project(project_id, request)
    proj = get_project_out(project_id)
    assert proj is not None
    return proj


@router.delete("/{project_id}")
def delete_project(project_id: str, request: Request) -> dict[str, bool]:
    settings = get_settings()
    with db_session() as conn:
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Project not found.")
        require_resource_access(request, row["user_id"])
        conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
    write_audit_log("project.delete", f"project:{project_id}", row["title"], request=request)

    # Clean associated media files
    shutil.rmtree(settings.scenes_dir / project_id, ignore_errors=True)
    for file_candidate in (
        settings.audio_dir / f"{project_id}_voiceover.mp3",
        settings.subtitles_dir / f"{project_id}.srt",
        settings.subtitles_dir / f"{project_id}.ass",
        settings.outputs_dir / f"{project_id}.mp4",
        settings.thumbnails_dir / f"{project_id}.png",
    ):
        file_candidate.unlink(missing_ok=True)
    return {"deleted": True}


@router.post("/{project_id}/script/generate", response_model=ProjectOut, dependencies=[Depends(enforce_ai_rate_limit)])
async def generate_project_script(
    project_id: str, req: ScriptGenerateRequest, request: Request
) -> ProjectOut:
    _authorize_project(project_id, request)
    proj = get_project_out(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")

    brand = get_brand_settings()
    title = (req.topic_title or proj.title).strip()
    category = (req.category or proj.category).strip()

    try:
        script_obj = await generate_script(
            topic_title=title,
            category=category,
            target_duration_sec=req.target_duration_sec,
            cta_text=brand.cta_text,
            provider=req.provider,
            tone_notes=req.tone_notes,
        )
    except AIProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    now = utc_now_iso()
    with db_session() as conn:
        conn.execute(
            """
            UPDATE projects
            SET title = ?, category = ?, script_json = ?, script_approved = 0,
                caption_text = ?, hashtags_json = ?, status = 'script_ready',
                error_message = NULL, updated_at = ?
            WHERE id = ?
            """,
            (
                title,
                category,
                script_obj.model_dump_json(),
                script_obj.caption_text,
                json.dumps(script_obj.hashtags),
                now,
                project_id,
            ),
        )
    updated = get_project_out(project_id)
    assert updated is not None
    return updated


@router.put("/{project_id}/script", response_model=ProjectOut)
def update_or_approve_script(
    project_id: str, req: ScriptUpdateRequest, request: Request
) -> ProjectOut:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Project not found.")
        require_resource_access(request, row["user_id"])
        existing_script = safe_json_loads(row["script_json"], {})
        engine_used = (
            existing_script.get("engine_used", "manual_editor")
            if isinstance(existing_script, dict)
            else "manual_editor"
        )

    parts = [req.hook_3s.strip(), req.intro_5s.strip(), req.main_body.strip(), req.ending.strip(), req.cta.strip()]
    full_narration = " ".join(p for p in parts if p)
    if len(full_narration) < 15:
        raise HTTPException(status_code=400, detail="Script narration cannot be empty.")

    hashtags = req.hashtags if req.hashtags else build_hashtags(row["category"], row["title"])
    caption_text = (req.caption_text or f"{row['title']} — explained clearly.").strip()

    script_obj = ScriptStructure(
        hook_3s=req.hook_3s.strip(),
        intro_5s=req.intro_5s.strip(),
        main_body=req.main_body.strip(),
        ending=req.ending.strip(),
        cta=req.cta.strip(),
        full_narration=full_narration,
        word_count=len(re.findall(r"\b\w+\b", full_narration)),
        estimated_duration_sec=estimate_narration_seconds(full_narration),
        factual_notes=(
            req.factual_notes
            or "Reviewed and edited manually by creator."
        ).strip(),
        engine_used=engine_used,
        caption_text=caption_text,
        hashtags=hashtags,
    )

    new_status = "script_approved" if req.approved else "script_ready"
    with db_session() as conn:
        conn.execute(
            """
            UPDATE projects
            SET script_json = ?, script_approved = ?, caption_text = ?,
                hashtags_json = ?, status = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                script_obj.model_dump_json(),
                int(req.approved),
                caption_text,
                json.dumps(hashtags),
                new_status,
                utc_now_iso(),
                project_id,
            ),
        )
    updated = get_project_out(project_id)
    assert updated is not None
    return updated
