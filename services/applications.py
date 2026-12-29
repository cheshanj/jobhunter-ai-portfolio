"""
services/applications.py — application pipeline operations.

Thin wrapper around db/tracking.py so CLI/API callers never open
connections directly.
"""
import logging
from typing import Optional

from db.database import db_connection
from db.repositories.applications import (
    JobNotFoundError,
    NotTrackedError,
    VALID_STATUSES,
    get_due_follow_ups,
    get_pipeline,
    mark_applied,
    set_follow_up,
    update_details as tracking_update_details,
    update_status as tracking_update_status,
)
from db.repositories.cover_letters import get_cover_letter_by_id
from db.repositories.ml_training import record_job_action_training_event
from db.repositories.resume import (
    get_tailored_resume_by_id,
    set_application_attachments as db_set_attachments,
)

__all__ = ["JobNotFoundError", "NotTrackedError", "VALID_STATUSES"]

logger = logging.getLogger(__name__)


def apply(job_id: int, user_id: int = 1, notes: Optional[str] = None) -> dict:
    """Mark a job as applied. Returns the application record."""
    with db_connection() as conn:
        result = mark_applied(conn, job_id, user_id, notes=notes)
        record_job_action_training_event(conn, user_id=user_id, job_id=job_id, action="apply")
        return result


def update_status(
    job_id: int,
    status: str,
    notes: Optional[str] = None,
    user_id: int = 1,
) -> dict:
    """
    Update pipeline status for a tracked application.

    Valid statuses: applied, interviewing, offered, rejected, withdrawn.
    Raises ValueError for unrecognised statuses.
    """
    with db_connection() as conn:
        return tracking_update_status(conn, job_id, user_id, status, notes=notes)


def update_details(
    job_id: int,
    user_id: int = 1,
    **fields: str | None,
) -> dict:
    """Update editable details for a tracked application."""
    with db_connection() as conn:
        return tracking_update_details(conn, job_id, user_id, **fields)


def set_follow_up_date(job_id: int, follow_up_date: str, user_id: int = 1) -> dict:
    """Set a follow-up date (YYYY-MM-DD) for a tracked job."""
    with db_connection() as conn:
        return set_follow_up(conn, job_id, user_id, follow_up_date)


def get_pipeline_summary(user_id: int = 1) -> list[dict]:
    """Return all tracked applications for a user, newest first."""
    with db_connection() as conn:
        return get_pipeline(conn, user_id)


def set_attachments(
    job_id: int,
    user_id: int = 1,
    tailored_resume_id: Optional[int] = None,
    cover_letter_id: Optional[int] = None,
) -> bool:
    """Link a tailored resume and/or cover letter to an applied job. Returns False if not tracked."""
    with db_connection() as conn:
        if tailored_resume_id is not None:
            record = get_tailored_resume_by_id(conn, tailored_resume_id, user_id)
            if record is None or int(record["job_id"]) != int(job_id):
                raise ValueError("Tailored resume version does not belong to this job/user.")
        if cover_letter_id is not None:
            record = get_cover_letter_by_id(conn, cover_letter_id, user_id)
            if record is None or int(record["job_id"]) != int(job_id):
                raise ValueError("Cover letter version does not belong to this job/user.")
        return db_set_attachments(conn, job_id, user_id, tailored_resume_id, cover_letter_id)


def get_due_follow_up_list(user_id: int = 1) -> list[dict]:
    """Return tracked jobs with follow-ups due today or earlier."""
    with db_connection() as conn:
        return get_due_follow_ups(conn, user_id)
