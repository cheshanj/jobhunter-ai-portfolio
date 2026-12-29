"""Tests for job catalogue cleanup."""
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from db.repositories.jobs import count_jobs, purge_jobs


def _iso(days_ago: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()


@pytest.fixture
def conn():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript(
        """
        CREATE TABLE raw_jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT, company TEXT, hash TEXT UNIQUE, scraped_at TEXT
        );
        CREATE TABLE job_sources (
            job_id INTEGER NOT NULL, source_board TEXT, UNIQUE(job_id, source_board)
        );
        CREATE TABLE job_user_state (
            user_id INTEGER NOT NULL, job_id INTEGER NOT NULL,
            is_bookmarked INTEGER DEFAULT 0, PRIMARY KEY (user_id, job_id)
        );
        CREATE TABLE ml_training_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, job_id INTEGER, label TEXT
        );
        CREATE TABLE applied_jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, job_id INTEGER
        );
        CREATE TABLE tailored_resumes (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, job_id INTEGER
        );
        CREATE TABLE cover_letters (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, job_id INTEGER
        );
        """
    )
    for index, age in enumerate([1, 5, 20, 60], start=1):
        connection.execute(
            "INSERT INTO raw_jobs (id, title, company, hash, scraped_at) VALUES (?, ?, ?, ?, ?)",
            (index, f"Job {index}", "Acme", f"hash{index}", _iso(age)),
        )
        connection.execute("INSERT INTO job_sources (job_id, source_board) VALUES (?, 'indeed')", (index,))
        connection.execute("INSERT INTO job_user_state (user_id, job_id) VALUES (1, ?)", (index,))
        connection.execute("INSERT INTO ml_training_events (job_id, label) VALUES (?, 'positive')", (index,))
    connection.commit()
    yield connection
    connection.close()


def test_purge_all_clears_catalogue(conn):
    result = purge_jobs(conn, older_than=None, keep_tracked=True)
    assert result == {"deleted": 4, "skipped_tracked": 0, "remaining": 0}
    assert count_jobs(conn) == 0


def test_purge_removes_child_rows(conn):
    purge_jobs(conn, older_than=None, keep_tracked=True)
    for table in ("job_sources", "job_user_state", "ml_training_events"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


def test_purge_respects_older_than_cutoff(conn):
    result = purge_jobs(conn, older_than=_iso(10), keep_tracked=True)
    assert result["deleted"] == 2  # the 20- and 60-day-old rows
    assert result["remaining"] == 2
    remaining = {row[0] for row in conn.execute("SELECT id FROM raw_jobs")}
    assert remaining == {1, 2}


@pytest.mark.parametrize("table", ["applied_jobs", "tailored_resumes", "cover_letters"])
def test_purge_keeps_jobs_with_history(conn, table):
    conn.execute(f"INSERT INTO {table} (user_id, job_id) VALUES (1, 3)")
    conn.commit()

    result = purge_jobs(conn, older_than=None, keep_tracked=True)

    assert result["deleted"] == 3
    assert result["skipped_tracked"] == 1
    assert [row[0] for row in conn.execute("SELECT id FROM raw_jobs")] == [3]


def test_purge_include_tracked_deletes_everything(conn):
    conn.execute("INSERT INTO applied_jobs (user_id, job_id) VALUES (1, 3)")
    conn.commit()

    result = purge_jobs(conn, older_than=None, keep_tracked=False)

    assert result["deleted"] == 4
    assert result["skipped_tracked"] == 0
    assert count_jobs(conn) == 0


def test_purge_ignores_missing_optional_tables(conn):
    conn.execute("DROP TABLE ml_training_events")
    conn.execute("DROP TABLE cover_letters")
    conn.commit()

    result = purge_jobs(conn, older_than=None, keep_tracked=True)

    assert result["deleted"] == 4


def test_service_rejects_negative_days(monkeypatch):
    import services.jobs as svc

    with pytest.raises(ValueError):
        svc.purge_jobs(older_than_days=-1)
