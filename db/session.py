"""
db/session.py — SQLAlchemy engine, session factory, and FastAPI get_db() dependency.

SQLite pragmas (WAL mode, foreign keys) are applied via a connect event listener
so they fire on every new connection without needing migration scripts.
"""
from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from config import settings

_connect_args: dict = {}
if "sqlite" in settings.database_url:
    _connect_args["check_same_thread"] = False

engine = create_engine(settings.database_url, connect_args=_connect_args)


@event.listens_for(engine, "connect")
def _sqlite_pragmas(dbapi_conn: object, _record: object) -> None:
    """Enable WAL mode and foreign key enforcement for every SQLite connection."""
    if "sqlite" not in settings.database_url:
        return
    cur = dbapi_conn.cursor()  # type: ignore[union-attr]
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA foreign_keys=ON")
    cur.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that provides a database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
