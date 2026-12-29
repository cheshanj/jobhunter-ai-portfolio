"""
services/scam.py — scam detection operations.

Wraps scam/pipeline.py and db/database.py so CLI/API callers do not
need to manage connections or know pipeline internals.
"""
import logging
from datetime import datetime, timezone
from typing import Optional

from db.database import db_connection
from db.repositories.jobs import (
    get_unscored_jobs,
    get_job_with_override_reviewer,
    get_scam_list,
    get_scam_stats,
    override_scam_verdict,
    reset_scam_fields,
)
from db.repositories.settings import record_audit_event
from scam.pipeline import score_job, score_one, score_all_unscored, force_llm_score_job

logger = logging.getLogger(__name__)


def score_one_job(job_id: int, force_llm: bool = False, user_id: int | None = None) -> Optional[dict]:
    """Score a single job by ID and persist the result. Returns the scoring result or None."""
    with db_connection() as conn:
        result = score_one(conn, job_id, verbose=False, force_llm=force_llm)
        if result:
            record_audit_event(
                conn,
                user_id=user_id,
                event_type="scam_score_one",
                entity_type="raw_jobs",
                entity_id=str(job_id),
                summary="Scam score refreshed",
                metadata={"force_llm": force_llm, **result},
            )
        return result


def score_all(batch_size: int = 100) -> dict:
    """Score every unscored job in the DB. Returns {total, flagged, clean, failed}."""
    from api.tasks import update_current_task_progress

    def progress(current: int, total: int) -> None:
        update_current_task_progress(current, total, f"Scored {current} of {total}")

    with db_connection() as conn:
        return score_all_unscored(
            conn,
            batch_size=batch_size,
            verbose=False,
            progress_callback=progress,
        )


def score_selected(job_ids: list[int], force_llm: bool = False, user_id: int | None = None) -> dict:
    """Score a selected set of jobs. Returns {total, flagged, clean, failed}."""
    unique_ids = list(dict.fromkeys(int(job_id) for job_id in job_ids if int(job_id) > 0))
    total = flagged = clean = failed = 0
    with db_connection() as conn:
        for job_id in unique_ids:
            try:
                result = score_one(conn, job_id, verbose=False, force_llm=force_llm)
            except Exception:
                logger.exception("score_selected failed for job_id=%d", job_id)
                result = None
            if not result:
                failed += 1
                continue
            total += 1
            if result.get("scam_flag"):
                flagged += 1
            else:
                clean += 1
        record_audit_event(
            conn,
            user_id=user_id,
            event_type="scam_selected_scored",
            entity_type="raw_jobs",
            summary=f"Scored {total} selected jobs",
            metadata={
                "job_ids": unique_ids,
                "force_llm": force_llm,
                "total": total,
                "flagged": flagged,
                "clean": clean,
                "failed": failed,
            },
        )
    return {"total": total, "flagged": flagged, "clean": clean, "failed": failed}


def get_flagged(
    limit: int = 50,
    min_score: Optional[float] = None,
    province: Optional[str] = None,
    reason: Optional[str] = None,
) -> list[dict]:
    """Return flagged (or all scored) jobs ordered by scam score descending."""
    with db_connection() as conn:
        return get_scam_list(
            conn,
            flagged=True,
            limit=limit,
            min_score=min_score,
            province=province,
            reason=reason,
        )


def get_all_scored(
    limit: int = 50,
    min_score: Optional[float] = None,
    province: Optional[str] = None,
) -> list[dict]:
    """Return all scored jobs (flagged or clean) ordered by score descending."""
    with db_connection() as conn:
        return get_scam_list(conn, flagged=False, limit=limit, min_score=min_score, province=province)


def get_unscored(limit: int = 200) -> list[dict]:
    """Return jobs that have not been scored yet."""
    with db_connection() as conn:
        return get_unscored_jobs(conn, limit=max(1, min(limit, 500)))


def stats() -> dict:
    """Return scam detection summary: total, scored, flagged, by_layer."""
    with db_connection() as conn:
        return get_scam_stats(conn)


