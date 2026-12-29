"""
relevance/scorer.py — Haiku-based job relevance filter

Decides whether a scraped job actually matches the search keywords used to find it.
Craigslist (and others) return broad results; this prunes the noise.

Flow:
  1. Fast local score: strong phrase/anchor match or clear mismatch
  2. Haiku: borderline cases when configured
  3. Local fallback: deterministic relevance when Haiku is unavailable
"""

import json
import logging
import re
import time

from config import get_settings

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """You are a job relevance classifier for a Canadian job search tool.

Given the user's search keywords and a job posting, decide if the job is genuinely relevant.
Be liberal — include adjacent roles (e.g. "Office Coordinator" is relevant to "office manager").
Be strict about clearly unrelated jobs (e.g. "House Cleaning" is NOT relevant to "office manager").

Respond with ONLY a valid JSON object, no markdown:
{
  "relevant": <true or false>,
  "score": <float 0.0–1.0, where 1.0 = perfectly relevant>,
  "reason": <one short sentence explaining the verdict>
}"""

_client = None
_last_call = 0.0
_disabled_reason = None

_ABBREVIATION_TOKENS = {"hr", "it", "qa", "ui", "ux"}
_GENERIC_ROLE_TOKENS = {
    "admin",
    "administrator",
    "assistant",
    "associate",
    "clerk",
    "coordinator",
    "generalist",
    "lead",
    "manager",
    "representative",
    "specialist",
    "supervisor",
}
_DOMAIN_REPLACEMENTS = {
    "human resources": "hr",
    "people operations": "hr",
    "employee relations": "hr",
    "talent acquisition": "recruiting",
}


def is_available() -> bool:
    return bool(get_settings().anthropic_api_key) and _disabled_reason is None


def _get_client():
    global _client
    if _client is not None:
        return _client
    try:
        from anthropic import Anthropic
        api_key = get_settings().anthropic_api_key
        if not api_key:
            return None
        _client = Anthropic(api_key=api_key)
        return _client
    except ImportError:
        logger.error("anthropic package not installed")
        return None


def _throttle() -> None:
    global _last_call
    delay = get_settings().claude_batch_delay_seconds
    wait = delay - (time.monotonic() - _last_call)
    if wait > 0:
        time.sleep(wait)
    _last_call = time.monotonic()


def _normalize_text(text: str) -> str:
    normalized = (text or "").lower()
    for phrase, replacement in _DOMAIN_REPLACEMENTS.items():
        normalized = normalized.replace(phrase, replacement)
    return normalized


def _tokenize(text: str) -> set[str]:
    """Lower-cased word tokens, keeping meaningful two-letter role terms."""
    return {
        w
        for w in re.findall(r"[a-z]+", _normalize_text(text))
        if len(w) >= 3 or w in _ABBREVIATION_TOKENS
    }


def _keyword_phrases(keywords: str) -> list[str]:
    return [
        _normalize_text(part.strip())
        for part in re.split(r"[,;/|]+", keywords or "")
        if part.strip()
    ]


