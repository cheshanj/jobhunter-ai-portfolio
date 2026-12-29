"""Rank clean jobs against the active resume."""

from resume.matcher import analyze_gap


def _job_text(job: dict) -> str:
    """Build the text used for resume/job comparison."""
    return " ".join(
        str(value)
        for value in [job.get("title"), job.get("company"), job.get("description")]
        if value
    )


def _phrase_coverage(result: dict) -> float:
    """Return matched duty phrase coverage."""
    total = len(result["job_phrases"])
    if total == 0:
        return 0.0
    return round(len(result["matched_phrases"]) / total, 3)


def _fit_score(result: dict) -> float:
    """Blend keyword and duty phrase coverage into one ranking score."""
    if "fit_score" in result:
        return float(result["fit_score"])
    phrase_score = _phrase_coverage(result)
    keyword_score = result["coverage"]
    if result["job_phrases"]:
        return round((keyword_score * 0.65) + (phrase_score * 0.35), 3)
    return keyword_score


def _decision(score: float, missing_phrases: list[str]) -> str:
    """Convert a fit score into a practical next action."""
    if score >= 0.55 and len(missing_phrases) <= 6:
        return "apply"
    if score >= 0.28:
        return "tailor"
    return "skip"


def rank_job(resume_text: str, job: dict) -> dict:
    """Rank one job against the active resume."""
    gap = analyze_gap(resume_text, _job_text(job))
    score = _fit_score(gap)
    return {
        "job_id": job.get("id"),
        "title": job.get("title") or "",
        "company": job.get("company") or "",
        "location": job.get("location") or "",
        "source_board": job.get("source_board") or "",
        "fit_score": score,
        "keyword_coverage": gap["coverage"],
        "phrase_coverage": _phrase_coverage(gap),
        "semantic_score": gap.get("semantic_score", 0.0),
        "semantic_layer": gap.get("semantic_layer", "unknown"),
        "decision": _decision(score, gap["missing_phrases"]),
        "matched": gap["matched"][:8],
        "missing": gap["missing"][:8],
        "matched_phrases": gap["matched_phrases"][:5],
        "missing_phrases": gap["missing_phrases"][:5],
    }


def rank_jobs(resume_text: str, jobs: list[dict], limit: int = 20) -> list[dict]:
    """Rank jobs by fit score, best first."""
    ranked = [rank_job(resume_text, job) for job in jobs]
    ranked.sort(key=lambda item: item["fit_score"], reverse=True)
    return ranked[:limit]
