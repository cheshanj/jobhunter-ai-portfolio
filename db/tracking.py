"""Application tracking helpers — compatibility shim.

All logic now lives in db/repositories/applications.py.
This module re-exports everything so existing callers (CLI, tests) continue to work.
"""
from db.repositories.applications import (
    VALID_STATUSES,
    JobNotFoundError,
    NotTrackedError,
    get_due_follow_ups,
    get_pipeline,
    mark_applied,
    set_follow_up,
    update_details,
    update_status,
)

__all__ = [
    "VALID_STATUSES",
    "JobNotFoundError",
    "NotTrackedError",
    "get_due_follow_ups",
    "get_pipeline",
    "mark_applied",
    "set_follow_up",
    "update_details",
    "update_status",
]
