"""
db/repositories/cover_letters.py — Cover letter data access layer.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def insert_cover_letter(
    conn: sqlite3.Connection,
    user_id: int,
    job_id: int,
    content: str,
) -> int:
    """Insert a new cover letter row and return its id."""
    now = _now()
    cursor = conn.execute(
        """INSERT INTO cover_letters (user_id, job_id, created_at, content, approved)
           VALUES (?, ?, ?, ?, 0)""",
        (user_id, job_id, now, content),
    )
    conn.commit()
    return cursor.lastrowid


def get_cover_letter(
    conn: sqlite3.Connection,
    job_id: int,
    user_id: int,
) -> dict | None:
    """Return the newest cover letter for a job/user pair, or None."""
    row = conn.execute(
        """SELECT * FROM cover_letters
           WHERE user_id = ? AND job_id = ?
           ORDER BY id DESC LIMIT 1""",
        (user_id, job_id),
    ).fetchone()
    return dict(row) if row else None


def get_cover_letter_by_id(
    conn: sqlite3.Connection,
    letter_id: int,
    user_id: int,
) -> dict | None:
    """Return a cover letter by its ID scoped to a user, or None."""
    row = conn.execute(
        "SELECT * FROM cover_letters WHERE id = ? AND user_id = ?",
        (letter_id, user_id),
    ).fetchone()
    return dict(row) if row else None


def approve_cover_letter(
    conn: sqlite3.Connection,
    letter_id: int,
    user_id: int,
) -> bool:
    """Mark a cover letter as approved. Returns True on success."""
    cur = conn.execute(
        "UPDATE cover_letters SET approved = 1 WHERE id = ? AND user_id = ?",
        (letter_id, user_id),
    )
    conn.commit()
    return cur.rowcount > 0


def update_cover_letter_content(
    conn: sqlite3.Connection,
    letter_id: int,
    content: str,
    user_id: int,
) -> bool:
    """Replace a cover letter's body text (resets approval). Returns True on success."""
    cur = conn.execute(
        "UPDATE cover_letters SET content = ?, approved = 0 WHERE id = ? AND user_id = ?",
        (content.strip(), letter_id, user_id),
    )
    conn.commit()
    return cur.rowcount > 0


def archive_cover_letter(
    conn: sqlite3.Connection,
    letter_id: int,
    user_id: int,
) -> bool:
    """Soft-archive a cover letter version. Returns True on success."""
    cur = conn.execute(
        "UPDATE cover_letters SET archived_at = ? WHERE id = ? AND user_id = ?",
        (_now(), letter_id, user_id),
    )
    conn.commit()
    return cur.rowcount > 0


def mark_cover_letter_exported(
    conn: sqlite3.Connection,
    letter_id: int,
    exported_at: str,
    export_path: str | Path,
    user_id: int,
) -> bool:
    """Record the export timestamp and path on a cover letter. Returns True on success."""
    cur = conn.execute(
        "UPDATE cover_letters SET exported_at = ?, export_path = ? WHERE id = ? AND user_id = ?",
        (exported_at, str(export_path), letter_id, user_id),
    )
    conn.commit()
    return cur.rowcount > 0
