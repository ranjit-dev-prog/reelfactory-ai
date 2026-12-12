"""Dual SQLite / Cloud SQL PostgreSQL database initialization and connection helpers."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator, Sequence

from app.config import get_settings

_PG_POOL_LOCK = threading.Lock()
_PG_POOL: Any = None
_PG_POOL_URL: str = ""
_PRAGMA_TABLE_INFO_RE = re.compile(r"^\s*PRAGMA\s+table_info\(([^)]+)\)\s*;?\s*$", re.IGNORECASE)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def is_postgres_enabled() -> bool:
    url = get_settings().database_url.strip().lower()
    return url.startswith("postgres://") or url.startswith("postgresql://")


def db_backend_name() -> str:
    return "cloud_sql_postgresql" if is_postgres_enabled() else "sqlite_wal"


def _translate_qmark_sql(sql: str, has_params: bool) -> str:
    """Convert SQLite `?` parameter placeholders to psycopg `%s` outside quotes."""
    out: list[str] = []
    in_single_quote = False
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch == "'":
            out.append(ch)
            if in_single_quote and i + 1 < n and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_single_quote = not in_single_quote
        elif not in_single_quote and ch == "?":
            out.append("%s")
        elif has_params and ch == "%":
            out.append("%%")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _split_sql_statements(script: str) -> list[str]:
    """Split semicolon-delimited DDL/DML scripts while ignoring semicolons inside quotes."""
    stmts: list[str] = []
    buf: list[str] = []
    in_single_quote = False
    i = 0
    n = len(script)
    while i < n:
        ch = script[i]
        if ch == "'":
            buf.append(ch)
            if in_single_quote and i + 1 < n and script[i + 1] == "'":
                buf.append("'")
                i += 2
                continue
            in_single_quote = not in_single_quote
        elif ch == ";" and not in_single_quote:
            stmt = "".join(buf).strip()
            if stmt:
                stmts.append(stmt)
            buf.clear()
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        stmts.append(tail)
    return stmts


class _NoopCursor:
    rowcount = 0

    def fetchone(self) -> None:
        return None

    def fetchall(self) -> list[dict[str, Any]]:
        return []


class _CompatPgConnection:
    """Wraps a pooled psycopg3 connection with sqlite3-compatible `.execute()` & `.executescript()`."""

    def __init__(self, pool: Any, conn: Any) -> None:
        self._pool = pool
        self._conn = conn
        self._closed = False

    def execute(self, sql: str, params: Sequence[Any] | None = None) -> Any:
        stripped = sql.strip()
        upper = stripped.upper()
        if upper.startswith("PRAGMA "):
            match = _PRAGMA_TABLE_INFO_RE.match(stripped)
            if match:
                table_name = match.group(1).strip().strip("'\"`")
                return self._conn.execute(
                    "SELECT column_name AS name FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND table_name = %s",
                    (table_name,),
                )
            return _NoopCursor()

        param_tuple = tuple(params) if params is not None else ()
        translated = _translate_qmark_sql(sql, has_params=bool(param_tuple))
        if param_tuple:
            return self._conn.execute(translated, param_tuple)
        return self._conn.execute(translated)

    def executescript(self, script: str) -> None:
        for stmt in _split_sql_statements(script):
            self.execute(stmt)

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._pool.putconn(self._conn)


def _get_pg_pool() -> Any:
    global _PG_POOL, _PG_POOL_URL
    settings = get_settings()
    url = settings.database_url.strip()
    with _PG_POOL_LOCK:
        if _PG_POOL is None or _PG_POOL_URL != url:
            if _PG_POOL is not None:
                try:
                    _PG_POOL.close()
                except Exception:
                    pass
            try:
                from psycopg.rows import dict_row
                from psycopg_pool import ConnectionPool
            except ImportError as exc:
                raise RuntimeError(
                    "PostgreSQL DATABASE_URL is configured, but psycopg[binary,pool] is not installed."
                ) from exc
            _PG_POOL = ConnectionPool(
                conninfo=url,
                min_size=0,
                max_size=5,
                kwargs={
                    "row_factory": dict_row,
                    "prepare_threshold": None,
                    "connect_timeout": 5,
                },
            )
            _PG_POOL_URL = url
        return _PG_POOL


def get_connection() -> Any:
    if is_postgres_enabled():
        pool = _get_pg_pool()
        conn = pool.getconn()
        return _CompatPgConnection(pool, conn)

    settings = get_settings()
    settings.database_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(settings.database_path), check_same_thread=False, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def db_session() -> Iterator[Any]:
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def check_db_health() -> bool:
    """Verify active database connectivity with a lightweight query."""
    try:
        with db_session() as conn:
            row = conn.execute("SELECT 1 AS ok").fetchone()
            return bool(row)
    except Exception:
        return False


def backup_database() -> str:
    """Create a safe backup copy (SQLite online backup or PostgreSQL JSON snapshot) in storage/backups."""
    settings = get_settings()
    backups_dir = settings.storage_dir / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    if is_postgres_enabled():
        dest = backups_dir / f"reelfactory_pg_{stamp}.json"
        tables = (
            "brand_settings",
            "topics",
            "projects",
            "scenes",
            "jobs",
            "users",
            "media_clips",
            "editor_timelines",
            "scheduled_posts",
            "audit_logs",
        )
        snapshot: dict[str, list[dict[str, Any]]] = {}
        with db_session() as conn:
            for table in tables:
                rows = conn.execute(f"SELECT * FROM {table}").fetchall()
                snapshot[table] = [dict(r) for r in rows]
        dest.write_text(json.dumps(snapshot, indent=2, default=str), encoding="utf-8")
        existing_pg = sorted(backups_dir.glob("reelfactory_pg_*.json"))
        for old in existing_pg[:-5]:
            old.unlink(missing_ok=True)
        return str(dest)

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


def _apply_migrations(conn: Any) -> None:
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
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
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
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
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
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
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
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
            (4, "add_users_sessions_clips_editor_timelines", now),
        )

    if 5 not in applied:
        for tbl in ("projects", "topics"):
            cols = {
                r["name"]
                for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()
            }
            if "user_id" not in cols:
                conn.execute(f"ALTER TABLE {tbl} ADD COLUMN user_id TEXT;")

        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS audit_logs (
                id TEXT PRIMARY KEY,
                user_id TEXT,
                user_email TEXT,
                action TEXT NOT NULL,
                resource TEXT NOT NULL,
                detail TEXT NOT NULL DEFAULT '',
                ip_address TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS scheduled_posts (
                id TEXT PRIMARY KEY,
                user_id TEXT,
                project_id TEXT,
                title TEXT NOT NULL,
                scheduled_date TEXT NOT NULL,
                slot_label TEXT NOT NULL DEFAULT '10:00 AM',
                platform TEXT NOT NULL DEFAULT 'Instagram Reels',
                status TEXT NOT NULL DEFAULT 'scheduled',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs(created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_scheduled_date ON scheduled_posts(scheduled_date ASC, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_projects_user ON projects(user_id, updated_at DESC);
            CREATE INDEX IF NOT EXISTS idx_clips_user ON media_clips(user_id, created_at DESC);
            """
        )
        conn.execute(
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
            (5, "add_rbac_ownership_audit_logs_and_calendar", now),
        )

    if 6 not in applied:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS password_reset_tokens (
                token_hash TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                used_at TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_reset_tokens_user ON password_reset_tokens(user_id);
            """
        )
        conn.execute(
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
            (6, "add_password_reset_tokens", now),
        )

    if 7 not in applied:
        job_cols = {
            r["name"]
            for r in conn.execute("PRAGMA table_info(jobs)").fetchall()
        }
        if "metadata_json" not in job_cols:
            conn.execute("ALTER TABLE jobs ADD COLUMN metadata_json TEXT;")
        conn.execute(
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
            (7, "add_jobs_metadata_json", now),
        )

    if 8 not in applied:
        conn.executescript(
            """
            CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
            CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions(expires_at);
            CREATE INDEX IF NOT EXISTS idx_topics_user ON topics(user_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_timelines_user ON editor_timelines(user_id, updated_at DESC);
            CREATE INDEX IF NOT EXISTS idx_reset_tokens_expires ON password_reset_tokens(expires_at);
            CREATE INDEX IF NOT EXISTS idx_scheduled_user ON scheduled_posts(user_id, scheduled_date ASC);
            """
        )
        conn.execute(
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
            (8, "add_performance_indexes", now),
        )


def init_db() -> None:
    """Create directories, tables, apply pending migrations, and seed default brand settings."""
    get_settings().ensure_directories()
    with db_session() as conn:
        # Fast path on warm/migrated cloud PostgreSQL: skip redundant DDL when latest migration is applied
        try:
            row = conn.execute(
                "SELECT 1 AS ok FROM schema_migrations WHERE version = 8"
            ).fetchone()
            if row:
                return
        except Exception:
            conn.rollback()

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
                metadata_json TEXT,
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
                ON CONFLICT (id) DO NOTHING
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
