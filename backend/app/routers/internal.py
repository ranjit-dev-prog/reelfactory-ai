"""Internal asynchronous worker endpoints invoked by Google Cloud Tasks."""

from __future__ import annotations

import hmac
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

from app.config import get_settings
from app.models import RenderRequest
from app.services.job_manager import _execute_render_job
from app.services.video_editor_service import _execute_timeline_render


def require_internal_task_secret(
    x_internal_task_secret: Optional[str] = Header(default=None, alias="X-Internal-Task-Secret"),
) -> None:
    settings = get_settings()
    expected = settings.internal_task_secret.strip()
    if not expected:
        if settings.is_production or settings.queue_mode.strip().lower() == "cloud_tasks":
            raise HTTPException(
                status_code=401,
                detail="INTERNAL_TASK_SECRET must be configured for worker dispatch.",
            )
        return
    if not x_internal_task_secret or not hmac.compare_digest(x_internal_task_secret, expected):
        raise HTTPException(status_code=401, detail="Invalid internal task secret.")


router = APIRouter(
    prefix="/internal/tasks",
    tags=["internal-tasks"],
    dependencies=[Depends(require_internal_task_secret)],
)


class ProjectRenderTaskPayload(BaseModel):
    job_id: str
    project_id: str
    request: RenderRequest


class TimelineRenderTaskPayload(BaseModel):
    timeline_id: str


@router.post("/render-project")
def execute_project_render_task(payload: ProjectRenderTaskPayload) -> dict[str, str]:
    _execute_render_job(payload.job_id, payload.project_id, payload.request)
    return {"status": "processed", "job_id": payload.job_id}


@router.post("/render-timeline")
def execute_timeline_render_task(payload: TimelineRenderTaskPayload) -> dict[str, str]:
    _execute_timeline_render(payload.timeline_id)
    return {"status": "processed", "timeline_id": payload.timeline_id}
