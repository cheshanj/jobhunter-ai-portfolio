"""
services/jobs.py — job listing, detail, save/hide, and stats operations.

Sits between CLI/API callers and db/database.py so that routes never
touch raw SQL directly.
"""
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from db.database import db_connection
from db.repositories.jobs import (
    get_company_notes,
    get_db_stats,
    get_job_by_id,
    get_job_timeline,
    get_recent_jobs,
    mark_job_viewed,
    purge_jobs as db_purge_jobs,
    update_relevance_score,
    upsert_company_notes,
    upsert_job_user_state,
)
from db.repositories.ml_training import record_job_action_training_event
from db.repositories.settings import record_audit_event

logger = logging.getLogger(__name__)


def list_jobs(
    user_id: int = 1,
    limit: int = 50,
    offset: int = 0,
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
    sort: str = "scraped_at",
    sort_dir: str = "desc",
) -> dict:
    """Return a page of jobs with total count and optional filters applied."""
    relevance_filter = "relevant" if relevant_only else None
    with db_connection() as conn:
        jobs, total = get_recent_jobs(
            conn,
            user_id=user_id,
            limit=limit,
            offset=offset,
            board=board,
            province=province,
            location_query=location_query,
            radius_km=radius_km,
            location_lat=location_lat,
            location_lng=location_lng,
            relevance_filter=relevance_filter,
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
            saved_only=saved_only,
            hidden_only=hidden_only,
            viewed_state=viewed_state,
            include_flagged=include_flagged,
            sort=sort,
            sort_dir=sort_dir,
        )
    if not include_flagged:
        jobs = [j for j in jobs if not j.get("scam_flag")]
    return {"items": jobs, "total": total, "limit": limit, "offset": offset}


def get_queue_counts(
    user_id: int = 1,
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
) -> dict[str, int]:
    """Return review queue counts under the current non-queue filters."""
    counts: dict[str, int] = {}
    relevance_filter = "relevant" if relevant_only else None
    with db_connection() as conn:
        for queue in ("new", "good_fit", "needs_scam_review", "ready_to_apply"):
            _, total = get_recent_jobs(
                conn,
                user_id=user_id,
                limit=1,
                offset=0,
                board=board,
                province=province,
                location_query=location_query,
                radius_km=radius_km,
                location_lat=location_lat,
                location_lng=location_lng,
                relevance_filter=relevance_filter,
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
                review_queue=queue,
                saved_only=saved_only,
                hidden_only=hidden_only,
                viewed_state=viewed_state,
                include_flagged=include_flagged,
            )
            counts[queue] = total
    return counts


def get_job(job_id: int, user_id: int = 1) -> Optional[dict]:
    """Return a single job by ID, or None if not found."""
    with db_connection() as conn:
        return get_job_by_id(conn, job_id, user_id=user_id)


def get_stats(user_id: int = 1) -> dict:
    """Return summary statistics about the jobs database."""
    with db_connection() as conn:
        stats = get_db_stats(conn, user_id=user_id)
    # sqlite3.Row board entries — convert to plain dicts for serialization
    stats["boards"] = [dict(row) for row in stats.get("boards", [])]
    return stats


def hide_job(job_id: int, user_id: int = 1) -> bool:
    """Mark a job hidden for this user. Returns True on success."""
    with db_connection() as conn:
        ok = upsert_job_user_state(conn, user_id, job_id, is_hidden=1)
        if ok:
            record_job_action_training_event(conn, user_id=user_id, job_id=job_id, action="hide")
    if not ok:
        logger.warning("hide_job: job_id %d not found", job_id)
    return ok


def save_job(job_id: int, user_id: int = 1) -> bool:
    """Bookmark a job for later review. Returns True on success."""
    with db_connection() as conn:
        ok = upsert_job_user_state(conn, user_id, job_id, is_bookmarked=1)
        if ok:
            record_job_action_training_event(conn, user_id=user_id, job_id=job_id, action="save")
    if not ok:
        logger.warning("save_job: job_id %d not found", job_id)
    return ok


def unsave_job(job_id: int, user_id: int = 1) -> bool:
    """Remove a bookmark from a job. Returns True on success."""
    with db_connection() as conn:
        ok = upsert_job_user_state(conn, user_id, job_id, is_bookmarked=0)
    if not ok:
        logger.warning("unsave_job: job_id %d not found", job_id)
    return ok


def view_job(job_id: int, user_id: int = 1) -> bool:
    """Record that a job was opened in the web feed."""
    with db_connection() as conn:
        ok = mark_job_viewed(conn, user_id, job_id)
        if ok:
            record_job_action_training_event(conn, user_id=user_id, job_id=job_id, action="mark_viewed")
    if not ok:
        logger.warning("view_job: job_id %d not found", job_id)
    return ok


def get_notes(job_id: int, user_id: int = 1) -> dict | None:
    """Return per-user notes for a job, or None if job not found."""
    with db_connection() as conn:
        job = get_job_by_id(conn, job_id, user_id=user_id)
        if job is None:
            return None
    return {"job_id": job_id, "notes": job.get("notes")}


def save_notes(job_id: int, notes: str, user_id: int = 1) -> dict | None:
    """Save per-user notes for a job. Returns None if job not found."""
    with db_connection() as conn:
        ok = upsert_job_user_state(conn, user_id, job_id, notes=notes)
    if not ok:
        return None
    return {"job_id": job_id, "notes": notes}


