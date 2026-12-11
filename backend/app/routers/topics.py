"""Topic discovery & manual topic management endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request

from app.database import db_session, utc_now_iso
from app.models import (
    TOPIC_CATEGORIES,
    TopicCreateRequest,
    TopicGenerateRequest,
    TopicOut,
)
from app.security import enforce_ai_rate_limit, get_request_user, require_resource_access, write_audit_log
from app.services.ai_provider import AIProviderError
from app.services.topic_service import generate_topics, normalize_title

router = APIRouter(prefix="/topics", tags=["topics"])


@router.get("/categories")
def list_categories() -> dict[str, list[str]]:
    return {"categories": TOPIC_CATEGORIES}


@router.get("", response_model=list[TopicOut])
def list_topics(request: Request, category: str | None = None) -> list[TopicOut]:
    user = get_request_user(request)
    owner = user["id"] if (user and user.get("role") != "admin") else None
    with db_session() as conn:
        clauses: list[str] = []
        params: list[object] = []
        if category:
            clauses.append("category = ?")
            params.append(category)
        if owner:
            clauses.append("user_id = ?")
            params.append(owner)
        where_sql = f"WHERE {' AND '.join(clauses)} " if clauses else ""
        rows = conn.execute(
            f"SELECT * FROM topics {where_sql}ORDER BY created_at DESC",
            tuple(params),
        ).fetchall()
        return [
            TopicOut(
                id=r["id"],
                title=r["title"],
                hook=r["hook"],
                description=r["description"],
                category=r["category"],
                suggested_duration_sec=r["suggested_duration_sec"],
                target_audience=r["target_audience"],
                source_engine=r["source_engine"],
                status=r["status"],
                created_at=r["created_at"],
            )
            for r in rows
        ]


@router.post("/generate", response_model=list[TopicOut], dependencies=[Depends(enforce_ai_rate_limit)])
async def discover_topics(req: TopicGenerateRequest, request: Request) -> list[TopicOut]:
    user = get_request_user(request)
    uid = user["id"] if user else None
    try:
        return await generate_topics(
            category=req.category,
            count=req.count,
            seed_keyword=req.seed_keyword,
            provider=req.provider,
            owner_user_id=uid,
        )
    except AIProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("", response_model=TopicOut)
def create_manual_topic(req: TopicCreateRequest, request: Request) -> TopicOut:
    norm = normalize_title(req.title)
    if not norm:
        raise HTTPException(status_code=400, detail="Topic title is invalid.")
    now = utc_now_iso()
    topic_id = str(uuid.uuid4())
    user = get_request_user(request)
    uid = user["id"] if user else None
    hook = (req.hook or f"Why {req.title.strip()} matters more than you think.").strip()
    desc = (req.description or f"A concise breakdown of {req.title.strip()}.").strip()

    with db_session() as conn:
        existing = conn.execute(
            "SELECT id FROM topics WHERE normalized_title = ?", (norm,)
        ).fetchone()
        if existing:
            raise HTTPException(
                status_code=409,
                detail="A topic with a matching title already exists in your backlog.",
            )
        conn.execute(
            """
            INSERT INTO topics (
                id, user_id, title, normalized_title, hook, description, category,
                suggested_duration_sec, target_audience, source_engine, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'manual', 'approved', ?)
            """,
            (
                topic_id,
                uid,
                req.title.strip(),
                norm,
                hook,
                desc,
                req.category,
                req.suggested_duration_sec,
                req.target_audience,
                now,
            ),
        )
    return TopicOut(
        id=topic_id,
        title=req.title.strip(),
        hook=hook,
        description=desc,
        category=req.category,
        suggested_duration_sec=req.suggested_duration_sec,
        target_audience=req.target_audience,
        source_engine="manual",
        status="approved",
        created_at=now,
    )


@router.post("/{topic_id}/approve", response_model=TopicOut)
def approve_topic(topic_id: str, request: Request) -> TopicOut:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM topics WHERE id = ?", (topic_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Topic not found.")
        require_resource_access(request, row["user_id"])
        conn.execute("UPDATE topics SET status = 'approved' WHERE id = ?", (topic_id,))
        row = conn.execute("SELECT * FROM topics WHERE id = ?", (topic_id,)).fetchone()
        return TopicOut(
            id=row["id"],
            title=row["title"],
            hook=row["hook"],
            description=row["description"],
            category=row["category"],
            suggested_duration_sec=row["suggested_duration_sec"],
            target_audience=row["target_audience"],
            source_engine=row["source_engine"],
            status=row["status"],
            created_at=row["created_at"],
        )


@router.delete("/{topic_id}")
def delete_topic(topic_id: str, request: Request) -> dict[str, bool]:
    with db_session() as conn:
        row = conn.execute("SELECT id, user_id, title FROM topics WHERE id = ?", (topic_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Topic not found.")
        require_resource_access(request, row["user_id"])
        conn.execute("DELETE FROM topics WHERE id = ?", (topic_id,))
    write_audit_log("topic.delete", f"topic:{topic_id}", row["title"], request=request)
    return {"deleted": True}