def _local_verdict(keywords: str, title: str, description: str) -> dict:
    kw_tokens = _tokenize(keywords)
    if not kw_tokens:
        return {"relevant": True, "score": 0.5, "reason": "No keyword tokens available", "layer": "local"}

    title_text = _normalize_text(title)
    desc_text = _normalize_text(description or "")
    title_tokens = _tokenize(title)
    desc_tokens = _tokenize(description or "")
    all_tokens = title_tokens | desc_tokens

    matched_tokens = kw_tokens & all_tokens
    if not matched_tokens:
        return {"relevant": False, "score": 0.1, "reason": "No keyword overlap in title or description", "layer": "fast"}

    generic_tokens = kw_tokens & _GENERIC_ROLE_TOKENS
    anchor_tokens = kw_tokens - generic_tokens
    anchor_matches = anchor_tokens & all_tokens
    generic_matches = generic_tokens & all_tokens

    score = 0.0
    phrase_hit = False
    for phrase in _keyword_phrases(keywords):
        if not phrase:
            continue
        if phrase in title_text:
            score += 0.55
            phrase_hit = True
        elif phrase in desc_text:
            score += 0.35
            phrase_hit = True

    score += min(len(anchor_tokens & title_tokens) * 0.32, 0.48)
    score += min(len(anchor_tokens & desc_tokens) * 0.16, 0.28)
    score += min(len(generic_tokens & title_tokens) * 0.16, 0.22)
    score += min(len(generic_tokens & desc_tokens) * 0.06, 0.12)
    score += (len(matched_tokens) / max(len(kw_tokens), 1)) * 0.18
    score = min(score, 1.0)

    if anchor_tokens and generic_matches and not anchor_matches:
        return {
            "relevant": False,
            "score": round(min(score, 0.28), 3),
            "reason": "Only generic role words matched; missing search-specific terms",
            "layer": "local",
        }

    if phrase_hit or score >= 0.48:
        return {
            "relevant": True,
            "score": round(max(score, 0.55 if phrase_hit else score), 3),
            "reason": "Matched search-specific role terms",
            "layer": "local",
        }

    return {
        "relevant": False,
        "score": round(score, 3),
        "reason": "Weak keyword overlap below relevance threshold",
        "layer": "local",
    }


def _fast_verdict(keywords: str, title: str, description: str) -> dict | None:
    """
    Return a verdict without calling Haiku when the answer is obvious.
    Returns None when Haiku is needed.
    """
    local = _local_verdict(keywords, title, description)
    if local["score"] >= 0.78:
        return {**local, "layer": "fast"}
    if not local["relevant"] and local["score"] <= 0.2:
        return local
    return None


def _call_haiku(keywords: str, job: dict) -> dict | None:
    global _disabled_reason
    client = _get_client()
    if not client:
        return None

    title = (job.get("title") or "").strip()
    company = (job.get("company") or "").strip()
    desc = (job.get("description") or "").strip()
    if len(desc.split()) > 300:
        desc = " ".join(desc.split()[:300]) + "... [truncated]"

    user_msg = (
        f"Search keywords: {keywords}\n\n"
        f"Job title: {title}\n"
        f"Company: {company or 'not provided'}\n"
        f"Description: {desc or 'not provided'}"
    )

    try:
        _throttle()
        response = client.messages.create(
            model=get_settings().claude_scam_model,
            max_tokens=150,
            system=_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_msg}],
        )
        raw = response.content[0].text.strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
            raw = raw.strip()
        parsed = json.loads(raw)
        return {
            "relevant": bool(parsed.get("relevant", True)),
            "score":    round(float(parsed.get("score", 0.5)), 3),
            "reason":   str(parsed.get("reason", "")),
            "layer":    "llm",
        }
    except Exception as exc:
        message = str(exc)
        if "authentication_error" in message or "invalid x-api-key" in message or "401" in message:
            _disabled_reason = "invalid Anthropic API key"
            logger.warning(
                "Disabling relevance Haiku calls: invalid Anthropic API key. "
                "Scraping will continue with fast local relevance fallback."
            )
        else:
            logger.error("Relevance Haiku call failed for job %s: %s", job.get("id"), exc)
        return None


def score_relevance(job: dict, keywords: str | None = None) -> dict:
    """
    Score a single job for relevance to its search keywords.

    Falls back to `job["search_keywords"]` when keywords is not provided.
    Always returns a result dict — uses a neutral score if all layers fail.
    """
    kw = (keywords or job.get("search_keywords") or "").strip()
    if not kw:
        return {"relevant": True, "score": 0.5, "reason": "No keywords available", "layer": "skip"}

    title = job.get("title") or ""
    desc  = job.get("description") or ""

    fast = _fast_verdict(kw, title, desc)
    if fast is not None:
        return fast

    if is_available():
        result = _call_haiku(kw, job)
        if result is not None:
            return result

    return _local_verdict(kw, title, desc)


def score_batch(jobs: list[dict]) -> list[dict]:
    """Score a list of jobs, returning one result per job."""
    return [score_relevance(job) for job in jobs]
