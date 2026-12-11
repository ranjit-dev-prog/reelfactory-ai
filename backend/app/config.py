"""Application configuration, cloud environment settings, and runtime detection."""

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


def _env_bool(key: str, default: bool = False) -> bool:
    raw = os.getenv(key)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(key: str, default: int) -> int:
    raw = os.getenv(key)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


class Settings(BaseModel):
    """Runtime settings dynamically resolved from environment variables."""

    app_name: str = "ReelFactory AI"
    api_prefix: str = "/api"
    environment: str = Field(
        default_factory=lambda: (
            os.getenv("ENVIRONMENT") or os.getenv("APP_ENV") or "development"
        )
        .strip()
        .lower()
    )
    backend_host: str = Field(default_factory=lambda: os.getenv("BACKEND_HOST", "127.0.0.1"))
    backend_port: int = Field(
        default_factory=lambda: _env_int("PORT", _env_int("BACKEND_PORT", 8000))
    )
    frontend_origin: str = Field(
        default_factory=lambda: (
            os.getenv("CORS_ORIGINS")
            or os.getenv("FRONTEND_ORIGIN")
            or "http://localhost:3000,https://reelfactory-ai.netlify.app"
        ).strip()
    )
    frontend_app_url: str = Field(
        default_factory=lambda: (
            os.getenv("FRONTEND_URL")
            or os.getenv("FRONTEND_APP_URL")
            or "http://localhost:3000"
        ).strip()
    )
    log_level: str = Field(
        default_factory=lambda: os.getenv("LOG_LEVEL", "INFO").strip().upper()
    )

    # Storage & Database paths
    storage_dir: Path = Field(
        default_factory=lambda: _env_path("STORAGE_DIR", BASE_DIR / "storage")
    )
    database_path: Path = Field(
        default_factory=lambda: _env_path(
            "DATABASE_PATH",
            _env_path("STORAGE_DIR", BASE_DIR / "storage") / "reelfactory.db",
        )
    )
    database_url: str = Field(
        default_factory=lambda: os.getenv("DATABASE_URL", "").strip()
    )

    # Optional AI / Media APIs
    gemini_api_key: str = Field(
        default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip()
    )
    gemini_model: str = Field(
        default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
    )
    ollama_base_url: str = Field(
        default_factory=lambda: os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").strip()
    )
    ollama_model: str = Field(
        default_factory=lambda: os.getenv("OLLAMA_MODEL", "qwen2.5:3b").strip()
    )
    ollama_api_key: str = Field(
        default_factory=lambda: os.getenv("OLLAMA_API_KEY", "").strip()
    )
    ollama_timeout_seconds: int = Field(
        default_factory=lambda: _env_int("OLLAMA_TIMEOUT_SECONDS", 120)
    )
    ollama_max_retries: int = Field(
        default_factory=lambda: _env_int("OLLAMA_MAX_RETRIES", 2)
    )
    hf_api_token: str = Field(
        default_factory=lambda: os.getenv("HF_API_TOKEN", "").strip()
    )
    hf_image_model: str = Field(
        default_factory=lambda: os.getenv(
            "HF_IMAGE_MODEL", "black-forest-labs/FLUX.1-schnell"
        ).strip()
    )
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
    pexels_api_key: str = Field(
        default_factory=lambda: os.getenv("PEXELS_API_KEY", "").strip()
    )

    # Cloud Object Storage (GCS & S3/R2)
    gcs_bucket: str = Field(
        default_factory=lambda: (
            os.getenv("GCS_BUCKET_NAME") or os.getenv("GCS_BUCKET") or ""
        ).strip()
    )
    gcs_public_urls: bool = Field(
        default_factory=lambda: _env_bool("GCS_PUBLIC_URLS", False)
    )
    s3_endpoint_url: str = Field(
        default_factory=lambda: os.getenv("S3_ENDPOINT_URL", "").strip()
    )
    s3_bucket: str = Field(default_factory=lambda: os.getenv("S3_BUCKET", "").strip())
    s3_access_key_id: str = Field(
        default_factory=lambda: os.getenv("S3_ACCESS_KEY_ID", "").strip()
    )
    s3_secret_access_key: str = Field(
        default_factory=lambda: os.getenv("S3_SECRET_ACCESS_KEY", "").strip()
    )
    s3_region: str = Field(
        default_factory=lambda: os.getenv("S3_REGION", "auto").strip() or "auto"
    )
    s3_public_base_url: str = Field(
        default_factory=lambda: os.getenv("S3_PUBLIC_BASE_URL", "").strip()
    )

    # Distributed Queue & GCP Cloud Tasks
    queue_mode: str = Field(
        default_factory=lambda: os.getenv("QUEUE_MODE", "local").strip().lower()
    )
    gcp_project_id: str = Field(
        default_factory=lambda: os.getenv("GCP_PROJECT_ID", "").strip()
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

    # Auth, Security, Rate Limiting & SMTP
    api_auth_token: str = Field(
        default_factory=lambda: os.getenv("API_AUTH_TOKEN", "").strip()
    )
    require_user_auth: bool = Field(
        default_factory=lambda: _env_bool("REQUIRE_USER_AUTH", False)
    )
    media_signing_secret: str = Field(
        default_factory=lambda: (
            os.getenv("MEDIA_SIGNING_SECRET")
            or os.getenv("SESSION_SECRET")
            or os.getenv("JWT_SECRET")
            or os.getenv("JWT_SECRET_KEY")
            or ""
        ).strip()
    )
    admin_emails: str = Field(
        default_factory=lambda: os.getenv("ADMIN_EMAILS", "").strip()
    )
    ai_rate_limit_per_minute: int = Field(
        default_factory=lambda: _env_int("AI_RATE_LIMIT_PER_MINUTE", 30)
    )
    max_ai_prompt_chars: int = Field(
        default_factory=lambda: _env_int("MAX_AI_PROMPT_CHARS", 8000)
    )
    smtp_host: str = Field(default_factory=lambda: os.getenv("SMTP_HOST", "").strip())
    smtp_port: int = Field(default_factory=lambda: _env_int("SMTP_PORT", 587))
    smtp_user: str = Field(default_factory=lambda: os.getenv("SMTP_USER", "").strip())
    smtp_password: str = Field(
        default_factory=lambda: os.getenv("SMTP_PASSWORD", "").strip()
    )
    smtp_from: str = Field(default_factory=lambda: os.getenv("SMTP_FROM", "").strip())

    # Speech, Audio & Video processing
    tts_provider: str = Field(
        default_factory=lambda: os.getenv("TTS_PROVIDER", "auto").strip().lower()
    )
    tts_voice: str = Field(
        default_factory=lambda: os.getenv("TTS_VOICE", "en-US-AndrewNeural").strip()
    )
    tts_rate: str = Field(
        default_factory=lambda: os.getenv("TTS_RATE", "+0%").strip()
    )
    visual_provider: str = Field(
        default_factory=lambda: os.getenv("VISUAL_PROVIDER", "auto_free").strip().lower()
    )
    enable_local_whisper: bool = Field(
        default_factory=lambda: _env_bool("ENABLE_LOCAL_WHISPER", True)
    )
    whisper_model: str = Field(
        default_factory=lambda: os.getenv("WHISPER_MODEL", "tiny.en").strip()
    )
    whisper_compute_type: str = Field(
        default_factory=lambda: os.getenv("WHISPER_COMPUTE_TYPE", "int8").strip()
    )
    ffmpeg_timeout_seconds: int = Field(
        default_factory=lambda: _env_int("FFMPEG_TIMEOUT_SECONDS", 300)
    )
    ffmpeg_threads: int = Field(default_factory=lambda: _env_int("FFMPEG_THREADS", 0))
    max_upload_mb: int = Field(default_factory=lambda: _env_int("MAX_UPLOAD_MB", 15))
    max_video_upload_mb: int = Field(
        default_factory=lambda: _env_int("MAX_VIDEO_UPLOAD_MB", 100)
    )
    temp_retention_hours: int = Field(
        default_factory=lambda: _env_int("TEMP_RETENTION_HOURS", 24)
    )
    ffmpeg_path_override: str = Field(
        default_factory=lambda: os.getenv("FFMPEG_PATH", "").strip()
    )
    ffprobe_path_override: str = Field(
        default_factory=lambda: os.getenv("FFPROBE_PATH", "").strip()
    )

    @property
    def is_production(self) -> bool:
        return self.environment in {"production", "prod"}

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

    @property
    def backups_dir(self) -> Path:
        return self.storage_dir / "backups"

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
            self.backups_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

    def validate_environment(self, strict: bool = False) -> list[str]:
        """Validate required production security settings and return advisory warnings."""
        errors: list[str] = []
        warnings: list[str] = []

        if self.is_production:
            if not self.require_user_auth and not self.api_auth_token:
                errors.append(
                    "Production mode requires REQUIRE_USER_AUTH=true or API_AUTH_TOKEN to protect API routes."
                )
            if self.queue_mode == "cloud_tasks":
                if not self.internal_task_secret:
                    errors.append(
                        "Cloud Tasks queue mode requires INTERNAL_TASK_SECRET to secure /internal/tasks/*."
                    )
                if not self.gcp_project_id or not self.cloud_run_service_url:
                    errors.append(
                        "Cloud Tasks queue mode requires GCP_PROJECT_ID and CLOUD_RUN_SERVICE_URL."
                    )
            if not self.media_signing_secret and not self.api_auth_token:
                warnings.append(
                    "MEDIA_SIGNING_SECRET is unset; signed media URLs will invalidate across container restarts."
                )
            if "127.0.0.1" in self.ollama_base_url or "localhost" in self.ollama_base_url:
                warnings.append(
                    "OLLAMA_BASE_URL points to localhost in production; configure a remote Ollama host or Gemini API."
                )
        else:
            if not self.require_user_auth and not self.api_auth_token:
                warnings.append(
                    "Authentication is disabled in local development mode (REQUIRE_USER_AUTH=false)."
                )

        if strict and errors:
            raise RuntimeError(" | ".join(errors))
        return [*errors, *warnings]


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