def explain(job_id: int) -> Optional[dict]:
    """
    Return a per-layer explanation for a job's scam verdict.

    Fetches the stored result from the DB; if the job hasn't been scored yet,
    runs the pipeline now (without persisting) to produce an explanation.
    """
    with db_connection() as conn:
        job = get_job_with_override_reviewer(conn, job_id)
    if not job:
        logger.warning("explain: job_id %d not found", job_id)
        return None
    result = {
        "job_id":      job_id,
        "title":       job.get("title"),
        "company":     job.get("company"),
        "scam_score":  job.get("scam_score"),
        "scam_flag":   job.get("scam_flag"),
        "scam_reason": job.get("scam_reason"),
        "scam_layer":  job.get("scam_layer"),
        "override_at": job.get("override_at"),
        "override_user_id": job.get("override_user_id"),
        "override_reviewer": job.get("override_reviewer"),
        "prior_scam_score": job.get("prior_scam_score"),
        "prior_scam_flag": job.get("prior_scam_flag"),
        "prior_scam_layer": job.get("prior_scam_layer"),
    }

    if job.get("scam_score") is None:
        # Not yet scored — run pipeline for explanation only (no DB write)
        fresh = score_job(job)
        result.update({
            "scam_score":  fresh["scam_score"],
            "scam_flag":   fresh["scam_flag"],
            "scam_reason": fresh["scam_reason"],
            "scam_layer":  fresh["scam_layer"],
            "live":        True,
        })
    else:
        result["live"] = False

    return result


def override(job_id: int, flag: bool, reason: str, reviewer_user_id: int | None = None) -> bool:
    """
    Manually override a job's scam verdict (user correction).

    Captures the prior verdict (score, flag, layer) before overwriting so the
    audit trail is preserved. Sets scam_layer='override'.
    Returns True on success.
    """
    if not reason or not reason.strip():
        raise ValueError("A non-empty reason is required for a scam override.")

    now = datetime.now(timezone.utc).isoformat()
    with db_connection() as conn:
        success, prior = override_scam_verdict(conn, job_id, flag, reason.strip(), reviewer_user_id, now)
        if not success:
            logger.warning("override: job_id %d not found", job_id)
            return False
        record_audit_event(
            conn,
            user_id=reviewer_user_id,
            event_type="scam_override",
            entity_type="raw_jobs",
            entity_id=str(job_id),
            summary=reason.strip(),
            metadata={
                "flag": bool(flag),
                "prior_scam_score": prior["scam_score"],
                "prior_scam_flag": prior["scam_flag"],
                "prior_scam_layer": prior["scam_layer"],
            },
        )
    return True


def queue_for_rescore(job_id: int, user_id: int | None = None) -> bool:
    """
    Reset a job's scam fields so it re-enters the scoring pipeline on the next run.
    Returns True on success.
    """
    with db_connection() as conn:
        success = reset_scam_fields(conn, job_id)
        if success:
            record_audit_event(
                conn,
                user_id=user_id,
                event_type="scam_queued_rescore",
                entity_type="raw_jobs",
                entity_id=str(job_id),
                summary="Queued job for scam re-score",
            )
    if not success:
        logger.warning("queue_for_rescore: job_id %d not found", job_id)
        return False
    return True


def list_action_audit(user_id: int, limit: int = 50) -> list[dict]:
    """Return recent scam/relevance audit events for the inspector."""
    relevant = {
        "scam_override",
        "scam_selected_scored",
        "scam_score_one",
        "scam_queued_rescore",
        "relevance_rescored",
    }
    with db_connection() as conn:
        rows = conn.execute(
            """SELECT id, user_id, event_type, entity_type, entity_id, summary, metadata, created_at
               FROM audit_events
               WHERE (user_id = ? OR user_id IS NULL)
               ORDER BY id DESC
               LIMIT ?""",
            (user_id, max(1, min(limit * 3, 300))),
        ).fetchall()
    return [dict(row) for row in rows if row["event_type"] in relevant][:limit]
