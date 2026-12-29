"""Draft-only resume tailoring suggestions and LLM-powered bullet rewriting."""
import json
import logging
import re

from config import get_settings, settings as _settings
from resume.matcher import analyze_gap, extract_keywords

logger = logging.getLogger(__name__)

# ── LLM config ────────────────────────────────────────────────────────────────

MODEL = _settings.claude_resume_model
MAX_TOKENS = _settings.resume_tailor_max_tokens
MIN_JOB_WORDS_FOR_LLM = _settings.resume_tailor_min_job_words
MAX_JOB_WORDS_FOR_LLM = _settings.resume_tailor_max_job_words
MAX_BULLETS_FOR_LLM = _settings.resume_tailor_max_bullets
MAX_BULLET_CHARS = _settings.resume_tailor_max_bullet_chars

SYSTEM_PROMPT = """\
You are a professional resume writer helping a job seeker tailor their resume bullets.

CRITICAL RULES — never break these:
1. You may ONLY reframe or reword content that already exists in the provided resume bullets.
2. Never add skills, experience, or achievements the user has not provided.
3. Never invent metrics, companies, tools, or responsibilities not present in the original.
4. If a job requirement is NOT supported by any existing bullet, do NOT try to cover it —
   flag it as a gap with change_type "gap_flagged" and explain why in "reasoning".

For each bullet you receive, return a JSON object with:
- "original":   the exact original bullet text
- "rewritten":  the reworded version (same facts, stronger language), or the original if unchanged
- "change_type": one of "reframed" | "strengthened" | "quantified" | "unchanged" | "gap_flagged"
- "reasoning":  one sentence explaining what changed and why, or why something was flagged

Respond with ONLY a valid JSON array — no markdown fences, no preamble, no explanation.\
"""

_client = None


def _get_client():
    """Return the Anthropic client, raising RuntimeError if API key is missing."""
    global _client
    if _client is not None:
        return _client

    api_key = get_settings().anthropic_api_key
    if not api_key:
        raise RuntimeError(
            "ANTHROPIC_API_KEY is not set. "
            "Add it to your .env file: ANTHROPIC_API_KEY=sk-ant-..."
        )

    try:
        from anthropic import Anthropic
        _client = Anthropic(api_key=api_key)
        return _client
    except ImportError as exc:
        raise RuntimeError(
            "anthropic package not installed. Run: pip install anthropic"
        ) from exc


def is_available() -> bool:
    """Return True if the API key is configured."""
    return bool(get_settings().anthropic_api_key)


def _truncate_words(value: str, max_words: int) -> str:
    """Return text capped to a word budget."""
    words = str(value or "").split()
    if len(words) <= max_words:
        return " ".join(words)
    return " ".join(words[:max_words]) + " ... [truncated]"


def _fallback_changes(bullets: list[str], reason: str) -> list[dict]:
    """Return review-required unchanged bullets when LLM generation is unsafe or unavailable."""
    return [
        {
            "original": str(bullet),
            "rewritten": str(bullet),
            "change_type": "unchanged",
            "reasoning": reason,
            "status": "skipped",
        }
        for bullet in bullets
    ]


