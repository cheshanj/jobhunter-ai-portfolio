import json
import sqlite3

from db.repositories.ml_training import (
    list_training_events,
    record_job_action_training_event,
    record_training_event,
)
from db.repositories.settings import update_privacy_settings


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE privacy_settings (
            user_id INTEGER PRIMARY KEY,
            retention_days INTEGER DEFAULT 365,
            generated_retention_days INTEGER DEFAULT 90,
            allow_training_data_use INTEGER DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE ml_training_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            job_id INTEGER,
            event_type TEXT NOT NULL,
            label TEXT NOT NULL,
            weight REAL DEFAULT 1.0,
            metadata TEXT,
            created_at TEXT NOT NULL
        )
        """
    )
    return conn


def test_training_event_is_skipped_without_consent():
    conn = _conn()

    recorded = record_training_event(
        conn,
        user_id=1,
        job_id=42,
        event_type="job_action",
        label="positive_relevance",
    )

    assert recorded is False
    assert list_training_events(conn, user_id=1) == []


def test_training_event_records_after_explicit_consent():
    conn = _conn()
    update_privacy_settings(
        conn,
        user_id=1,
        retention_days=365,
        generated_retention_days=90,
        allow_training_data_use=True,
    )

    recorded = record_job_action_training_event(conn, user_id=1, job_id=42, action="apply")

    events = list_training_events(conn, user_id=1)
    assert recorded is True
    assert events[0]["label"] == "strong_positive_relevance"
    assert events[0]["weight"] == 1.0
    assert json.loads(events[0]["metadata"]) == {"action": "apply"}


def test_hide_action_records_negative_relevance_label():
    conn = _conn()
    update_privacy_settings(
        conn,
        user_id=1,
        retention_days=365,
        generated_retention_days=90,
        allow_training_data_use=True,
    )

    record_job_action_training_event(conn, user_id=1, job_id=42, action="hide")

    assert list_training_events(conn, user_id=1)[0]["label"] == "negative_relevance"
