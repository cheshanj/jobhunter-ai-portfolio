import sqlite3

from db.repositories.settings import (
    can_use_user_data_for_training,
    get_privacy_settings,
    update_privacy_settings,
)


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
    return conn


def test_privacy_defaults_exclude_user_data_from_training():
    conn = _conn()

    settings = get_privacy_settings(conn, user_id=1)

    assert settings["allow_training_data_use"] == 0
    assert can_use_user_data_for_training(conn, user_id=1) is False


def test_privacy_training_consent_can_be_enabled():
    conn = _conn()

    update_privacy_settings(
        conn,
        user_id=1,
        retention_days=180,
        generated_retention_days=30,
        allow_training_data_use=True,
    )

    assert can_use_user_data_for_training(conn, user_id=1) is True
