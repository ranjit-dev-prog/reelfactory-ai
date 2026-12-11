"""Application configuration and runtime environment detection."""

from __future__ import annotations

import os
import shutil
from functools import lru_cache
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BASE_DIR.parent

for env_candidate in (BASE_DIR / ".env", ROOT_DIR / ".env"):
    if env_candidate.exists():
        load_dotenv(env_candidate, override=False)


def _env_path(key: str, default: Path) -> Path:
    return Path(os.getenv(key, str(default))).resolve()


def _env_first(*keys: str, default: str = "") -> str:
    for key in keys:
        val = os.getenv(key)
        if val is not None and val.strip():
            return val.strip()
    return default


class Settings(BaseModel):
    """Runtime settings dynamically resolved from environment variables."""

    app_name: str = "ReelFactory AI"
    api_prefix: str = "/api"
    environment: str = Field(
        default_factory=lambda: _env_first("APP_ENV", "ENVIRONMENT", default="development").lower()
    )
    backend_host: str = Field(default_factory=lambda: _env_first("BACKEND_HOST", default="127.0.0.1"))
    backend_port: int = Field(default_factory=lambda: int(_env_first("PORT", "BACKEND_PORT", default="8000")))
    frontend_origin: str = Field(
        default_factory=lambda: _env_first("CORS_ORIGINS", "FRONTEND_ORIGIN", default="http://localhost:3000")
    )

    # Storage paths
    storage_dir: Path = Field(
        default_factory=lambda: _env_path("STORAGE_DIR", BASE_DIR / "storage")
    )
    database_path: Path = Field(
        default_factory=lambda: _env_path(
            "DATABASE_PATH", BASE_DIR / "storage" / "reelfactory.db"
        )
    )
    database_url: str = Field(
        default_factory=lambda: os.getenv("DATABASE_URL", "").strip()
    )

    # Optional Cloud Storage & Async Worker Queues (GCP Cloud Run / Cloud Tasks / GCS)
    gcs_bucket: str = Field(
        default_factory=lambda: _env_first("GCS_BUCKET_NAME", "GCS_BUCKET", default="")
    )
    queue_mode: str = Field(
        default_factory=lambda: os.getenv("QUEUE_MODE", "local").strip().lower()
    )
    gcp_project_id: str = Field(
        default_factory=lambda: _env_first("GCP_PROJECT_ID", "GCS_PROJECT_ID", default="")
    )
    gcp_region: str = Field(
        default_factory=lambda: os.getenv("GCP_REGION", "us-central1").strip()
    )
    cloud_tasks_queue: str = Field(
        default_factory=lambda: os.getenv("CLOUD_TASKS_QUEUE", "reelfactory-renders").strip()
    )
    cloud_run_service_url: str = Field(
        default_factory=lambda: os.getenv("CLOUD_RUN_SERVICE_URL", "").strip()
    )
    internal_task_secret: str = Field(
        default_factory=lambda: os.getenv("INTERNAL_TASK_SECRET", "").strip()
    )

    # Optional AI / Media APIs (all optional, never mandatory)
    gemini_api_key: str = Field(
        default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip()
    )
    gemini_model: str = Field(
        default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
    )
    ollama_base_url: str = Field(
        default_factory=lambda: os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip()
    )
    ollama_model: str = Field(
        default_factory=lambda: os.getenv("OLLAMA_MODEL", "qwen2.5:3b").strip()
    )
    hf_api_token: str = Field(
        default_factory=lambda: os.getenv("HF_API_TOKEN", "").strip()
    )
    hf_image_model: str = Field(
        default_factory=lambda: os.getenv(
            "HF_IMAGE_MODEL", "black-forest-labs/FLUX.1-schnell"
        ).strip()
    )

    # Speech, Audio & Video processing
    whisper_model: str = Field(
        default_factory=lambda: os.getenv("WHISPER_MODEL", "tiny.en").strip()
    )
    whisper_compute_type: str = Field(
        default_factory=lambda: os.getenv("WHISPER_COMPUTE_TYPE", "int8").strip()
    )
    enable_local_whisper: bool = Field(
        default_factory=lambda: os.getenv("ENABLE_LOCAL_WHISPER", "true").strip().lower() in ("1", "true", "yes")
    )
    ffmpeg_threads: int = Field(
        default_factory=lambda: int(os.getenv("FFMPEG_THREADS", "0"))
    )
    ffmpeg_timeout_seconds: int = Field(
        default_factory=lambda: int(os.getenv("FFMPEG_TIMEOUT_SECONDS", "300"))
    )
    max_upload_mb: int = Field(
        default_factory=lambda: int(os.getenv("MAX_UPLOAD_MB", "15"))
    )
    max_video_upload_mb: int = Field(
        default_factory=lambda: int(os.getenv("MAX_VIDEO_UPLOAD_MB", "100"))
    )
    temp_retention_hours: int = Field(
        default_factory=lambda: int(os.getenv("TEMP_RETENTION_HOURS", "24"))
    )
    ffmpeg_path_override: str = Field(
        default_factory=lambda: os.getenv("FFMPEG_PATH", "").strip()
    )
    ffprobe_path_override: str = Field(
        default_factory=lambda: os.getenv("FFPROBE_PATH", "").strip()
    )

    # Security, AI gateway, timeouts & rate limiting
    api_auth_token: str = Field(
        default_factory=lambda: os.getenv("API_AUTH_TOKEN", "").strip()
    )
    require_user_auth: bool = Field(
        default_factory=lambda: os.getenv("REQUIRE_USER_AUTH", "false").strip().lower() in ("1", "true", "yes")
    )
    ollama_api_key: str = Field(
        default_factory=lambda: os.getenv("OLLAMA_API_KEY", "").strip()
    )
    ollama_timeout_seconds: int = Field(
        default_factory=lambda: int(os.getenv("OLLAMA_TIMEOUT_SECONDS", "120"))
    )
    ollama_max_retries: int = Field(
        default_factory=lambda: int(os.getenv("OLLAMA_MAX_RETRIES", "2"))
    )
    ai_rate_limit_per_minute: int = Field(
        default_factory=lambda: int(os.getenv("AI_RATE_LIMIT_PER_MINUTE", "30"))
    )
    max_ai_prompt_chars: int = Field(
        default_factory=lambda: int(os.getenv("MAX_AI_PROMPT_CHARS", "8000"))
    )
    media_signing_secret: str = Field(
        default_factory=lambda: _env_first("MEDIA_SIGNING_SECRET", "SESSION_SECRET", "JWT_SECRET", default="")
    )
    admin_emails: str = Field(
        default_factory=lambda: os.getenv("ADMIN_EMAILS", "").strip()
    )
    frontend_app_url: str = Field(
        default_factory=lambda: _env_first("FRONTEND_URL", "APP_URL", default="https://reelfactory-ai.netlify.app")
    )
    smtp_host: str = Field(default_factory=lambda: os.getenv("SMTP_HOST", "").strip())
    smtp_port: int = Field(default_factory=lambda: int(os.getenv("SMTP_PORT", "587")))
    smtp_user: str = Field(default_factory=lambda: os.getenv("SMTP_USER", "").strip())
    smtp_password: str = Field(default_factory=lambda: os.getenv("SMTP_PASSWORD", "").strip())
    smtp_from: str = Field(default_factory=lambda: os.getenv("SMTP_FROM", "").strip())
    log_level: str = Field(
        default_factory=lambda: os.getenv("LOG_LEVEL", "INFO").strip().upper()
    )

    # Optional Cloud Object Storage (Cloudflare R2 / AWS S3 compatible)
    s3_endpoint_url: str = Field(
        default_factory=lambda: os.getenv("S3_ENDPOINT_URL", "").strip()
    )
    s3_bucket: str = Field(
        default_factory=lambda: os.getenv("S3_BUCKET", "").strip()
    )
    s3_access_key_id: str = Field(
        default_factory=lambda: os.getenv("S3_ACCESS_KEY_ID", "").strip()
    )
    s3_secret_access_key: str = Field(
        default_factory=lambda: os.getenv("S3_SECRET_ACCESS_KEY", "").strip()
    )
    s3_region: str = Field(
        default_factory=lambda: os.getenv("S3_REGION", "auto").strip()
    )
    s3_public_base_url: str = Field(
        default_factory=lambda: os.getenv("S3_PUBLIC_BASE_URL", "").strip()
    )

    # Optional External AI / Video Model Keys (never simulated when absent)
    openai_api_key: str = Field(
        default_factory=lambda: os.getenv("OPENAI_API_KEY", "").strip()
    )
    openai_model: str = Field(
        default_factory=lambda: os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
    )
    runway_api_key: str = Field(
        default_factory=lambda: os.getenv("RUNWAY_API_KEY", "").strip()
    )
    kling_api_key: str = Field(
        default_factory=lambda: os.getenv("KLING_API_KEY", "").strip()
    )
    luma_api_key: str = Field(
        default_factory=lambda: os.getenv("LUMA_API_KEY", "").strip()
    )
    replicate_api_token: str = Field(
        default_factory=lambda: os.getenv("REPLICATE_API_TOKEN", "").strip()
    )

    @property
    def is_production(self) -> bool:
        return self.environment in ("production", "prod", "staging")

    def validate_environment(self, strict: bool = False) -> list[str]:
        """Validate required configuration invariants; raises RuntimeError on fatal production errors."""
        warnings: list[str] = []
        fatal: list[str] = []

        if not (1 <= self.backend_port <= 65535):
            fatal.append(f"BACKEND_PORT/PORT must be 1..65535 (got {self.backend_port}).")
        if self.max_upload_mb < 1 or self.max_video_upload_mb < 1:
            fatal.append("MAX_UPLOAD_MB and MAX_VIDEO_UPLOAD_MB must be positive integers.")

        if self.queue_mode == "cloud_tasks":
            if not self.gcp_project_id:
                fatal.append("GCP_PROJECT_ID is required when QUEUE_MODE=cloud_tasks.")
            if not self.cloud_run_service_url:
                fatal.append("CLOUD_RUN_SERVICE_URL is required when QUEUE_MODE=cloud_tasks.")
            if self.is_production and not self.internal_task_secret:
                fatal.append("INTERNAL_TASK_SECRET is required in production when QUEUE_MODE=cloud_tasks.")

        if self.is_production:
            if not self.api_auth_token and not self.require_user_auth:
                fatal.append(
                    "Production startup blocked: enable REQUIRE_USER_AUTH=true or set API_AUTH_TOKEN."
                )
            if not self.database_url.startswith(("postgres://", "postgresql://")):
                warnings.append(
                    "DATABASE_URL is not set to Cloud SQL PostgreSQL; falling back to local SQLite file."
                )
            if not self.gcs_bucket and not self.s3_bucket:
                warnings.append(
                    "No remote GCS_BUCKET or S3_BUCKET configured; media files use local container disk."
                )
            if not self.media_signing_secret and not self.api_auth_token:
                warnings.append(
                    "MEDIA_SIGNING_SECRET/SESSION_SECRET unset; using ephemeral process key for media signatures."
                )

        if strict and fatal:
            raise RuntimeError("Invalid production environment configuration: " + "; ".join(fatal))
        return fatal + warnings

    @property
    def uploads_dir(self) -> Path:
        return self.storage_dir / "uploads"

    @property
    def scenes_dir(self) -> Path:
        return self.storage_dir / "scenes"

    @property
    def audio_dir(self) -> Path:
        return self.storage_dir / "audio"

    @property
    def music_dir(self) -> Path:
        return self.storage_dir / "music"

    @property
    def subtitles_dir(self) -> Path:
        return self.storage_dir / "subtitles"

    @property
    def outputs_dir(self) -> Path:
        return self.storage_dir / "outputs"

    @property
    def thumbnails_dir(self) -> Path:
        return self.storage_dir / "thumbnails"

    @property
    def temp_dir(self) -> Path:
        return self.storage_dir / "temp"

    @property
    def logs_dir(self) -> Path:
        return self.storage_dir / "logs"

    @property
    def clips_dir(self) -> Path:
        return self.storage_dir / "clips"

    @property
    def editor_dir(self) -> Path:
        return self.storage_dir / "editor"

    def ensure_directories(self) -> None:
        for directory in (
            self.storage_dir,
            self.uploads_dir,
            self.scenes_dir,
            self.audio_dir,
            self.music_dir,
            self.subtitles_dir,
            self.outputs_dir,
            self.thumbnails_dir,
            self.temp_dir,
            self.logs_dir,
            self.clips_dir,
            self.editor_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)


def resolve_ffmpeg_executable(override: str = "") -> Optional[str]:
    """Find ffmpeg from override, system PATH, or bundled imageio-ffmpeg."""
    if override and Path(override).exists():
        return str(Path(override).resolve())
    which_ffmpeg = shutil.which("ffmpeg")
    if which_ffmpeg:
        return which_ffmpeg
    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            return exe
    except Exception:
        pass
    return None


def resolve_ffprobe_executable(
    override: str = "", ffmpeg_exe: Optional[str] = None
) -> Optional[str]:
    """Find ffprobe from override, system PATH, or sibling to ffmpeg."""
    if override and Path(override).exists():
        return str(Path(override).resolve())
    which_ffprobe = shutil.which("ffprobe")
    if which_ffprobe:
        return which_ffprobe
    if ffmpeg_exe:
        sibling = Path(ffmpeg_exe).parent / ("ffprobe.exe" if os.name == "nt" else "ffprobe")
        if sibling.exists():
            return str(sibling)
    return None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_directories()
    return settings
