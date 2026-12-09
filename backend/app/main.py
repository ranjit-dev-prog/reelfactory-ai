"""FastAPI entry point for ReelFactory AI."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.database import init_db
from app.routers import brand, pipeline, projects, system, topics
from app.services.project_repo import cleanup_old_temp_files


def _configure_logging() -> None:
    settings = get_settings()
    settings.ensure_directories()
    log_file = settings.logs_dir / "reelfactory.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(log_file, encoding="utf-8"),
        ],
    )


@asynccontextmanager
async def lifespan(_: FastAPI):
    _configure_logging()
    init_db()
    cleanup_old_temp_files()
    yield


settings = get_settings()
settings.ensure_directories()

app = FastAPI(
    title="ReelFactory AI API",
    description="Zero-investment automated vertical short-video production backend.",
    version="0.1.0",
    lifespan=lifespan,
)

extra_origins = [
    origin.strip().rstrip("/")
    for origin in settings.frontend_origin.split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(
        dict.fromkeys(
            [
                *extra_origins,
                "https://reelfactory-ai.netlify.app",
                "http://127.0.0.1:3000",
                "http://localhost:3000",
            ]
        )
    ),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_private_network_header(request: Request, call_next):
    response = await call_next(request)
    if request.headers.get("access-control-request-private-network") == "true":
        response.headers["Access-Control-Allow-Private-Network"] = "true"
    return response

# Mount generated assets (scenes, voiceovers, subtitles, thumbnails, rendered MP4s)
app.mount("/media", StaticFiles(directory=str(settings.storage_dir)), name="media")

app.include_router(system.router, prefix=settings.api_prefix)
app.include_router(brand.router, prefix=settings.api_prefix)
app.include_router(topics.router, prefix=settings.api_prefix)
app.include_router(projects.router, prefix=settings.api_prefix)
app.include_router(pipeline.router, prefix=settings.api_prefix)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "app": settings.app_name}
