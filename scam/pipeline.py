"""
scam/pipeline.py — orchestrates all 3 scam detection layers

Flow:
  1. Rule filter  → if score >= 0.6: flag immediately
  2. ML scorer    → if score >= 0.7: flag
  3. LLM scorer   → only if borderline in both layers above
"""

import logging
from collections.abc import Callable

from .rule_filter import score_job as rule_score, needs_ml, needs_llm
from .ml_scorer   import score_job as ml_score,   is_available as ml_available
from .llm_scorer  import score_job as llm_score,  is_available as llm_available

logger = logging.getLogger(__name__)


def _merge_result(rule: dict, ml: dict | None, llm: dict | None) -> dict:
    """
    Combine layer results into a final verdict.
    The highest-confidence layer that fired wins.
    Reasons from all layers are combined.
    """
    all_reasons = list(rule["reasons"])

    # If LLM ran, it's the final word on score + flag
    if llm:
        final_score = llm["score"]
        final_flag  = llm["flag"]
        final_layer = "llm"
        if llm.get("reason"):
            all_reasons.append(llm["reason"])
        if llm.get("signals"):
            all_reasons.extend(llm["signals"])

    # If ML ran and flagged, use ML
    elif ml and ml["flag"]:
        final_score = ml["score"]
        final_flag  = True
        final_layer = "ml"

    # If ML ran but didn't flag, blend rule + ml scores
    elif ml:
        final_score = round((rule["score"] * 0.4) + (ml["score"] * 0.6), 3)
        final_flag  = final_score >= 0.6
        final_layer = "ml"

    # Rule only
    else:
        final_score = rule["score"]
        final_flag  = rule["flag"]
        final_layer = "rule"

    reason_text = " | ".join(all_reasons) if all_reasons else None

    return {
        "scam_score":  final_score,
        "scam_flag":   1 if final_flag else 0,
        "scam_reason": reason_text,
        "scam_layer":  final_layer,
    }


def _is_linkedin_missing_description_only(job: dict, result: dict) -> bool:
    """True when LinkedIn did not provide text and no stronger signal fired."""
    if (job.get("source_board") or "").lower() != "linkedin":
        return False
    if job.get("description_len") or job.get("description"):
        return False
    return result.get("scam_reason") == "Missing LinkedIn description"


def score_job(job: dict) -> dict:
    """
    Run a single job through the full scam detection pipeline.

    Returns dict with keys:
        scam_score, scam_flag, scam_reason, scam_layer
    """
    # ── Layer 1: Rules ──
    rule_result = rule_score(job)

    if not needs_ml(rule_result):
        logger.debug(f"Job {job.get('id')} flagged by rules (score={rule_result['score']})")
        return _merge_result(rule_result, None, None)

    # ── Layer 2: ML ──
    ml_result = None
    if ml_available():
        ml_result = ml_score(job)
        if ml_result and ml_result["flag"]:
            logger.debug(f"Job {job.get('id')} flagged by ML (score={ml_result['score']})")
            return _merge_result(rule_result, ml_result, None)
    else:
        logger.debug("ML model not available — skipping to LLM check")

    # ── Layer 3: LLM ──
    llm_result = None
    if needs_llm(rule_result, ml_result) and llm_available():
        logger.debug(f"Job {job.get('id')} borderline — sending to LLM")
        llm_result = llm_score(job)

    result = _merge_result(rule_result, ml_result, llm_result)
    if _is_linkedin_missing_description_only(job, result):
        result["scam_score"] = min(result["scam_score"], 0.19)
        result["scam_flag"] = 0
    return result


def force_llm_score_job(job: dict) -> dict | None:
    """
    Force a single job through the LLM layer regardless of rule/ML thresholds.

    This is intended for manual re-checks from CLI/API surfaces, not batch use.
    Returns None if the LLM is unavailable or the API call fails.
    """
    if not llm_available():
        logger.warning("ANTHROPIC_API_KEY not set - cannot force LLM score")
        return None

    rule_result = rule_score(job)
    llm_result = llm_score(job)
    if llm_result is None:
        return None

    result = _merge_result(rule_result, None, llm_result)
    if _is_linkedin_missing_description_only(job, result):
        result["scam_score"] = min(result["scam_score"], 0.19)
        result["scam_flag"] = 0
    return result


