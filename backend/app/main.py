"""FastAPI entry point for ReelFactory AI."""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from app.config import get_settings
from app.database import check_db_health, db_backend_name, init_db
from app.routers import ai, auth, brand, calendar, clips, editor, internal, pipeline, projects, system, topics
from app.security import require_api_auth
from app.services.job_manager import recover_stale_jobs
from app.services.project_repo import cleanup_old_temp_files
from app.services.storage_service import storage_manager
from app.services.task_queue import is_cloud_tasks_enabled, queue_backend_name

logger = logging.getLogger("reelfactory.api")


class _CloudJsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "severity": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def _configure_logging() -> None:
    settings = get_settings()
    settings.ensure_directories()
    level = getattr(logging, settings.log_level, logging.INFO)
    stream_handler = logging.StreamHandler()
    if settings.is_production:
        stream_handler.setFormatter(_CloudJsonFormatter())
        handlers: list[logging.Handler] = [stream_handler]
    else:
        log_file = settings.logs_dir / "reelfactory.log"
        stream_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
        handlers = [stream_handler, file_handler]
    logging.basicConfig(level=level, handlers=handlers, force=True)


@asynccontextmanager
async def lifespan(_: FastAPI):
    _configure_logging()
    s = get_settings()
    for warn in s.validate_environment(strict=s.is_production):
        logger.warning("Environment check: %s", warn)

    def _startup_sync() -> None:
        init_db()
        if not is_cloud_tasks_enabled():
            stale_count = recover_stale_jobs()
            if stale_count:
                logger.warning("Marked %d interrupted render job(s) from prior run as failed.", stale_count)
        cleanup_old_temp_files()

    try:
        await asyncio.wait_for(asyncio.to_thread(_startup_sync), timeout=20.0)
    except Exception as exc:
        # Log cleanly so port binding succeeds and /health reports degraded DB instead of blocking deploy
        logger.error("Startup DB initialization warning: %s", exc)
    yield


settings = get_settings()
settings.ensure_directories()

app = FastAPI(
    title="ReelFactory AI API",
    description="Zero-investment automated vertical short-video production backend.",
    version="0.1.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def enforce_request_size_limit(request: Request, call_next):
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit():
        size = int(content_length)
        path = request.url.path
        s = get_settings()
        is_clip_upload = "/clips/upload" in path
        is_upload = any(seg in path for seg in ("/upload", "/upload-batch", "/logo"))
        max_bytes = (
            (s.max_video_upload_mb + 4) * 1024 * 1024
            if is_clip_upload
            else (s.max_upload_mb + 2) * 1024 * 1024
            if is_upload
            else 2 * 1024 * 1024
        )
        if size > max_bytes:
            return JSONResponse(
                status_code=413,
                content={"detail": f"Request payload ({size} bytes) exceeds limit ({max_bytes} bytes)."},
            )
    return await call_next(request)


@app.middleware("http")
async def add_security_and_pna_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if request.headers.get("access-control-request-private-network") == "true":
        response.headers["Access-Control-Allow-Private-Network"] = "true"
    return response


extra_origins = [
    origin.strip().rstrip("/")
    for origin in settings.frontend_origin.split(",")
    if origin.strip()
]
dev_origins = (
    ["http://127.0.0.1:3000", "http://localhost:3000"]
    if not settings.is_production
    else []
)
cors_kwargs: dict[str, object] = {
    "allow_origins": list(
        dict.fromkeys(
            [
                *extra_origins,
                "https://reelfactory-ai.netlify.app",
                *dev_origins,
            ]
        )
    ),
    "allow_credentials": True,
    "allow_methods": ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    "allow_headers": ["Authorization", "Content-Type", "X-API-Key", "X-Internal-Task-Secret"],
    "expose_headers": ["Content-Disposition"],
}
if "allow_private_network" in inspect.signature(CORSMiddleware.__init__).parameters:
    cors_kwargs["allow_private_network"] = True

# Registered last so CORSMiddleware is outermost around size checks and error handlers
app.add_middleware(CORSMiddleware, **cors_kwargs)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error. Check backend logs for details."},
    )


auth_deps = [Depends(require_api_auth)]
app.include_router(auth.router, prefix=settings.api_prefix)
app.include_router(system.router, prefix=settings.api_prefix, dependencies=auth_deps)
app.include_router(brand.router, prefix=settings.api_prefix, dependencies=auth_deps)
app.include_router(topics.router, prefix=settings.api_prefix, dependencies=auth_deps)
app.include_router(projects.router, prefix=settings.api_prefix, dependencies=auth_deps)
app.include_router(pipeline.router, prefix=settings.api_prefix, dependencies=auth_deps)
app.include_router(ai.router, prefix=settings.api_prefix, dependencies=auth_deps)
app.include_router(clips.router, prefix=settings.api_prefix, dependencies=auth_deps)
app.include_router(editor.router, prefix=settings.api_prefix, dependencies=auth_deps)
app.include_router(calendar.router, prefix=settings.api_prefix, dependencies=auth_deps)
app.include_router(internal.router)


@app.get("/media/{file_path:path}", dependencies=auth_deps)
def serve_media(file_path: str) -> FileResponse:
    from app.services.storage_service import storage_manager

    storage_root = get_settings().storage_dir.resolve()
    candidate = storage_manager.ensure_local_file(file_path)
    if not candidate or not candidate.is_relative_to(storage_root) or not candidate.is_file():
        raise HTTPException(status_code=404, detail="Media file not found.")
    return FileResponse(path=str(candidate))


@app.get("/")
def root():
    return {"service": "ReelFactory AI API", "status": "ok", "health": "/health"}


@app.get("/healthz")
def liveness():
    return {"status": "ok"}


@app.get("/health")
def health():
    s = get_settings()
    db_ok = check_db_health()
    payload = {
        "status": "ok" if db_ok else "degraded",
        "app": s.app_name,
        "environment": s.environment,
        "database_backend": db_backend_name(),
        "database_healthy": db_ok,
        "storage_backend": storage_manager.backend_name(),
        "queue_backend": queue_backend_name(),
    }
    if not db_ok:
        return JSONResponse(status_code=503, content=payload)
    return payload
