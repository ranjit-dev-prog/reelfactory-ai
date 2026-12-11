"""FastAPI entry point for ReelFactory AI."""

from __future__ import annotations

import hmac
import inspect
import logging
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.database import check_db_health, db_backend_name, init_db
from app.routers import (
    ai,
    auth,
    brand,
    calendar,
    clips,
    editor,
    internal,
    pipeline,
    projects,
    system,
    topics,
)
from app.security import extract_auth_token, require_api_auth, resolve_session_user
from app.services.job_manager import recover_stale_jobs
from app.services.project_repo import cleanup_old_temp_files
from app.services.storage_service import storage_manager
from app.services.task_queue import queue_backend_name


_SECRET_PATTERNS = (
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]{8,}", re.IGNORECASE), r"\1***"),
    (re.compile(r"(postgres(?:ql)?://[^:\s/]+:)[^@\s]+(@)", re.IGNORECASE), r"\1***\2"),
    (re.compile(r"\bAIza[0-9A-Za-z_\-]{16,}\b"), "AIza***"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}\b"), "sk-***"),
)


class _LogHygieneFilter(logging.Filter):
    """Redact credentials in logs and suppress noisy Windows Proactor reset traces."""

    def filter(self, record: logging.LogRecord) -> bool:
        if (
            os.name == "nt"
            and record.name == "asyncio"
            and "_ProactorBasePipeTransport._call_connection_lost" in record.getMessage()
        ):
            return False
        msg = record.getMessage()
        scrubbed = msg
        for pattern, replacement in _SECRET_PATTERNS:
            scrubbed = pattern.sub(replacement, scrubbed)
        if scrubbed != msg:
            record.msg = scrubbed
            record.args = ()
        return True


def _configure_logging() -> None:
    settings = get_settings()
    settings.ensure_directories()
    level = getattr(logging, settings.log_level, logging.INFO)
    hygiene_filter = _LogHygieneFilter()
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if not settings.is_production:
        log_file = settings.logs_dir / "reelfactory.log"
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
    for h in handlers:
        h.addFilter(hygiene_filter)
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("watchfiles").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(_: FastAPI):
    _configure_logging()
    s = get_settings()
    s.ensure_directories()
    if s.is_production:
        s.validate_environment(strict=True)
    init_db()
    recovered = recover_stale_jobs()
    if recovered:
        logging.getLogger("reelfactory.startup").warning("Marked %s interrupted job(s) failed after restart.", recovered)
    cleanup_old_temp_files()
    yield


settings = get_settings()
settings.ensure_directories()

