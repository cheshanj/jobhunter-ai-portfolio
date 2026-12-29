"""
db/repositories/applications.py — Application tracking data access layer.

Incorporates the logic previously in db/tracking.py.
"""
from __future__ import annotations

import sqlite3
from datetime import date, datetime, timezone

VALID_STATUSES = {"applied", "interviewing", "offered", "rejected", "withdrawn"}
DETAIL_FIELDS = {
    "notes",
    "follow_up_at",
    "contact_person",
    "application_url",
    "portal_login_note",
    "interview_date",
    "next_action",
    "follow_up_notes",
    "rejection_reason",
}


class JobNotFoundError(ValueError):
    """The referenced job_id does not exist in raw_jobs."""


class NotTrackedError(LookupError):
    """The job exists but has not been applied to by this user."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _assert_job_exists(conn: sqlite3.Connection, job_id: int) -> None:
    """Raise JobNotFoundError if job_id is not in raw_jobs."""
    row = conn.execute("SELECT id FROM raw_jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        raise JobNotFoundError(f"Job {job_id} not found.")


def _validate_status(status: str) -> str:
    """Return a normalized valid pipeline status."""
    normalized = (status or "").strip().lower()
    if normalized not in VALID_STATUSES:
        raise ValueError(
            f"Invalid status '{status}'. Use one of: {', '.join(sorted(VALID_STATUSES))}."
        )
    return normalized


def _timeline_for(row: dict) -> list[dict]:
    """Build a compact application timeline from persisted tracker fields."""
    events = [
        {
            "event": "applied",
            "label": "Application marked applied",
            "at": row.get("applied_at"),
        }
    ]
    if row.get("tailored_resume_id"):
        events.append({
            "event": "tailored_resume",
            "label": f"Tailored resume #{row['tailored_resume_id']} attached",
            "at": row.get("updated_at"),
        })
    if row.get("cover_letter_id"):
        events.append({
            "event": "cover_letter",
            "label": f"Cover letter #{row['cover_letter_id']} attached",
            "at": row.get("updated_at"),
        })
    if row.get("interview_date"):
        events.append({
            "event": "interview",
            "label": f"Interview scheduled: {row['interview_date']}",
            "at": row.get("interview_date"),
        })
    if row.get("follow_up_at"):
        events.append({
            "event": "follow_up",
            "label": f"Follow-up due: {row['follow_up_at']}",
            "at": row.get("follow_up_at"),
        })
    if row.get("status") in {"rejected", "withdrawn", "offered"}:
        events.append({
            "event": f"status_{row['status']}",
            "label": f"Status changed to {row['status']}",
            "at": row.get("updated_at"),
        })
    return sorted(
        [event for event in events if event["at"]],
        key=lambda event: str(event["at"]),
        reverse=True,
    )


def _with_timeline(row: sqlite3.Row) -> dict:
    record = dict(row)
    record["timeline"] = _timeline_for(record)
    return record


def mark_applied(
    conn: sqlite3.Connection, job_id: int, user_id: int, notes: str | None = None
) -> dict:
    """Mark a job as applied for a user. Raises JobNotFoundError if job doesn't exist."""
    _assert_job_exists(conn, job_id)
    now = _now()
    conn.execute(
        """INSERT INTO applied_jobs
               (user_id, job_id, applied_at, status, notes, updated_at)
           VALUES (?, ?, ?, 'applied', ?, ?)
           ON CONFLICT(user_id, job_id) DO UPDATE SET
               status='applied',
               notes=COALESCE(excluded.notes, applied_jobs.notes),
               updated_at=excluded.updated_at""",
        (user_id, job_id, now, notes, now),
    )
    conn.commit()
    return {"job_id": job_id, "user_id": user_id, "status": "applied", "applied_at": now}


def update_status(
    conn: sqlite3.Connection,
    job_id: int,
    user_id: int,
    status: str,
    notes: str | None = None,
) -> dict:
    """Update an applied job's pipeline status.

    Raises JobNotFoundError if job doesn't exist.
    Raises NotTrackedError if the job hasn't been applied to yet.
    """
    _assert_job_exists(conn, job_id)
    normalized = _validate_status(status)
    existing = conn.execute(
        "SELECT id FROM applied_jobs WHERE user_id = ? AND job_id = ?", (user_id, job_id)
    ).fetchone()
    if existing is None:
        raise NotTrackedError(f"Job {job_id} has not been applied to yet. Use /apply first.")
    now = _now()
    conn.execute(
        """UPDATE applied_jobs
           SET status = ?, notes = COALESCE(?, notes), updated_at = ?
           WHERE user_id = ? AND job_id = ?""",
        (normalized, notes, now, user_id, job_id),
    )
    conn.commit()
    return {"job_id": job_id, "user_id": user_id, "status": normalized, "updated_at": now}


