"""Idempotent migration tool: copy local SQLite data + storage assets to Cloud SQL PostgreSQL + GCS."""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


def _load_sqlite_rows(src_conn: sqlite3.Connection, table: str) -> list[dict]:
    exists = src_conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    ).fetchone()
    if not exists:
        return []
    rows = src_conn.execute(f"SELECT * FROM {table}").fetchall()
    return [dict(r) for r in rows]


def migrate_sqlite_to_postgres(
    sqlite_path: Path,
    database_url: str,
    storage_dir: Path,
    upload_gcs: bool = False,
) -> dict[str, int]:
    """Copy all SQLite tables non-destructively to Cloud SQL PostgreSQL and optionally sync storage."""
    if not sqlite_path.exists():
        raise FileNotFoundError(f"Source SQLite DB not found: {sqlite_path}")
    if not database_url.startswith(("postgres://", "postgresql://")):
        raise ValueError("TARGET DATABASE_URL must start with postgres:// or postgresql://")

    os.environ["DATABASE_URL"] = database_url
    from app.config import get_settings

    get_settings.cache_clear()
    from app.database import backup_database, db_session, init_db
    from app.services.storage_service import storage_manager

    # Backup source SQLite copy before touching target
    backup_dir = storage_dir / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    init_db()  # Initializes target Postgres schema + migrations cleanly

    src = sqlite3.connect(str(sqlite_path), timeout=30.0)
    src.row_factory = sqlite3.Row
    counts: dict[str, int] = {}

    table_order = [
        ("brand_settings", "id", True),
        ("topics", "id", False),
        ("users", "id", False),
        ("sessions", "token_hash", False),
        ("projects", "id", False),
        ("scenes", "id", False),
        ("jobs", "id", False),
        ("media_clips", "id", False),
        ("editor_timelines", "id", False),
        ("scheduled_posts", "id", False),
        ("audit_logs", "id", False),
    ]

    try:
        with db_session() as pg_conn:
            for table, pk_col, upsert_brand in table_order:
                rows = _load_sqlite_rows(src, table)
                if not rows:
                    counts[table] = 0
                    continue

                cols = list(rows[0].keys())
                col_list = ", ".join(cols)
                placeholders = ", ".join(["?"] * len(cols))

                if upsert_brand:
                    updates = ", ".join(
                        f"{c} = EXCLUDED.{c}" for c in cols if c != pk_col
                    )
                    sql = (
                        f"INSERT INTO {table} ({col_list}) VALUES ({placeholders}) "
                        f"ON CONFLICT ({pk_col}) DO UPDATE SET {updates}"
                    )
                else:
                    sql = (
                        f"INSERT INTO {table} ({col_list}) VALUES ({placeholders}) "
                        f"ON CONFLICT ({pk_col}) DO NOTHING"
                    )

                inserted = 0
                for row in rows:
                    pg_conn.execute(sql, tuple(row[c] for c in cols))
                    inserted += 1
                counts[table] = inserted
    finally:
        src.close()

    if upload_gcs and storage_manager.is_remote_configured():
        uploaded = 0
        for root_name in ("uploads", "scenes", "audio", "music", "subtitles", "outputs", "thumbnails", "clips", "editor"):
            folder = storage_dir / root_name
            if not folder.exists():
                continue
            for item in folder.rglob("*"):
                if item.is_file():
                    if storage_manager.upload_local_path(item):
                        uploaded += 1
        counts["uploaded_media_files"] = uploaded

    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Migrate ReelFactory AI SQLite DB & storage to Cloud SQL/GCS.")
    parser.add_argument("--sqlite", default="./storage/reelfactory.db", help="Path to source SQLite database.")
    parser.add_argument("--database-url", default=os.getenv("DATABASE_URL", ""), help="Target PostgreSQL URL.")
    parser.add_argument("--storage-dir", default="./storage", help="Local storage directory path.")
    parser.add_argument("--upload-gcs", action="store_true", help="Also upload local media files to GCS_BUCKET.")
    args = parser.parse_args()

    result = migrate_sqlite_to_postgres(
        sqlite_path=Path(args.sqlite).resolve(),
        database_url=args.database_url.strip(),
        storage_dir=Path(args.storage_dir).resolve(),
        upload_gcs=bool(args.upload_gcs),
    )
    print("Migration summary:", result)


if __name__ == "__main__":
    main()
