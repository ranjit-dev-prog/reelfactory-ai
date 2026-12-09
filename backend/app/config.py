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

# Load .env from backend/.env or project root .env if present
for env_candidate in (BASE_DIR / ".env", ROOT_DIR / ".env"):
    if env_candidate.exists():
        load_dotenv(env_candidate, override=False)


class Settings(BaseModel):
    """Runtime settings loaded from environment variables."""

    app_name: str = "ReelFactory AI"
    api_prefix: str = "/api"
    backend_host: str = Field(default_factory=lambda: os.getenv("BACKEND_HOST", "127.0.0.1"))
    backend_port: int = Field(default_factory=lambda: int(os.getenv("BACKEND_PORT", "8000")))
    frontend_origin: str = Field(
        default_factory=lambda: os.getenv("FRONTEND_ORIGIN", "http://localhost:3000")
    )

    # Storage paths
    storage_dir: Path = Field(
        default_factory=lambda: Path(os.getenv("STORAGE_DIR", str(BASE_DIR / "storage"))).resolve()
    )
    database_path: Path = Field(
        default_factory=lambda: Path(
            os.getenv("DATABASE_PATH", str(BASE_DIR / "storage" / "reelfactory.db"))
        ).resolve()
    )

    # Optional AI / Media APIs (all optional, never mandatory)
    gemini_api_key: str = Field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    gemini_model: str = Field(
        default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
    )
    ollama_base_url: str = Field(
        default_factory=lambda: os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip()
    )
    ollama_model: str = Field(
        default_factory=lambda: os.getenv("OLLAMA_MODEL", "qwen2.5:3b").strip()
    )
    hf_api_token: str = Field(default_factory=lambda: os.getenv("HF_API_TOKEN", "").strip())
    hf_image_model: str = Field(
        default_factory=lambda: os.getenv(
            "HF_IMAGE_MODEL", "black-forest-labs/FLUX.1-schnell"
        ).strip()
    )

    # Speech & Audio & Video processing
    whisper_model: str = Field(default_factory=lambda: os.getenv("WHISPER_MODEL", "tiny.en").strip())
    whisper_compute_type: str = Field(
        default_factory=lambda: os.getenv("WHISPER_COMPUTE_TYPE", "int8").strip()
    )
    ffmpeg_timeout_seconds: int = Field(
        default_factory=lambda: int(os.getenv("FFMPEG_TIMEOUT_SECONDS", "300"))
    )
    max_upload_mb: int = Field(default_factory=lambda: int(os.getenv("MAX_UPLOAD_MB", "15")))
    temp_retention_hours: int = Field(
        default_factory=lambda: int(os.getenv("TEMP_RETENTION_HOURS", "24"))
    )
    ffmpeg_path_override: str = Field(default_factory=lambda: os.getenv("FFMPEG_PATH", "").strip())
    ffprobe_path_override: str = Field(default_factory=lambda: os.getenv("FFPROBE_PATH", "").strip())

    # Derived directories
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


def resolve_ffprobe_executable(override: str = "", ffmpeg_exe: Optional[str] = None) -> Optional[str]:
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
