"""
resume/gap_report.py — Rich-formatted gap report display and persistence.

Thresholds:
  >= 0.70  → GOOD FIT    (green)
  0.40–0.69 → PARTIAL FIT (yellow)
  < 0.40   → WEAK FIT    (red)
"""
import json
import logging
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from candidate_profile.fields import normalize_skills

console = Console()
logger = logging.getLogger(__name__)

_GAP_REPORT_DIR = Path("outputs/gap_reports")

_GOOD_THRESHOLD    = 0.70
_PARTIAL_THRESHOLD = 0.40


def _fit_label(score: float) -> tuple[str, str]:
    """Return (label, rich_style) for a match score."""
    if score >= _GOOD_THRESHOLD:
        return "GOOD FIT", "green bold"
    if score >= _PARTIAL_THRESHOLD:
        return "PARTIAL FIT", "yellow bold"
    return "WEAK FIT", "red bold"


def display_gap_report(gap: dict, profile_skills: list[dict] | None = None) -> None:
    """
    Render a structured gap report panel using Rich.

    gap:            dict returned by analyze_gap (must contain matched_keywords,
                    missing_keywords, match_score, suggestions).
    profile_skills: optional list of {skill, years, level} from the user profile,
                    used to flag skills that are listed but not quantified.
    """
    match_score      = gap.get("match_score", gap.get("coverage", 0.0))
    matched_keywords = gap.get("matched_keywords", gap.get("matched", []))
    missing_keywords = gap.get("missing_keywords", gap.get("missing", []))
    suggestions      = list(gap.get("suggestions", []))

    fit_label, fit_style = _fit_label(match_score)

    # Extra suggestions: skills present but have no years_experience
    if profile_skills:
        matched_lower = {k.lower() for k in matched_keywords}
        unquantified = [
            s for s in normalize_skills(profile_skills)
            if not s.get("years") and s["skill"].lower() in matched_lower
        ]
        for s in unquantified[:3]:
            suggestions.append(
                f"Consider adding years of experience for {s['skill']} — listed but not quantified"
            )

    # Build panel content
    content = Text()

    # Matched
    content.append(f"✅ MATCHED ({len(matched_keywords)} keywords)", style="green bold")
    content.append("\n")
    if matched_keywords:
        content.append("   " + ", ".join(matched_keywords[:15]))
        if len(matched_keywords) > 15:
            content.append(f"  … +{len(matched_keywords) - 15} more", style="dim")
    else:
        content.append("   (none)", style="dim")
    content.append("\n\n")

    # Missing
    content.append(f"❌ MISSING ({len(missing_keywords)} keywords)", style="red bold")
    content.append("\n")
    if missing_keywords:
        content.append("   " + ", ".join(missing_keywords[:15]))
        if len(missing_keywords) > 15:
            content.append(f"  … +{len(missing_keywords) - 15} more", style="dim")
    else:
        content.append("   (none — great coverage!)", style="dim")
    content.append("\n\n")

    # Suggestions
    if suggestions:
        content.append("\U0001f4a1 SUGGESTIONS", style="cyan bold")
        content.append("\n")
        for tip in suggestions[:8]:
            content.append(f"   → {tip}\n", style="dim")
        content.append("\n")

    # Score line
    score_pct = f"{match_score * 100:.0f}%"
    content.append(f"\U0001f4ca Match score: {score_pct} — ", style="bold")
    content.append(fit_label, style=fit_style)

    console.print(Panel(content, title="[bold]Gap Analysis[/bold]", expand=False))

    if match_score < _PARTIAL_THRESHOLD:
        console.print(
            "[red]Low match — tailoring will have limited effect. "
            "Consider skipping this application.[/red]"
        )


def save_gap_report(gap: dict, job_id: int, user_id: int = 1) -> Path:
    """
    Persist the gap report JSON to outputs/gap_reports/<job_id>_gap.json.

    Returns the output file path.
    The caller is responsible for including this data in the tailored_resumes row.
    """
    _GAP_REPORT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = _GAP_REPORT_DIR / f"{job_id}_gap.json"

    payload = {
        "job_id":           job_id,
        "user_id":          user_id,
        "match_score":      gap.get("match_score", gap.get("coverage", 0.0)),
        "matched_keywords": gap.get("matched_keywords", gap.get("matched", [])),
        "missing_keywords": gap.get("missing_keywords", gap.get("missing", [])),
        "suggestions":      gap.get("suggestions", []),
    }

    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info("Gap report saved to %s", out_path)
    return out_path
