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


def backup_database() -> str:
    """Create a safe online SQLite backup copy in storage/backups and prune old backups."""
    settings = get_settings()
    backups_dir = settings.storage_dir / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest = backups_dir / f"reelfactory_{stamp}.db"
    src = sqlite3.connect(str(settings.database_path), timeout=30.0)
    dst = sqlite3.connect(str(dest), timeout=30.0)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()

    existing_backups = sorted(backups_dir.glob("reelfactory_*.db"))
    for old in existing_backups[:-5]:
        old.unlink(missing_ok=True)
    return str(dest)


def _apply_migrations(conn: sqlite3.Connection) -> None:
    """Run idempotent schema migrations without altering or deleting existing rows."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            applied_at TEXT NOT NULL
        );
        """
    )
    applied = {
        int(r["version"])
        for r in conn.execute("SELECT version FROM schema_migrations").fetchall()
    }
    now = utc_now_iso()

    if 1 not in applied:
        conn.execute(
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
            (1, "initial_core_tables", now),
        )

    if 2 not in applied:
        scene_cols = {
            r["name"]
            for r in conn.execute("PRAGMA table_info(scenes)").fetchall()
        }
        if "search_keywords" not in scene_cols:
            conn.execute(
                "ALTER TABLE scenes ADD COLUMN search_keywords TEXT NOT NULL DEFAULT '';"
            )
        conn.execute(
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
            (2, "add_scenes_search_keywords", now),
        )

    if 3 not in applied:
        conn.executescript(
            """
            CREATE INDEX IF NOT EXISTS idx_topics_status ON topics(status, category);
            CREATE INDEX IF NOT EXISTS idx_projects_status ON projects(status, updated_at DESC);
            """
        )
        conn.execute(
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
            (3, "add_topic_and_project_status_indexes", now),
        )

    if 4 not in applied:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                email TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'creator',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS media_clips (
                id TEXT PRIMARY KEY,
                user_id TEXT,
                title TEXT NOT NULL,
                filename TEXT NOT NULL,
                media_type TEXT NOT NULL,
                file_path TEXT NOT NULL,
                thumbnail_path TEXT,
                storage_key TEXT,
                duration_sec REAL NOT NULL DEFAULT 5.0,
                width INTEGER NOT NULL DEFAULT 1080,
                height INTEGER NOT NULL DEFAULT 1920,
                fps REAL NOT NULL DEFAULT 30.0,
                has_audio INTEGER NOT NULL DEFAULT 0,
                tags TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS editor_timelines (
                id TEXT PRIMARY KEY,
                user_id TEXT,
                title TEXT NOT NULL,
                aspect_ratio TEXT NOT NULL DEFAULT '9:16',
                export_preset TEXT NOT NULL DEFAULT 'high',
                color_preset TEXT NOT NULL DEFAULT 'none',
                text_overlay_text TEXT NOT NULL DEFAULT '',
                text_overlay_position TEXT NOT NULL DEFAULT 'top',
                watermark_enabled INTEGER NOT NULL DEFAULT 0,
                watermark_text TEXT NOT NULL DEFAULT '',
                music_track TEXT NOT NULL DEFAULT 'ambient_deep_space',
                music_volume REAL NOT NULL DEFAULT 0.14,
                clips_json TEXT NOT NULL DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'draft',
                progress INTEGER NOT NULL DEFAULT 0,
                current_step TEXT NOT NULL DEFAULT 'Draft timeline',
                output_path TEXT,
                thumbnail_path TEXT,
                storage_url TEXT,
                output_duration_sec REAL,
                error_message TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_clips_created ON media_clips(created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_timelines_updated ON editor_timelines(updated_at DESC);
            """
        )
        conn.execute(
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
            (4, "add_users_sessions_clips_editor_timelines", now),
        )


def init_db() -> None:
    """Create tables, apply pending schema migrations, and seed default brand settings."""
    with db_session() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS brand_settings (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                brand_name TEXT NOT NULL DEFAULT 'Curiosity.exe',
                positioning TEXT NOT NULL DEFAULT 'Interesting technology, science, AI and the future.',
                logo_path TEXT,
                watermark_text TEXT NOT NULL DEFAULT '',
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

        _apply_migrations(conn)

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
                    "",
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
