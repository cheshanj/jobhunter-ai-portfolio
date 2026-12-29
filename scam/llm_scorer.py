"""
scam/llm_scorer.py — Layer 3: Claude API re-scoring for borderline jobs

Only called for borderline cases (rule 0.3–0.6 AND ml 0.4–0.7).
Uses Claude Haiku 4.5 — fast, cheap, good enough for classification.
"""

import json
import logging
import time

from config import settings as _settings

logger = logging.getLogger(__name__)

# ── Config ────────────────────────────────────────────────────────────────────

DEFAULT_MODEL = "claude-haiku-4-5-20251001"
MODEL_ALIASES = {
    "haiku-4.5": DEFAULT_MODEL,
    "haiku":     DEFAULT_MODEL,
}

MODEL          = MODEL_ALIASES.get(_settings.claude_scam_model, _settings.claude_scam_model)
MAX_TOKENS     = _settings.claude_max_output_tokens
RATE_LIMIT_RPM = _settings.claude_max_requests_per_minute
BATCH_DELAY    = float(_settings.claude_batch_delay_seconds) if _settings.claude_batch_delay_seconds else 60.0 / max(1, RATE_LIMIT_RPM)

_last_request_at = 0.0


def _throttle() -> None:
    """Sleep as needed so direct score_job calls also respect the RPM cap."""
    global _last_request_at
    now = time.monotonic()
    wait = BATCH_DELAY - (now - _last_request_at)
    if wait > 0:
        time.sleep(wait)
    _last_request_at = time.monotonic()

# ── Prompt ────────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are a job posting fraud detection specialist for the Canadian job market.
Your job is to analyze job postings and determine if they are scams or fraudulent.

You must respond with ONLY a valid JSON object — no explanation, no markdown, no preamble.

JSON format:
{
  "score": <float between 0.0 and 1.0>,
  "is_scam": <true or false>,
  "confidence": <"low" | "medium" | "high">,
  "signals": [<list of specific scam signals found, max 5 strings>],
  "reason": <one sentence explanation for the user>
}

Scoring guide:
- 0.0–0.3: Legitimate posting
- 0.3–0.6: Suspicious, needs caution
- 0.6–1.0: Likely scam

Common Canadian job scam signals:
- Requests SIN, passport, or banking info upfront
- Unrealistic salary for the role/location
- Vague job duties with "be your own boss" language
- No verifiable company name or presence
- Personal email (gmail/yahoo) as recruiter contact
- Requires upfront payment for equipment, training, or fees
- "Work from home, make $X/week" claims
- MLM or network marketing structure disguised as employment"""


def _build_user_message(job: dict) -> str:
    """Format job details into the prompt."""
    lines = [
        f"Title: {job.get('title', 'N/A')}",
        f"Company: {job.get('company') or 'NOT PROVIDED'}",
        f"Location: {job.get('location') or 'NOT PROVIDED'}",
        f"Source board: {job.get('source_board', 'N/A')}",
    ]

    sal_min = job.get("salary_min")
    sal_max = job.get("salary_max")
    interval = job.get("salary_interval", "yearly")
    if sal_min or sal_max:
        sal_str = f"${sal_min:,.0f}" if sal_min else "?"
        if sal_max:
            sal_str += f"-${sal_max:,.0f}"
        lines.append(f"Salary: {sal_str} ({interval})")
    else:
        lines.append("Salary: NOT PROVIDED")

    desc = (job.get("description") or "").strip()
    if desc:
        # Truncate to ~800 words to stay within token budget
        words = desc.split()
        if len(words) > 800:
            desc = " ".join(words[:800]) + "... [truncated]"
        lines.append(f"\nJob description:\n{desc}")
    else:
        lines.append("\nJob description: NOT PROVIDED")

    return "\n".join(lines)


# ── Client ────────────────────────────────────────────────────────────────────

_client = None

def _get_client():
    """Lazy-init Anthropic client from env var."""
    global _client
    if _client is not None:
        return _client

    try:
        from anthropic import Anthropic
        api_key = _settings.anthropic_api_key
        if not api_key:
            logger.error(
                "ANTHROPIC_API_KEY not set. "
                "Add it to your .env file: ANTHROPIC_API_KEY=sk-ant-..."
            )
            return None
        _client = Anthropic(api_key=api_key)
        return _client
    except ImportError:
        logger.error("anthropic package not installed. Run: pip install anthropic")
        return None


def is_available() -> bool:
    """Check if API key is configured."""
    return bool(_settings.anthropic_api_key)


# ── Main scorer ───────────────────────────────────────────────────────────────

def score_job(job: dict) -> dict | None:
    """
    Score a single borderline job using Claude Haiku.

    Returns:
        {
            "score":      float,
            "flag":       bool,
            "reason":     str,
            "signals":    list[str],
            "confidence": str,
            "layer":      "llm"
        }
    Or None if API call fails.
    """
    client = _get_client()
    if not client:
        return None

    try:
        user_msg = _build_user_message(job)
        _throttle()

        response = client.messages.create(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_msg}],
        )

        raw_text = response.content[0].text.strip()

        # Strip markdown fences if present
        if raw_text.startswith("```"):
            raw_text = raw_text.split("```")[1]
            if raw_text.startswith("json"):
                raw_text = raw_text[4:]
            raw_text = raw_text.strip()

        parsed = json.loads(raw_text)

        score = float(parsed.get("score", 0.5))
        score = max(0.0, min(1.0, round(score, 3)))

        return {
            "score":      score,
            "flag":       bool(parsed.get("is_scam", score >= 0.6)),
            "reason":     str(parsed.get("reason", "")),
            "signals":    list(parsed.get("signals", [])),
            "confidence": str(parsed.get("confidence", "medium")),
            "layer":      "llm",
        }

    except json.JSONDecodeError:
        logger.exception("LLM returned invalid JSON for job %s", job.get("id"))
        return None
    except Exception:
        logger.exception("LLM scoring failed for job %s", job.get("id"))
        return None


def score_batch(jobs: list[dict]) -> list[dict | None]:
    """
    Score a list of borderline jobs with rate limiting.
    Rate limiting is enforced per-call inside score_job via _throttle().
    """
    if not is_available():
        logger.warning("ANTHROPIC_API_KEY not set - skipping LLM layer")
        return [None] * len(jobs)

    results = []
    for job in jobs:
        result = score_job(job)
        results.append(result)

    return results