def get_company_notes_for_job(job_id: int, user_id: int = 1) -> dict | None:
    """Return per-user company notes keyed from a job's company. Returns None if job not found."""
    with db_connection() as conn:
        job = get_job_by_id(conn, job_id)
        if job is None:
            return None
        company = job.get("company")
        notes = get_company_notes(conn, user_id, company) if company else None
    return {"company": company, "notes": notes}


def save_company_notes_for_job(job_id: int, notes: str, user_id: int = 1) -> dict | None:
    """Save per-user company notes for the company of a job. Returns None if job not found."""
    with db_connection() as conn:
        job = get_job_by_id(conn, job_id)
        if job is None:
            return None
        company = job.get("company")
        if company:
            upsert_company_notes(conn, user_id, company, notes)
    return {"company": company, "notes": notes}


def get_job_timeline_events(job_id: int, user_id: int = 1) -> list[dict] | None:
    """Return chronological timeline events for a job. Returns None if job not found."""
    with db_connection() as conn:
        job = get_job_by_id(conn, job_id)
        if job is None:
            return None
        return get_job_timeline(conn, user_id, job_id)


def rescore_relevance(job_id: int, user_id: int = 1) -> dict | None:
    """Re-run relevance scoring for a job and save the result. Returns None if not found."""
    from relevance.scorer import score_relevance
    with db_connection() as conn:
        job = get_job_by_id(conn, job_id)
        if job is None:
            return None
        result = score_relevance(job)
        flag = 1 if result["relevant"] else 0
        update_relevance_score(conn, job_id, result["score"], flag, result.get("reason"))
        record_audit_event(
            conn,
            user_id=user_id,
            event_type="relevance_rescored",
            entity_type="raw_jobs",
            entity_id=str(job_id),
            summary="Relevance score refreshed",
            metadata={
                "score": result["score"],
                "relevant": bool(result["relevant"]),
                "reason": result.get("reason"),
                "layer": result.get("layer"),
            },
        )
    return {
        "job_id": job_id,
        "relevance_score": result["score"],
        "relevance_flag": flag,
        "relevance_reason": result.get("reason"),
        "layer": result.get("layer"),
    }


def bulk_update_jobs(job_ids: list[int], action: str, user_id: int = 1) -> dict:
    """Apply a bulk job action for the current user."""
    valid = {"save", "unsave", "hide", "mark_viewed", "score", "apply"}
    if action not in valid:
        raise ValueError(f"Invalid bulk action '{action}'. Use one of: {', '.join(sorted(valid))}")
    unique_ids = list(dict.fromkeys(int(j) for j in job_ids if int(j) > 0))
    updated = 0
    failed: list[int] = []
    if action == "score":
        from scam.pipeline import score_one

        with db_connection() as conn:
            for job_id in unique_ids:
                try:
                    if score_one(conn, job_id, verbose=False):
                        updated += 1
                    else:
                        failed.append(job_id)
                except Exception:
                    logger.exception("bulk score failed for job_id=%d", job_id)
                    failed.append(job_id)
        return {"ok": len(failed) == 0, "updated": updated, "failed": failed}

    if action == "apply":
        from db.repositories.applications import JobNotFoundError, mark_applied

        with db_connection() as conn:
            for job_id in unique_ids:
                try:
                    mark_applied(conn, job_id, user_id)
                    record_job_action_training_event(conn, user_id=user_id, job_id=job_id, action="apply")
                    updated += 1
                except JobNotFoundError:
                    failed.append(job_id)
                except Exception:
                    logger.exception("bulk apply failed for job_id=%d", job_id)
                    failed.append(job_id)
        return {"ok": len(failed) == 0, "updated": updated, "failed": failed}

    with db_connection() as conn:
        for job_id in unique_ids:
            if action == "save":
                ok = upsert_job_user_state(conn, user_id, job_id, is_bookmarked=1)
            elif action == "unsave":
                ok = upsert_job_user_state(conn, user_id, job_id, is_bookmarked=0)
            elif action == "hide":
                ok = upsert_job_user_state(conn, user_id, job_id, is_hidden=1)
            else:
                ok = mark_job_viewed(conn, user_id, job_id)
            if ok:
                record_job_action_training_event(conn, user_id=user_id, job_id=job_id, action=action)
                updated += 1
            else:
                failed.append(job_id)
    return {"ok": len(failed) == 0, "updated": updated, "failed": failed}


def purge_jobs(
    older_than_days: Optional[int] = None,
    keep_tracked: bool = True,
    user_id: int = 1,
) -> dict:
    """
    Delete jobs from the shared catalogue.

    `older_than_days` keeps jobs scraped within that many days; None clears the
    whole catalogue. Jobs with application, tailoring, or cover-letter history
    are preserved unless `keep_tracked` is False.
    """
    if older_than_days is not None and older_than_days < 0:
        raise ValueError("older_than_days cannot be negative.")

    cutoff = None
    if older_than_days is not None:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=older_than_days)).isoformat()

    with db_connection() as conn:
        result = db_purge_jobs(conn, older_than=cutoff, keep_tracked=keep_tracked)
        record_audit_event(
            conn,
            user_id=user_id,
            event_type="jobs.purge",
            entity_type="raw_jobs",
            summary=f"Deleted {result['deleted']} job(s) from the shared catalogue.",
            metadata={
                "older_than_days": older_than_days,
                "keep_tracked": keep_tracked,
                **result,
            },
        )
    logger.info(
        "Purged %d jobs (older_than_days=%s, keep_tracked=%s, remaining=%d)",
        result["deleted"], older_than_days, keep_tracked, result["remaining"],
    )
    return result
