"""
db/init.py — Database initialisation via Alembic migrations.

Called at FastAPI startup (api/main.py lifespan) and by CLI (main.py init).
"""
from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url

logger = logging.getLogger(__name__)

_ALEMBIC_INI = str(Path(__file__).resolve().parent.parent / "alembic.ini")


def run_migrations(database_url: str | None = None) -> None:
    """Run all pending Alembic migrations up to head."""
    if database_url:
        _cleanup_stale_sqlite_batch_tables(database_url)
    cfg = Config(_ALEMBIC_INI)
    if database_url:
        cfg.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(cfg, "head")
    logger.info("Database migrations applied successfully.")


def _cleanup_stale_sqlite_batch_tables(database_url: str) -> None:
    """Drop Alembic SQLite batch temp tables left by an interrupted migration."""
    url = make_url(database_url)
    if url.drivername not in {"sqlite", "sqlite+pysqlite"}:
        return
    if not url.database or url.database == ":memory:":
        return

    db_path = Path(url.database)
    if not db_path.exists():
        return

    with sqlite3.connect(str(db_path)) as conn:
        rows = conn.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
              AND name LIKE '_alembic_tmp_%'
            """
        ).fetchall()
        for (table_name,) in rows:
            conn.execute(f'DROP TABLE IF EXISTS "{table_name}"')
            logger.warning("Removed stale Alembic SQLite batch table %s", table_name)