def update_details(
    conn: sqlite3.Connection,
    job_id: int,
    user_id: int,
    **fields: str | None,
) -> dict:
    """Update editable application tracker details for a tracked job."""
    _assert_job_exists(conn, job_id)
    existing = conn.execute(
        "SELECT id FROM applied_jobs WHERE user_id = ? AND job_id = ?", (user_id, job_id)
    ).fetchone()
    if existing is None:
        raise NotTrackedError(f"Job {job_id} has not been applied to yet. Use /apply first.")

    updates = {key: value for key, value in fields.items() if key in DETAIL_FIELDS}
    if "status" in fields and fields["status"] is not None:
        updates["status"] = _validate_status(str(fields["status"]))
    if not updates:
        return get_application(conn, job_id, user_id)

    updates["updated_at"] = _now()
    assignments = ", ".join(f"{column} = ?" for column in updates)
    params = [*updates.values(), user_id, job_id]
    conn.execute(
        f"UPDATE applied_jobs SET {assignments} WHERE user_id = ? AND job_id = ?",
        params,
    )
    conn.commit()
    return get_application(conn, job_id, user_id)


def get_application(conn: sqlite3.Connection, job_id: int, user_id: int) -> dict:
    """Return one tracked application with job summary fields and timeline."""
    row = conn.execute(
        """SELECT aj.*, r.title, r.company
           FROM applied_jobs aj
           JOIN raw_jobs r ON r.id = aj.job_id
           WHERE aj.user_id = ? AND aj.job_id = ?""",
        (user_id, job_id),
    ).fetchone()
    if row is None:
        raise NotTrackedError(f"Job {job_id} has not been applied to yet. Use /apply first.")
    return _with_timeline(row)


def get_pipeline(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """Return all tracked applications for a user."""
    rows = conn.execute(
        """SELECT aj.*, r.title, r.company
           FROM applied_jobs aj
           JOIN raw_jobs r ON r.id = aj.job_id
           WHERE aj.user_id = ?
           ORDER BY aj.applied_at DESC, aj.id DESC""",
        (user_id,),
    ).fetchall()
    return [_with_timeline(row) for row in rows]


def set_follow_up(
    conn: sqlite3.Connection, job_id: int, user_id: int, follow_up_date: str
) -> dict:
    """Set a follow-up date for a tracked job.

    Raises JobNotFoundError if the job doesn't exist.
    Raises NotTrackedError if the job hasn't been applied to yet.
    """
    _assert_job_exists(conn, job_id)
    existing = conn.execute(
        "SELECT id FROM applied_jobs WHERE user_id = ? AND job_id = ?", (user_id, job_id)
    ).fetchone()
    if existing is None:
        raise NotTrackedError(f"Job {job_id} has not been applied to yet. Use /apply first.")
    now = _now()
    conn.execute(
        """UPDATE applied_jobs
           SET follow_up_at = ?, updated_at = ?
           WHERE user_id = ? AND job_id = ?""",
        (follow_up_date, now, user_id, job_id),
    )
    conn.commit()
    return {"job_id": job_id, "user_id": user_id, "follow_up_at": follow_up_date}


def get_due_follow_ups(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """Return tracked jobs with follow-ups due today or earlier."""
    today = date.today().isoformat()
    rows = conn.execute(
        """SELECT aj.*, r.title, r.company
           FROM applied_jobs aj
           JOIN raw_jobs r ON r.id = aj.job_id
           WHERE aj.user_id = ?
             AND aj.follow_up_at IS NOT NULL
             AND aj.follow_up_at <= ?
             AND aj.status NOT IN ('rejected', 'withdrawn')
           ORDER BY aj.follow_up_at ASC, aj.applied_at DESC""",
        (user_id, today),
    ).fetchall()
    return [_with_timeline(row) for row in rows]