def score_all_unscored(
    conn,
    batch_size: int = 100,
    verbose: bool = True,
    progress_callback: Callable[[int, int], None] | None = None,
) -> dict:
    """
    Score every job in the DB that hasn't been scored yet.
    Writes results directly back to raw_jobs.

    Returns stats dict.
    """
    stats = {"total": 0, "flagged": 0, "clean": 0, "failed": 0}
    total_jobs = conn.execute(
        "SELECT COUNT(*) FROM raw_jobs WHERE scam_score IS NULL"
    ).fetchone()[0]
    processed = 0
    if progress_callback:
        progress_callback(processed, total_jobs)

    while True:
        rows = conn.execute(
            """SELECT * FROM raw_jobs
               WHERE scam_score IS NULL
               ORDER BY scraped_at DESC
               LIMIT ?""",
            (batch_size,)
        ).fetchall()

        if not rows:
            break

        batch = [dict(r) for r in rows]

        for job in batch:
            try:
                result = score_job(job)
                conn.execute(
                    """UPDATE raw_jobs SET
                        scam_score  = :scam_score,
                        scam_flag   = :scam_flag,
                        scam_reason = :scam_reason,
                        scam_layer  = :scam_layer
                       WHERE id = :id""",
                    {**result, "id": job["id"]}
                )
                stats["total"]   += 1
                if result["scam_flag"]:
                    stats["flagged"] += 1
                else:
                    stats["clean"]   += 1

                if verbose:
                    flag_str = "FLAGGED" if result["scam_flag"] else "clean  "
                    score    = result["scam_score"]
                    layer    = result["scam_layer"]
                    title    = (job.get("title") or "")[:45]
                    print(f"  {flag_str} [{score:.2f}] [{layer:4}] {title}")

            except Exception as exc:
                stats["failed"] += 1
                logger.error(f"Pipeline failed for job {job.get('id')}: {exc}")
                # Write a sentinel so this job is never re-fetched by the
                # WHERE scam_score IS NULL query, which would cause an infinite loop.
                try:
                    conn.execute(
                        """UPDATE raw_jobs SET
                            scam_score  = -1.0,
                            scam_flag   = 0,
                            scam_reason = 'scoring_error',
                            scam_layer  = 'error'
                           WHERE id = ?""",
                        (job["id"],),
                    )
                except Exception:
                    pass
            finally:
                processed += 1
                conn.commit()
                if progress_callback:
                    progress_callback(processed, total_jobs)

    return stats


def score_one(conn, job_id: int, verbose: bool = True, force_llm: bool = False) -> dict | None:
    """Score a single job by ID and write result back to DB."""
    row = conn.execute(
        "SELECT * FROM raw_jobs WHERE id = ?", (job_id,)
    ).fetchone()

    if not row:
        logger.error(f"Job ID {job_id} not found")
        return None

    job    = dict(row)
    result = force_llm_score_job(job) if force_llm else score_job(job)
    if result is None:
        logger.error("Scoring returned no result for job ID %s", job_id)
        return None

    conn.execute(
        """UPDATE raw_jobs SET
            scam_score  = :scam_score,
            scam_flag   = :scam_flag,
            scam_reason = :scam_reason,
            scam_layer  = :scam_layer
           WHERE id = :id""",
        {**result, "id": job_id}
    )
    conn.commit()

    if verbose:
        flag_str = "FLAGGED" if result["scam_flag"] else "Clean"
        print(f"\n  {flag_str}")
        print(f"  Score : {result['scam_score']:.2f}")
        print(f"  Layer : {result['scam_layer']}")
        if force_llm:
            print("  Mode  : forced LLM re-score")
        if result["scam_reason"]:
            print(f"  Reason: {result['scam_reason']}\n")

    return result
