"""api/routers/jobs.py — job listing, detail, save/hide, and stats routes."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

import services.jobs as svc
from api.deps import current_user_id
from api.models import (
    ActionResult,
    BulkJobActionRequest,
    BulkJobActionResult,
    CompanyNotesResult,
    JobDetail,
    JobPage,
    JobPurgeRequest,
    JobPurgeResult,
    JobStats,
    NotesRequest,
    NotesResult,
    QueueCounts,
    RelevanceScoreResult,
    TimelineEvent,
)

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("/stats", response_model=JobStats)
def get_stats(user_id: int = Depends(current_user_id)):
    """Return database-wide job statistics."""
    return svc.get_stats(user_id=user_id)


@router.get("/", response_model=JobPage)
def list_jobs(
    user_id: int = Depends(current_user_id),
    limit: int = 50,
    offset: int = 0,
    sort: str = "scraped_at",
    board: Optional[str] = None,
    province: Optional[str] = None,
    location_query: Optional[str] = None,
    radius_km: Optional[int] = None,
    location_lat: Optional[float] = None,
    location_lng: Optional[float] = None,
    keywords: Optional[str] = None,
    company: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    salary_min: Optional[float] = None,
    salary_max: Optional[float] = None,
    job_type: Optional[str] = None,
    trust_source: Optional[str] = None,
    posting_age: Optional[str] = None,
    salary_interval: Optional[str] = None,
    remote_state: str = "all",
    applied_state: str = "all",
    review_queue: Optional[str] = None,
    relevant_only: bool = False,
    include_flagged: bool = True,
    saved_only: bool = False,
    hidden_only: bool = False,
    viewed_state: str = "all",
    sort_dir: str = "desc",
):
    """List jobs with pagination (offset/limit), sort, and optional filters."""
    return svc.list_jobs(
        user_id=user_id,
        limit=limit,
        offset=offset,
        sort=sort,
        board=board,
        province=province,
        location_query=location_query,
        radius_km=radius_km,
        location_lat=location_lat,
        location_lng=location_lng,
        keywords=keywords,
        company=company,
        date_from=date_from,
        date_to=date_to,
        salary_min=salary_min,
        salary_max=salary_max,
        job_type=job_type,
        trust_source=trust_source,
        posting_age=posting_age,
        salary_interval=salary_interval,
        remote_state=remote_state,
        applied_state=applied_state,
        review_queue=review_queue,
        relevant_only=relevant_only,
        include_flagged=include_flagged,
        saved_only=saved_only,
        hidden_only=hidden_only,
        viewed_state=viewed_state,
        sort_dir=sort_dir,
    )


@router.get("/queue-counts", response_model=QueueCounts)
def queue_counts(
    user_id: int = Depends(current_user_id),
    board: Optional[str] = None,
    province: Optional[str] = None,
    location_query: Optional[str] = None,
    radius_km: Optional[int] = None,
    location_lat: Optional[float] = None,
    location_lng: Optional[float] = None,
    keywords: Optional[str] = None,
    company: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    salary_min: Optional[float] = None,
    salary_max: Optional[float] = None,
    job_type: Optional[str] = None,
    trust_source: Optional[str] = None,
    posting_age: Optional[str] = None,
    salary_interval: Optional[str] = None,
    remote_state: str = "all",
    applied_state: str = "all",
    relevant_only: bool = False,
    include_flagged: bool = True,
    saved_only: bool = False,
    hidden_only: bool = False,
    viewed_state: str = "all",
):
    """Return review queue counts under the current non-queue filters."""
    return svc.get_queue_counts(
        user_id=user_id,
        board=board,
        province=province,
        location_query=location_query,
        radius_km=radius_km,
        location_lat=location_lat,
        location_lng=location_lng,
        keywords=keywords,
        company=company,
        date_from=date_from,
        date_to=date_to,
        salary_min=salary_min,
        salary_max=salary_max,
        job_type=job_type,
        trust_source=trust_source,
        posting_age=posting_age,
        salary_interval=salary_interval,
        remote_state=remote_state,
        applied_state=applied_state,
        relevant_only=relevant_only,
        include_flagged=include_flagged,
        saved_only=saved_only,
        hidden_only=hidden_only,
        viewed_state=viewed_state,
    )


@router.post("/bulk", response_model=BulkJobActionResult)
def bulk_action(body: BulkJobActionRequest, user_id: int = Depends(current_user_id)):
    """Apply a bulk action to selected jobs."""
    try:
        return svc.bulk_update_jobs(body.job_ids, body.action, user_id=user_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.post("/purge", response_model=JobPurgeResult)
def purge_jobs(body: JobPurgeRequest, user_id: int = Depends(current_user_id)):
    """Delete stale jobs from the shared catalogue."""
    try:
        return svc.purge_jobs(
            older_than_days=body.older_than_days,
            keep_tracked=body.keep_tracked,
            user_id=user_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


_404 = {404: {"description": "Job not found"}}


@router.get("/{job_id}", response_model=JobDetail, responses=_404)
def get_job(job_id: int, user_id: int = Depends(current_user_id)):
    """Return full detail for a single job."""
    job = svc.get_job(job_id, user_id=user_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found.")
    return job


@router.post("/{job_id}/hide", response_model=ActionResult, responses=_404)
def hide_job(job_id: int, user_id: int = Depends(current_user_id)):
    """Mark a job inactive (hidden from feed)."""
    ok = svc.hide_job(job_id, user_id=user_id)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found.")
    return ActionResult(ok=True)


@router.post("/{job_id}/save", response_model=ActionResult, responses=_404)
def save_job(job_id: int, user_id: int = Depends(current_user_id)):
    """Bookmark a job for later review."""
    ok = svc.save_job(job_id, user_id=user_id)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found.")
    return ActionResult(ok=True)


@router.delete("/{job_id}/save", response_model=ActionResult, responses=_404)
def unsave_job(job_id: int, user_id: int = Depends(current_user_id)):
    """Remove a bookmark from a job."""
    ok = svc.unsave_job(job_id, user_id=user_id)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found.")
    return ActionResult(ok=True)


@router.post("/{job_id}/view", response_model=ActionResult, responses=_404)
def view_job(job_id: int, user_id: int = Depends(current_user_id)):
    """Mark a job as viewed in the feed."""
    ok = svc.view_job(job_id, user_id=user_id)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found.")
    return ActionResult(ok=True)


@router.get("/{job_id}/notes", response_model=NotesResult, responses=_404)
def get_notes(job_id: int, user_id: int = Depends(current_user_id)):
    """Return personal notes for a job."""
    result = svc.get_notes(job_id, user_id=user_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found.")
    return result


@router.patch("/{job_id}/notes", response_model=NotesResult, responses=_404)
def save_notes(job_id: int, body: NotesRequest, user_id: int = Depends(current_user_id)):
    """Save personal notes for a job."""
    result = svc.save_notes(job_id, body.notes, user_id=user_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found.")
    return result


@router.get("/{job_id}/company-notes", response_model=CompanyNotesResult, responses=_404)
def get_company_notes(job_id: int, user_id: int = Depends(current_user_id)):
    """Return personal notes for the company associated with a job."""
    result = svc.get_company_notes_for_job(job_id, user_id=user_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found.")
    return result


@router.patch("/{job_id}/company-notes", response_model=CompanyNotesResult, responses=_404)
def save_company_notes(job_id: int, body: NotesRequest, user_id: int = Depends(current_user_id)):
    """Save personal notes for the company associated with a job."""
    result = svc.save_company_notes_for_job(job_id, body.notes, user_id=user_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found.")
    return result


@router.get("/{job_id}/timeline", response_model=list[TimelineEvent], responses=_404)
def get_timeline(job_id: int, user_id: int = Depends(current_user_id)):
    """Return chronological event timeline for a job."""
    events = svc.get_job_timeline_events(job_id, user_id=user_id)
    if events is None:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found.")
    return events


@router.post("/{job_id}/relevance-score", response_model=RelevanceScoreResult, responses=_404)
def rescore_relevance(job_id: int, user_id: int = Depends(current_user_id)):
    """Re-run relevance scoring for a single job and persist the result."""
    result = svc.rescore_relevance(job_id, user_id=user_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found.")
    return result