def tailor_bullets(
    bullets: list[str],
    job_title: str,
    job_text: str,
) -> list[dict]:
    """
    Rewrite a list of resume bullets for a target job using the configured Claude Sonnet model.

    Only reframes or rewords existing content — never fabricates new experience.
    Gaps between bullets and job requirements are flagged, not filled.

    Args:
        bullets:   Existing resume bullet points from the user's profile.
        job_title: Target job title.
        job_text:  Full job description / requirements text.

    Returns:
        List of dicts: [{original, rewritten, change_type, reasoning}]

    Raises:
        RuntimeError: If ANTHROPIC_API_KEY is not set or anthropic is not installed.
    """
    if not bullets:
        return []
    if len((job_text or "").split()) < MIN_JOB_WORDS_FOR_LLM:
        return _fallback_changes(bullets, "Job description is too short for safe AI rewriting.")

    client = _get_client()
    bounded_bullets = [str(bullet)[:MAX_BULLET_CHARS] for bullet in bullets[:MAX_BULLETS_FOR_LLM]]
    bounded_job_text = _truncate_words(job_text, MAX_JOB_WORDS_FOR_LLM)

    user_message = (
        f"Target role: {job_title}\n\n"
        f"Job requirements (excerpt):\n{bounded_job_text.strip()}\n\n"
        f"Resume bullets to rewrite:\n"
        + "\n".join(f"- {b}" for b in bounded_bullets)
    )

    try:
        response = client.messages.create(
            model=get_settings().claude_resume_model,
            max_tokens=MAX_TOKENS,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message}],
        )
    except Exception as exc:
        logger.warning("tailor_bullets: LLM call failed for '%s': %s", job_title, exc)
        return _fallback_changes(bounded_bullets, "AI generation failed. Check API key, rate limits, or try again later.")

    raw = (response.content[0].text or "").strip() if getattr(response, "content", None) else ""

    # Strip markdown fences if the model wraps its response
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.strip()

    try:
        results = json.loads(raw)
    except json.JSONDecodeError:
        logger.warning("tailor_bullets: LLM returned malformed JSON for '%s'", job_title)
        return _fallback_changes(bounded_bullets, "AI generation returned malformed output. Try again later.")

    if not isinstance(results, list):
        return _fallback_changes(bounded_bullets, "AI generation returned the wrong output shape. Try again later.")

    # Validate and normalise each entry
    normalised = []
    valid_types = {"reframed", "strengthened", "quantified", "unchanged", "gap_flagged"}
    for item in results[:len(bounded_bullets)]:
        if not isinstance(item, dict):
            continue
        change_type = str(item.get("change_type", "unchanged"))
        if change_type not in valid_types:
            change_type = "unchanged"
        normalised.append({
            "original":    str(item.get("original", "")),
            "rewritten":   str(item.get("rewritten", item.get("original", ""))),
            "change_type": change_type,
            "reasoning":   str(item.get("reasoning", "")),
        })

    if len(normalised) < len(bounded_bullets):
        originals = {item["original"] for item in normalised}
        missing = [bullet for bullet in bounded_bullets if bullet not in originals]
        normalised.extend(_fallback_changes(missing, "AI generation was incomplete. Review before using."))

    logger.info("tailor_bullets: rewrote %d bullets for '%s'", len(normalised), job_title)
    return normalised


def _sentence_chunks(text: str) -> list[str]:
    """Split resume text into readable evidence chunks."""
    normalized = re.sub(r"\s+", " ", text or "").strip()
    return [
        chunk.strip(" -•")
        for chunk in re.split(r"(?<=[.!?])\s+|●|\n|\|", normalized)
        if chunk.strip(" -•")
    ]


_WEAK_TERMS = {
    "administrative", "employees", "ensure", "management", "office", "provide",
    "staff", "supervise", "train",
}

_SYNONYMS = {
    "coordinate": {"coordinated", "organize", "organized"},
    "employees": {"staff", "team", "teams"},
    "office": {"clinic", "administrative"},
    "procedures": {"processes", "workflow", "workflows"},
    "schedules": {"appointments", "calendar", "calendars", "scheduling"},
    "staff": {"employees", "team", "teams"},
    "train": {"trained", "training", "orient", "oriented", "onboard", "onboarded"},
}

_ACTION_TERMS = {
    "coordinate", "ensure", "establish", "improve", "oversee", "resolve",
    "supervise", "train",
}


def _term_supported(term: str, resume_terms: set[str]) -> bool:
    """Return True if the term or a close synonym exists in resume terms."""
    variants = {term, f"{term}s", f"{term}ed", f"{term}ing"}
    variants.update(_SYNONYMS.get(term, set()))
    return bool(variants & resume_terms)


def _phrase_supported(phrase: str, resume_terms: set[str]) -> bool:
    """Require most phrase terms to be supported by resume evidence."""
    phrase_terms = phrase.split()
    action_terms = [term for term in phrase_terms if term in _ACTION_TERMS]
    if action_terms and not all(_term_supported(term, resume_terms) for term in action_terms):
        return False

    terms = [term for term in phrase_terms if term not in _WEAK_TERMS]
    if not terms:
        terms = phrase.split()
    required = len(terms) if len(terms) <= 2 else len(terms) - 1
    return sum(1 for term in terms if _term_supported(term, resume_terms)) >= required


def _chunk_has_evidence(chunk: str, phrase: str) -> bool:
    """Return True when one resume chunk supports a phrase."""
    lowered = chunk.lower()
    if phrase in lowered:
        return True
    return _phrase_supported(phrase, set(extract_keywords(lowered, limit=80)))


def _find_evidence(resume_text: str, phrases: list[str], limit: int = 5) -> list[str]:
    """Find resume snippets that support matched job phrases."""
    chunks = _sentence_chunks(resume_text)
    evidence = []
    for chunk in chunks:
        if "@" in chunk or re.search(r"\+?\d[\d\s().-]{7,}", chunk):
            continue
        if any(_chunk_has_evidence(chunk, phrase) for phrase in phrases):
            evidence.append(chunk[:220])
        if len(evidence) >= limit:
            break
    return evidence


