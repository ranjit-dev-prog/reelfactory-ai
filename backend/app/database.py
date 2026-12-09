"""SQLite database initialization and connection helpers."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator

from app.config import get_settings


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_connection() -> sqlite3.Connection:
    settings = get_settings()
    settings.database_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(settings.database_path), check_same_thread=False, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def db_session() -> Iterator[sqlite3.Connection]:
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    """Create tables and seed default brand settings for Curiosity.exe."""
    with db_session() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS brand_settings (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                brand_name TEXT NOT NULL DEFAULT 'Curiosity.exe',
                positioning TEXT NOT NULL DEFAULT 'Interesting technology, science, AI and the future.',
                logo_path TEXT,
                watermark_text TEXT NOT NULL DEFAULT 'Curiosity.exe',
                watermark_enabled INTEGER NOT NULL DEFAULT 0,
                subtitle_style TEXT NOT NULL DEFAULT 'bold_highlight',
                subtitle_primary_color TEXT NOT NULL DEFAULT '#FFFFFF',
                subtitle_highlight_color TEXT NOT NULL DEFAULT '#38BDF8',
                default_voice TEXT NOT NULL DEFAULT 'en-US-AndrewNeural',
                default_voice_rate TEXT NOT NULL DEFAULT '+0%',
                default_music_track TEXT NOT NULL DEFAULT 'ambient_deep_space',
                outro_text TEXT NOT NULL DEFAULT 'Follow Curiosity.exe',
                cta_text TEXT NOT NULL DEFAULT 'Follow Curiosity.exe for daily discoveries in AI, science, and the future.',
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS topics (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                normalized_title TEXT NOT NULL UNIQUE,
                hook TEXT NOT NULL,
                description TEXT NOT NULL,
                category TEXT NOT NULL,
                suggested_duration_sec INTEGER NOT NULL DEFAULT 38,
                target_audience TEXT NOT NULL,
                source_engine TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'discovered',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                topic_id TEXT,
                title TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'Artificial Intelligence',
                target_audience TEXT NOT NULL DEFAULT 'Curious global tech & science viewers',
                status TEXT NOT NULL DEFAULT 'draft',
                script_json TEXT,
                script_approved INTEGER NOT NULL DEFAULT 0,
                voice_name TEXT NOT NULL DEFAULT 'en-US-AndrewNeural',
                voice_rate TEXT NOT NULL DEFAULT '+0%',
                voiceover_path TEXT,
                voiceover_duration_sec REAL,
                voiceover_word_timings_json TEXT,
                music_track TEXT NOT NULL DEFAULT 'ambient_deep_space',
                music_volume REAL NOT NULL DEFAULT 0.14,
                sfx_enabled INTEGER NOT NULL DEFAULT 1,
                subtitle_srt_path TEXT,
                subtitle_ass_path TEXT,
                subtitle_engine TEXT,
                subtitle_segments_json TEXT,
                video_path TEXT,
                thumbnail_path TEXT,
                video_duration_sec REAL,
                caption_text TEXT,
                hashtags_json TEXT,
                error_message TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (topic_id) REFERENCES topics(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS scenes (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL,
                scene_index INTEGER NOT NULL,
                narration_segment TEXT NOT NULL,
                visual_description TEXT NOT NULL,
                image_prompt TEXT NOT NULL,
                camera_movement TEXT NOT NULL DEFAULT 'zoom_in',
                visual_style TEXT NOT NULL DEFAULT 'cinematic dark sci-fi editorial',
                image_path TEXT,
                image_source TEXT,
                attribution TEXT,
                duration_sec REAL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL,
                job_type TEXT NOT NULL,
                status TEXT NOT NULL,
                progress INTEGER NOT NULL DEFAULT 0,
                current_step TEXT NOT NULL DEFAULT 'Queued',
                error_message TEXT,
                started_at TEXT,
                completed_at TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_scenes_project ON scenes(project_id, scene_index);
            CREATE INDEX IF NOT EXISTS idx_jobs_project ON jobs(project_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_projects_created ON projects(created_at DESC);
            """
        )

        existing = conn.execute("SELECT id FROM brand_settings WHERE id = 1").fetchone()
        if not existing:
            conn.execute(
                """
                INSERT INTO brand_settings (
                    id, brand_name, positioning, watermark_text, watermark_enabled,
                    subtitle_style, subtitle_primary_color, subtitle_highlight_color,
                    default_voice, default_voice_rate, default_music_track,
                    outro_text, cta_text, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    1,
                    "Curiosity.exe",
                    "Interesting technology, science, AI and the future.",
                    "Curiosity.exe",
                    0,
                    "bold_highlight",
                    "#FFFFFF",
                    "#38BDF8",
                    "en-US-AndrewNeural",
                    "+0%",
                    "ambient_deep_space",
                    "Follow Curiosity.exe",
                    "Follow Curiosity.exe for daily discoveries in AI, science, and the future.",
                    utc_now_iso(),
                ),
            )


def safe_json_loads(raw: str | None, default: object = None) -> object:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default
