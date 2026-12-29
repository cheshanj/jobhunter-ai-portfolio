"""api/routers/scam.py — scam scoring, explanation, and override routes."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

import services.scam as svc
from api.deps import current_user_id, require_admin
from api.tasks import submit_task
from api.models import (
    ActionResult,
    AuditEvent,
    ExplainResult,
    OverrideRequest,
    ScamBatchResult,
    ScamJobSummary,
    ScamResult,
    ScamSelectedRequest,
    ScamStats,
    TaskRecord,
)

router = APIRouter(prefix="/scam", tags=["scam"])


@router.get("/stats", response_model=ScamStats)
def get_stats(user_id: int = Depends(current_user_id)):
    """Return scam detection summary statistics."""
    return svc.stats()


@router.get("/flagged", response_model=list[ScamJobSummary])
def get_flagged(
    user_id: int = Depends(current_user_id),
    limit: int = 50,
    min_score: Optional[float] = None,
    province: Optional[str] = None,
    reason: Optional[str] = None,
):
    """Return jobs that have been flagged as scams."""
    return svc.get_flagged(limit=limit, min_score=min_score, province=province, reason=reason)


@router.get("/scored", response_model=list[ScamJobSummary])
def get_all_scored(
    user_id: int = Depends(current_user_id),
    limit: int = 50,
    min_score: Optional[float] = None,
    province: Optional[str] = None,
):
    """Return all scored jobs (flagged and clean) ordered by score descending."""
    return svc.get_all_scored(limit=limit, min_score=min_score, province=province)


@router.get("/unscored", response_model=list[ScamJobSummary])
def get_unscored(user_id: int = Depends(current_user_id), limit: int = 200):
    """Return jobs that have not been scam-scored yet."""
    return svc.get_unscored(limit=limit)


@router.get("/audit", response_model=list[AuditEvent])
def audit(limit: int = 50, user_id: int = Depends(current_user_id)):
    """Return recent scam/relevance action audit events."""
    return svc.list_action_audit(user_id, max(1, min(limit, 100)))


@router.post("/score-all", response_model=ScamBatchResult | TaskRecord)
def score_all(batch_size: int = 100, background: bool = False, user_id: int = Depends(current_user_id)):
    """Score every unscored job in the database for authenticated local users."""
    if background:
        return submit_task("score", "score-all", svc.score_all, batch_size, owner_user_id=user_id)
    return svc.score_all(batch_size=batch_size)


@router.post("/score-selected", response_model=ScamBatchResult)
def score_selected(body: ScamSelectedRequest, user_id: int = Depends(current_user_id)):
    """Score selected jobs from the Scam Inspector."""
    if body.force_llm and body.confirm != "FORCE LLM":
        raise HTTPException(status_code=422, detail='Type "FORCE LLM" to confirm batch LLM review.')
    return svc.score_selected(body.job_ids, force_llm=body.force_llm, user_id=user_id)


@router.post("/{job_id}/score", response_model=ScamResult)
def score_one(job_id: int, force_llm: bool = False, user_id: int = Depends(current_user_id)):
    """Score a single job by ID and persist the result."""
    result = svc.score_one_job(job_id, force_llm=force_llm, user_id=user_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found or scoring failed.")
    return result


@router.get("/{job_id}/explain", response_model=ExplainResult)
def explain(job_id: int, user_id: int = Depends(current_user_id)):
    """Return a per-layer explanation of a job's scam verdict."""
    result = svc.explain(job_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found.")
    return result


@router.post("/{job_id}/override", response_model=ActionResult)
def override(job_id: int, body: OverrideRequest, admin: dict = Depends(require_admin)):
    """Manually override a job's scam verdict. Admin only."""
    try:
        ok = svc.override(job_id, flag=body.flag, reason=body.reason, reviewer_user_id=int(admin["id"]))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if not ok:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found.")
    return ActionResult(ok=True)


@router.post("/{job_id}/queue", response_model=ActionResult)
def queue_for_rescore(job_id: int, user_id: int = Depends(current_user_id)):
    """Reset scam fields so this job is re-scored on the next batch run."""
    ok = svc.queue_for_rescore(job_id, user_id=user_id)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found.")
    return ActionResult(ok=True)
