import json
import sqlite3

from training.export_relevance_dataset import consented_relevance_rows


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE privacy_settings (
            user_id INTEGER PRIMARY KEY,
            allow_training_data_use INTEGER DEFAULT 0
        );
        CREATE TABLE ml_training_events (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL,
            job_id INTEGER,
            event_type TEXT,
            label TEXT,
            weight REAL,
            metadata TEXT,
            created_at TEXT
        );
        CREATE TABLE raw_jobs (
            id INTEGER PRIMARY KEY,
            title TEXT,
            company TEXT,
            location TEXT,
            city TEXT,
            province TEXT,
            country TEXT,
            source_board TEXT,
            trust_source TEXT,
            search_keywords TEXT,
            search_location TEXT,
            description TEXT
        );
        CREATE TABLE resumes (
            user_id INTEGER,
            raw_text TEXT,
            is_active INTEGER
        );
        CREATE TABLE user_profiles (
            user_id INTEGER,
            current_title TEXT,
            summary TEXT,
            preferred_titles TEXT,
            preferred_locations TEXT,
            skills TEXT,
            work_experience TEXT
        );
        """
    )
    conn.execute("INSERT INTO privacy_settings VALUES (1, 1)")
    conn.execute("INSERT INTO privacy_settings VALUES (2, 0)")
    conn.execute(
        "INSERT INTO raw_jobs VALUES (10, 'HR Assistant', 'Acme', 'Vancouver, BC', 'Vancouver', 'BC', 'Canada', 'indeed', 'commercial', 'HR', 'Vancouver', 'Support onboarding')"
    )
    for user_id in (1, 2):
        conn.execute(
            "INSERT INTO ml_training_events VALUES (?, ?, 10, 'job_action', 'positive_relevance', 0.8, ?, '2026-06-02')",
            (user_id, user_id, json.dumps({"action": "save"})),
        )
    conn.execute("INSERT INTO resumes VALUES (1, 'Managed employee records.', 1)")
    conn.execute(
        "INSERT INTO user_profiles VALUES (1, 'HR Coordinator', 'People operations', ?, ?, ?, ?)",
        (
            json.dumps(["HR Assistant"]),
            json.dumps(["Vancouver"]),
            json.dumps([{"skill": "onboarding"}]),
            json.dumps([{"title": "Office Admin", "company": "OldCo", "bullets": ["Handled staff files"]}]),
        ),
    )
    return conn


def test_export_includes_only_consented_users():
    rows = consented_relevance_rows(_conn())

    assert len(rows) == 1
    assert rows[0]["user_id"] == 1
    assert rows[0]["source_action"] == "save"


def test_export_includes_job_resume_and_profile_context():
    row = consented_relevance_rows(_conn())[0]

    assert row["job_title"] == "HR Assistant"
    assert "Managed employee records" in row["resume_text"]
    assert "onboarding" in row["profile_text"]
