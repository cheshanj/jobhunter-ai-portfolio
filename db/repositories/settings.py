"""
db/repositories/settings.py — User settings, privacy, and audit data access layer.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_user_setting(
    conn: sqlite3.Connection, user_id: int, key: str, default: dict
) -> dict:
    """Return a JSON user setting, falling back to default when missing or invalid."""
    row = conn.execute(
        "SELECT value FROM user_settings WHERE user_id = ? AND key = ?",
        (user_id, key),
    ).fetchone()
    if not row:
        return dict(default)
    try:
        value = json.loads(row["value"])
    except (TypeError, json.JSONDecodeError):
        return dict(default)
    return {**default, **value} if isinstance(value, dict) else dict(default)


def update_user_setting(
    conn: sqlite3.Connection, user_id: int, key: str, value: dict
) -> dict:
    """Persist one JSON user setting and return the merged result."""
    now = _now()
    conn.execute(
        """INSERT INTO user_settings (user_id, key, value, updated_at)
           VALUES (?, ?, ?, ?)
           ON CONFLICT(user_id, key) DO UPDATE SET
               value = excluded.value,
               updated_at = excluded.updated_at""",
        (user_id, key, json.dumps(value), now),
    )
    conn.commit()
    return get_user_setting(conn, user_id, key, value)


def record_audit_event(
    conn: sqlite3.Connection,
    *,
    user_id: int | None,
    event_type: str,
    entity_type: str | None = None,
    entity_id: str | None = None,
    summary: str | None = None,
    metadata: dict | None = None,
    commit: bool = True,
) -> None:
    """Insert an audit event row."""
    try:
        metadata_json = json.dumps(metadata or {})
    except TypeError:
        metadata_json = json.dumps({k: str(v) for k, v in (metadata or {}).items()})
    conn.execute(
        """INSERT INTO audit_events
           (user_id, event_type, entity_type, entity_id, summary, metadata, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (user_id, event_type, entity_type, entity_id, summary, metadata_json, _now()),
    )
    if commit:
        conn.commit()


def list_audit_events(
    conn: sqlite3.Connection, user_id: int, limit: int = 100
) -> list[dict]:
    """Return audit events for a user (or global events), newest first."""
    rows = conn.execute(
        """SELECT id, user_id, event_type, entity_type, entity_id, summary, metadata, created_at
           FROM audit_events
           WHERE user_id = ? OR user_id IS NULL
           ORDER BY id DESC
           LIMIT ?""",
        (user_id, limit),
    ).fetchall()
    return [dict(r) for r in rows]


def get_privacy_settings(conn: sqlite3.Connection, user_id: int) -> dict:
    """Return privacy settings for a user, creating defaults if they don't exist."""
    now = _now()
    conn.execute(
        """INSERT OR IGNORE INTO privacy_settings
           (user_id, retention_days, generated_retention_days, allow_training_data_use, created_at, updated_at)
           VALUES (?, 365, 90, 0, ?, ?)""",
        (user_id, now, now),
    )
    conn.commit()
    row = conn.execute(
        "SELECT * FROM privacy_settings WHERE user_id = ?", (user_id,)
    ).fetchone()
    return dict(row)


def update_privacy_settings(
    conn: sqlite3.Connection,
    user_id: int,
    *,
    retention_days: int,
    generated_retention_days: int,
    allow_training_data_use: bool = False,
) -> dict:
    """Upsert privacy settings and return the result."""
    now = _now()
    conn.execute(
        """INSERT INTO privacy_settings
           (user_id, retention_days, generated_retention_days, allow_training_data_use, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?)
           ON CONFLICT(user_id) DO UPDATE SET
               retention_days = excluded.retention_days,
               generated_retention_days = excluded.generated_retention_days,
               allow_training_data_use = excluded.allow_training_data_use,
               updated_at = excluded.updated_at""",
        (user_id, retention_days, generated_retention_days, int(allow_training_data_use), now, now),
    )
    conn.commit()
    return get_privacy_settings(conn, user_id)


def can_use_user_data_for_training(conn: sqlite3.Connection, user_id: int) -> bool:
    """Return True only when the user explicitly allows personal data in ML training."""
    settings = get_privacy_settings(conn, user_id)
    return bool(settings.get("allow_training_data_use"))
