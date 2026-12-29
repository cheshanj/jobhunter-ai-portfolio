"""api/routers/applications.py — application pipeline routes."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

import services.applications as svc
from services.applications import JobNotFoundError, NotTrackedError
from api.deps import current_user_id
from api.models import (
    ActionResult,
    ApplicationRecord,
    ApplicationUpdateRequest,
    ApplyRequest,
    AttachmentRequest,
    FollowUpRequest,
    StatusUpdateRequest,
)

router = APIRouter(prefix="/applications", tags=["applications"])

UserId = Annotated[int, Depends(current_user_id)]


@router.get("/", response_model=list[ApplicationRecord])
def get_pipeline(user_id: UserId):
    """Return all tracked applications for the current user."""
    return svc.get_pipeline_summary(user_id)


@router.get("/follow-ups", response_model=list[ApplicationRecord])
def get_due_follow_ups(user_id: UserId):
    """Return tracked jobs with follow-ups due today or earlier."""
    return svc.get_due_follow_up_list(user_id)


@router.post(
    "/{job_id}/apply",
    response_model=ApplicationRecord,
    responses={404: {"description": "Job not found"}},
)
def apply(job_id: int, body: ApplyRequest, user_id: UserId):
    """Mark a job as applied."""
    try:
        return svc.apply(job_id, user_id=user_id, notes=body.notes)
    except JobNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.patch(
    "/{job_id}/status",
    response_model=ApplicationRecord,
    responses={
        404: {"description": "Job not found"},
        409: {"description": "Job not tracked"},
        422: {"description": "Invalid status value"},
    },
)
def update_status(job_id: int, body: StatusUpdateRequest, user_id: UserId):
    """Update the pipeline status for a tracked application."""
    try:
        return svc.update_status(job_id, status=body.status, notes=body.notes, user_id=user_id)
    except JobNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except NotTrackedError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.patch(
    "/{job_id}",
    response_model=ApplicationRecord,
    responses={
        404: {"description": "Job not found"},
        409: {"description": "Job not tracked"},
        422: {"description": "Invalid tracker detail"},
    },
)
def update_application(job_id: int, body: ApplicationUpdateRequest, user_id: UserId):
    """Update tracker metadata for one application."""
    try:
        return svc.update_details(job_id, user_id=user_id, **body.model_dump(exclude_unset=True))
    except JobNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except NotTrackedError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.patch(
    "/{job_id}/attachments",
    response_model=ActionResult,
    responses={409: {"description": "Job not tracked"}},
)
def set_attachments(job_id: int, body: AttachmentRequest, user_id: UserId):
    """Link a tailored resume and/or cover letter to a tracked application."""
    try:
        ok = svc.set_attachments(job_id, user_id, body.tailored_resume_id, body.cover_letter_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if not ok:
        raise HTTPException(status_code=409, detail=f"Job {job_id} is not tracked. Apply first.")
    return ActionResult(ok=True)


@router.put(
    "/{job_id}/follow-up",
    response_model=ActionResult,
    responses={
        404: {"description": "Job not found"},
        409: {"description": "Job not tracked"},
    },
)
def set_follow_up(job_id: int, body: FollowUpRequest, user_id: UserId):
    """Set a follow-up date (YYYY-MM-DD) for a tracked job."""
    try:
        svc.set_follow_up_date(job_id, body.follow_up_date, user_id=user_id)
    except JobNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except NotTrackedError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return ActionResult(ok=True)
