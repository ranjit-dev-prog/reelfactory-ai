"""Distributed background task dispatcher supporting Google Cloud Tasks or local ThreadPool."""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from app.config import get_settings

logger = logging.getLogger("reelfactory.queue")


def is_cloud_tasks_enabled() -> bool:
    s = get_settings()
    return (
        s.queue_mode.strip().lower() == "cloud_tasks"
        and bool(s.gcp_project_id.strip())
        and bool(s.cloud_run_service_url.strip())
    )


def queue_backend_name() -> str:
    return "cloud_tasks" if is_cloud_tasks_enabled() else "local_threadpool"


def dispatch_internal_task(endpoint_path: str, payload: dict[str, Any]) -> bool:
    """Enqueue an HTTP POST task to Google Cloud Tasks targeting Cloud Run /internal/tasks/*."""
    if not is_cloud_tasks_enabled():
        return False

    s = get_settings()
    try:
        from google.cloud import tasks_v2  # type: ignore
        from google.protobuf import duration_pb2  # type: ignore

        client = tasks_v2.CloudTasksClient()
        parent = client.queue_path(
            s.gcp_project_id.strip(),
            s.gcp_region.strip() or "us-central1",
            s.cloud_tasks_queue.strip() or "reelfactory-renders",
        )
        url = f"{s.cloud_run_service_url.rstrip('/')}{endpoint_path}"
        headers = {"Content-Type": "application/json"}
        if s.internal_task_secret:
            headers["X-Internal-Task-Secret"] = s.internal_task_secret

        http_request: dict[str, Any] = {
            "http_method": tasks_v2.HttpMethod.POST,
            "url": url,
            "headers": headers,
            "body": json.dumps(payload).encode("utf-8"),
        }
        sa_email = os.getenv("SERVICE_ACCOUNT_EMAIL", "").strip()
        if sa_email:
            http_request["oidc_token"] = {
                "service_account_email": sa_email,
                "audience": s.cloud_run_service_url.rstrip("/"),
            }

        task: dict[str, Any] = {
            "http_request": http_request,
            "dispatch_deadline": duration_pb2.Duration(seconds=900),
        }
        created = client.create_task(request={"parent": parent, "task": task})
        logger.info("Dispatched Cloud Task %s -> %s", getattr(created, "name", endpoint_path), url)
        return True
    except Exception as exc:
        logger.warning("Cloud Tasks dispatch failed for %s: %s", endpoint_path, exc)
        return False
