import sqlite3
from datetime import date, datetime, timedelta, timezone

from db.tracking import (
    get_due_follow_ups,
    get_pipeline,
    mark_applied,
    set_follow_up,
    update_details,
    update_status,
)


def _conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(open("db/schema.sql", encoding="utf-8").read())
    conn.execute(
        """INSERT INTO raw_jobs (
            id, title, company, location, description, description_len,
            source_board, scraped_at, hash
        ) VALUES (
            42, 'Office Coordinator', 'Acme Health', 'Vancouver, BC',
            'Coordinate office scheduling.', 3, 'indeed',
            '2026-05-24T00:00:00+00:00', 'job-42'
        )"""
    )
    conn.commit()
    return conn


def test_mark_applied_creates_pipeline_row_and_sets_job_flag():
    conn = _conn()

    mark_applied(conn, 42, 1, notes="Applied via LinkedIn")
    rows = get_pipeline(conn, 1)

    assert len(rows) == 1
    assert rows[0]["title"] == "Office Coordinator"
    assert rows[0]["status"] == "applied"
    assert rows[0]["notes"] == "Applied via LinkedIn"


def test_update_status_validates_and_preserves_notes_when_none():
    conn = _conn()

    mark_applied(conn, 42, 1, notes="Original note")
    update_status(conn, 42, 1, "interviewing")
    row = get_pipeline(conn, 1)[0]

    assert row["status"] == "interviewing"
    assert row["notes"] == "Original note"


def test_follow_ups_return_due_jobs_only():
    conn = _conn()
    due = date.today().isoformat()
    future = (date.today() + timedelta(days=3)).isoformat()

    mark_applied(conn, 42, 1)
    set_follow_up(conn, 42, 1, due)
    assert len(get_due_follow_ups(conn, 1)) == 1

    set_follow_up(conn, 42, 1, future)
    assert get_due_follow_ups(conn, 1) == []


def test_update_details_persists_application_metadata_and_timeline():
    conn = _conn()
    # Application timestamps are persisted in UTC. Base relative schedule dates
    # on that same calendar so this remains ordered near the local UTC rollover.
    today = datetime.now(timezone.utc).date()
    interview_date = (today + timedelta(days=1)).isoformat()
    follow_up_at = (today + timedelta(days=2)).isoformat()

    mark_applied(conn, 42, 1)
    row = update_details(
        conn,
        42,
        1,
        contact_person="Sam Recruiter",
        application_url="https://example.com/apply/42",
        portal_login_note="Use personal email login",
        interview_date=interview_date,
        next_action="Send thank-you note",
        follow_up_at=follow_up_at,
        follow_up_notes="Ask about second round",
        rejection_reason="Role paused",
    )

    assert row["contact_person"] == "Sam Recruiter"
    assert row["application_url"] == "https://example.com/apply/42"
    assert row["portal_login_note"] == "Use personal email login"
    assert row["interview_date"] == interview_date
    assert row["next_action"] == "Send thank-you note"
    assert row["follow_up_notes"] == "Ask about second round"
    assert row["rejection_reason"] == "Role paused"
    assert [event["event"] for event in row["timeline"]] == [
        "follow_up",
        "interview",
        "applied",
    ]