app = FastAPI(
    title="ReelFactory AI API",
    description="Zero-investment automated vertical short-video production backend.",
    version="0.2.0",
    lifespan=lifespan,
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None if settings.is_production else "/redoc",
    openapi_url=None if settings.is_production else "/openapi.json",
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("X-XSS-Protection", "1; mode=block")
    response.headers.setdefault(
        "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
    )
    return response


@app.middleware("http")
async def protect_static_when_auth_enabled(request: Request, call_next):
    path = request.url.path
    if path.startswith("/outputs/") or path.startswith("/storage/"):
        s = get_settings()
        if s.require_user_auth or s.api_auth_token:
            from app.security import verify_signed_media_token

            token = extract_auth_token(request)
            sig = request.query_params.get("sig", "")
            key = f"outputs/{path[len('/outputs/'):]}" if path.startswith("/outputs/") else path[len("/storage/"):]
            has_key = bool(s.api_auth_token and token and hmac.compare_digest(token, s.api_auth_token))
            has_session = bool(s.require_user_auth and token and resolve_session_user(token) is not None)
            if not (has_key or has_session or (sig and verify_signed_media_token(key, sig))):
                return JSONResponse(status_code=401, content={"detail": "Authentication required for media access."})
    return await call_next(request)


raw_cors = [
    origin.strip().rstrip("/")
    for origin in settings.frontend_origin.split(",")
    if origin.strip()
]
env_allow_all = os.getenv("ALLOW_ALL_CORS")
default_allow_all = "false" if settings.is_production else "true"
allow_wildcard_cors = "*" in raw_cors or (env_allow_all if env_allow_all is not None else default_allow_all).lower() in {"1", "true", "yes"}

if allow_wildcard_cors:
    cors_kwargs: dict[str, object] = {
        "allow_origins": ["*"],
        "allow_credentials": False,
        "allow_methods": ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        "allow_headers": ["Authorization", "Content-Type", "X-API-Key", "X-Internal-Task-Secret"],
        "expose_headers": ["Content-Disposition"],
    }
else:
    allowed_origins = list(
        dict.fromkeys(
            [
                *raw_cors,
                "https://reelfactory-ai.netlify.app",
                "http://localhost:3000",
                "http://127.0.0.1:3000",
            ]
        )
    )
    cors_kwargs = {
        "allow_origins": allowed_origins,
        "allow_origin_regex": r"^https://(?:[a-zA-Z0-9-]+\.)+(trycloudflare\.com|vercel\.app|netlify\.app|run\.app)$",
        "allow_credentials": True,
        "allow_methods": ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        "allow_headers": ["Authorization", "Content-Type", "X-API-Key", "X-Internal-Task-Secret"],
        "expose_headers": ["Content-Disposition"],
    }
if "allow_private_network" in inspect.signature(CORSMiddleware.__init__).parameters:
    cors_kwargs["allow_private_network"] = True

app.add_middleware(CORSMiddleware, **cors_kwargs)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logging.getLogger("reelfactory.api").exception(
        "Unhandled server exception on %s %s", request.method, request.url.path, exc_info=exc
    )
    return JSONResponse(status_code=500, content={"detail": "Internal server error."})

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


class _DynamicStaticFiles(StaticFiles):
    """StaticFiles wrapper resolving dynamic STORAGE_DIR and hydrating missing files from GCS/S3."""

    def __init__(self, dir_getter, storage_prefix: str = ""):
        self._dir_getter = dir_getter
        self._storage_prefix = storage_prefix.strip("/")
        super().__init__(directory=str(dir_getter()), check_dir=False)

    def lookup_path(self, path: str) -> tuple[str, os.stat_result | None]:
        target_dir = Path(self._dir_getter()).resolve()
        target_dir.mkdir(parents=True, exist_ok=True)
        self.directory = str(target_dir)
        self.all_directories = [self.directory]
        clean = path.lstrip("/")
        if clean:
            key = f"{self._storage_prefix}/{clean}" if self._storage_prefix else clean
            storage_manager.ensure_local_file(key)
        return super().lookup_path(path)


app.mount(
    "/outputs",
    _DynamicStaticFiles(lambda: get_settings().outputs_dir, storage_prefix="outputs"),
    name="outputs",
)
app.mount(
    "/storage",
    _DynamicStaticFiles(lambda: get_settings().storage_dir, storage_prefix=""),
    name="storage",
)


@app.get("/media/{file_path:path}", dependencies=auth_deps)
def serve_media(file_path: str) -> FileResponse:
    storage_root = get_settings().storage_dir.resolve()
    clean = file_path.lstrip("/")
    local = storage_manager.ensure_local_file(clean)
    if local and local.is_relative_to(storage_root) and local.is_file():
        return FileResponse(path=str(local))
    candidate = (storage_root / Path(clean)).resolve()
    if not candidate.is_relative_to(storage_root) or not candidate.is_file():
        raise HTTPException(status_code=404, detail="Media file not found.")
    return FileResponse(path=str(candidate))


def _health_payload() -> dict[str, object]:
    s = get_settings()
    return {
        "status": "ok",
        "app": s.app_name,
        "environment": s.environment,
        "database_backend": db_backend_name(),
        "database_healthy": check_db_health(),
        "queue_backend": queue_backend_name(),
        "storage_backend": storage_manager.backend_name(),
    }


@app.get("/health")
def health() -> dict[str, object]:
    return _health_payload()


@app.get("/healthz")
def healthz() -> dict[str, object]:
    return _health_payload()