def _title_focus(job_title: str) -> str:
    """Return a simple role focus phrase."""
    return (job_title or "this role").strip() or "this role"


def _article_for(text: str) -> str:
    """Return a simple English indefinite article."""
    return "an" if (text or "").strip()[:1].lower() in {"a", "e", "i", "o", "u"} else "a"


_ROLE_KEYWORDS: list[tuple[set[str], str]] = [
    # More specific domains first — prevents generic words like "office" or "manager"
    # from being swallowed by a broader category.
    ({"software", "developer", "engineer", "backend", "frontend", "fullstack", "devops", "sre", "platform", "qa"}, "Software professional"),
    ({"data", "analyst", "analytics", "scientist", "ml", "machine", "learning", "ai", "bi", "intelligence"}, "Data professional"),
    ({"nurse", "nursing", "healthcare", "clinical", "medical", "physician", "therapist", "dental", "pharmacy"}, "Healthcare professional"),
    ({"teacher", "instructor", "educator", "tutor", "professor", "faculty", "curriculum"}, "Education professional"),
    ({"legal", "lawyer", "paralegal", "attorney", "compliance", "counsel"}, "Legal professional"),
    ({"finance", "accounting", "accountant", "controller", "payroll", "bookkeeper", "cpa", "auditor"}, "Finance professional"),
    ({"hr", "human", "resources", "recruiter", "talent", "acquisition", "people"}, "HR professional"),
    ({"marketing", "seo", "content", "brand", "growth", "campaign", "social", "media"}, "Marketing professional"),
    ({"design", "designer", "ux", "ui", "graphic", "creative", "art", "visual"}, "Design professional"),
    ({"product", "pm", "scrum", "agile"}, "Product professional"),
    ({"project", "operations", "ops", "logistics", "supply", "chain", "procurement"}, "Operations professional"),
    ({"sales", "representative", "bdm", "bdr", "sdr"}, "Sales professional"),
    # Broad / catch-all admin last so specific domains above win first
    ({"administrative", "admin", "office", "receptionist", "clerk", "secretary", "assistant", "coordinator"}, "Administrative professional"),
]


def _infer_role_label(job_title: str, resume_text: str) -> str:
    """Infer a role label from the job title, falling back to resume text."""
    for source in (job_title, resume_text[:300]):
        words = set((source or "").lower().split())
        for keywords, label in _ROLE_KEYWORDS:
            if keywords & words:
                return label
    return "Professional"


def build_tailor_draft(
    resume_text: str,
    job_title: str,
    company: str | None,
    job_text: str,
) -> dict:
    """Build safe, draft-only tailoring suggestions without inventing facts."""
    gap = analyze_gap(resume_text, job_text)
    resume_chunks = [
        chunk for chunk in _sentence_chunks(resume_text)
        if "@" not in chunk and not re.search(r"\+?\d[\d\s().-]{7,}", chunk)
    ]
    supported_duties = [
        phrase for phrase in gap["job_phrases"]
        if any(_chunk_has_evidence(chunk, phrase) for chunk in resume_chunks)
    ]
    verify_duties = [
        phrase for phrase in gap["job_phrases"]
        if phrase not in supported_duties
    ]
    strong_terms = [
        term for term in gap["matched"]
        if term not in _WEAK_TERMS
    ][:8]
    evidence = _find_evidence(resume_text, supported_duties, limit=5)
    focus = _title_focus(job_title)

    strengths = supported_duties[:5] or strong_terms[:5]
    summary_terms = ", ".join(strengths[:4]) if strengths else "relevant experience"
    company_part = f" at {company}" if company else ""
    role_label = _infer_role_label(job_title, resume_text)
    summary = (
        f"{role_label} targeting {_article_for(focus)} {focus}{company_part}, "
        f"with resume-supported strengths in {summary_terms}."
    )

    bullet_suggestions = []
    for phrase in supported_duties[:5]:
        bullet_suggestions.append(
            f"Reframe an existing bullet to emphasize: {phrase}."
        )
    for term in strong_terms[:5]:
        if not any(term in suggestion for suggestion in bullet_suggestions):
            bullet_suggestions.append(
                f"Keep or surface existing experience related to: {term}."
            )

    return {
        "coverage": gap["coverage"],
        "summary": summary,
        "strengths": strengths,
        "evidence": evidence,
        "bullet_suggestions": bullet_suggestions[:8],
        "verify_before_using": verify_duties[:8],
        "missing_keywords": gap["missing"][:12],
    }
