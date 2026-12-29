"""Consent-gated ML training event repository."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

from db.repositories.settings import can_use_user_data_for_training


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def record_training_event(
    conn: sqlite3.Connection,
    *,
    user_id: int,
    job_id: int | None,
    event_type: str,
    label: str,
    weight: float = 1.0,
    metadata: dict | None = None,
) -> bool:
    """Record one training event only when the user has explicitly opted in."""
    if not can_use_user_data_for_training(conn, user_id):
        return False
    conn.execute(
        """INSERT INTO ml_training_events
           (user_id, job_id, event_type, label, weight, metadata, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            user_id,
            job_id,
            event_type,
            label,
            float(weight),
            json.dumps(metadata or {}),
            _now(),
        ),
    )
    conn.commit()
    return True


def record_job_action_training_event(
    conn: sqlite3.Connection,
    *,
    user_id: int,
    job_id: int,
    action: str,
) -> bool:
    """Map a user job action to a relevance-training label."""
    labels = {
        "save": ("positive_relevance", 0.8),
        "apply": ("strong_positive_relevance", 1.0),
        "hide": ("negative_relevance", 0.9),
        "mark_viewed": ("weak_positive_relevance", 0.2),
    }
    if action not in labels:
        return False
    label, weight = labels[action]
    return record_training_event(
        conn,
        user_id=user_id,
        job_id=job_id,
        event_type="job_action",
        label=label,
        weight=weight,
        metadata={"action": action},
    )


def list_training_events(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """Return training events for a user, newest first."""
    rows = conn.execute(
        """SELECT id, user_id, job_id, event_type, label, weight, metadata, created_at
           FROM ml_training_events
           WHERE user_id = ?
           ORDER BY id DESC""",
        (user_id,),
    ).fetchall()
    return [dict(row) for row in rows]
