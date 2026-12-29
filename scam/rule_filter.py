"""
scam/rule_filter.py — Layer 1: fast rule-based scam scoring

Scores are additive and capped at 1.0.
Any job scoring >= HARD_FLAG_THRESHOLD is immediately flagged
and skipped by the ML and LLM layers.
"""

import re
import logging

from config import settings as _settings

logger = logging.getLogger(__name__)

# ── Thresholds ────────────────────────────────────────────────────────────────

HARD_FLAG_THRESHOLD  = _settings.scam_hard_flag_threshold
SUSPICIOUS_THRESHOLD = _settings.scam_suspicious_threshold

# ── Trigger phrase lists ──────────────────────────────────────────────────────

_SENSITIVE_INFO_PATTERNS = [
    r"\bsin\b",                        # Social Insurance Number
    r"\bssn\b",                        # Social Security Number
    r"social insurance",
    r"social security",
    r"\bpassport\b",
    r"direct deposit.*before",
    r"wire transfer",
    r"western union",
    r"money gram",
    r"etransfer",
    r"e-transfer",
    r"send.*money",
    r"upfront.{0,40}\bfee\b",
    r"registration fee",
    r"training fee",
    r"equipment.{0,40}\bfee\b",
]

_SCAM_PHRASE_PATTERNS = [
    r"make \$[\d,]+\s*(per|a)\s*(week|day|hour)",
    r"earn \$[\d,]+\s*(per|a)\s*(week|day|hour)",
    r"unlimited.*income",
    r"unlimited.*earning",
    r"no experience (needed|required|necessary)",
    r"no experience necessary",
    r"work from home.{0,20}(guaranteed|unlimited|easy)",
    r"be your own boss",
    r"financial freedom",
    r"passive income",
    r"multi.?level marketing",
    r"\bmlm\b",
    r"network marketing",
    r"pyramid",
    r"ground floor opportunity",
    r"act (now|fast|today|immediately)",
    r"limited (spots?|positions?|openings?)",
    r"hired immediately",
    r"urgently (hiring|needed|required)",
]

_PERSONAL_EMAIL_DOMAINS = {
    "gmail.com", "yahoo.com", "hotmail.com", "outlook.com",
    "live.com", "aol.com", "icloud.com", "mail.com",
    "protonmail.com", "ymail.com",
}

# Salary thresholds — annual CAD
_SALARY_UNREALISTIC_THRESHOLD = _settings.scam_salary_unrealistic_threshold
_SALARY_TOO_HIGH_THRESHOLD    = _settings.scam_salary_unrealistic_threshold * 2.5


# ── Individual rule functions ─────────────────────────────────────────────────

def _rule_no_company(job: dict) -> tuple[float, str | None]:
    company = (job.get("company") or "").strip()
    if not company:
        # Craigslist never surfaces company names in search results — not a signal
        if (job.get("source_board") or "").lower() == "craigslist":
            return 0.0, None
        return 0.4, "No company name provided"
    return 0.0, None


def _rule_short_description(job: dict) -> tuple[float, str | None]:
    desc_len = job.get("description_len") or 0
    desc     = (job.get("description") or "")
    # Recount if description_len missing
    if not desc_len and desc:
        desc_len = len(desc.split())
    board = (job.get("source_board") or "").lower()
    if desc_len == 0 and board == "linkedin":
        return 0.05, "Missing LinkedIn description"
    # Craigslist JSON search doesn't include descriptions — not a signal
    if desc_len == 0 and board == "craigslist":
        return 0.05, "Missing Craigslist description"
    if desc_len < 50:
        return 0.3, f"Description suspiciously short ({desc_len} words)"
    return 0.0, None


def _rule_sensitive_info(job: dict) -> tuple[float, str | None]:
    text = ((job.get("description") or "") + " " + (job.get("title") or "")).lower()
    for pattern in _SENSITIVE_INFO_PATTERNS:
        match = re.search(pattern, text)
        if match:
            return 0.5, f"Asks for sensitive information: '{match.group()}'"
    return 0.0, None


def _rule_scam_phrases(job: dict) -> tuple[float, str | None]:
    text = ((job.get("description") or "") + " " + (job.get("title") or "")).lower()
    for pattern in _SCAM_PHRASE_PATTERNS:
        match = re.search(pattern, text)
        if match:
            return 0.3, f"Scam phrase detected: '{match.group()}'"
    return 0.0, None


def _rule_unrealistic_salary(job: dict) -> tuple[float, str | None]:
    sal_max  = job.get("salary_max")
    sal_min  = job.get("salary_min")
    interval = (job.get("salary_interval") or "yearly").lower()
    title    = (job.get("title") or "").lower()

    if not sal_max and not sal_min:
        return 0.0, None

    amount = sal_max or sal_min

    # Convert hourly to annual for comparison
    if interval == "hourly":
        amount = amount * 2080

    if amount >= _SALARY_TOO_HIGH_THRESHOLD:
        return 0.3, f"Salary extremely unrealistic (${amount:,.0f}/yr)"

    # Only flag for non-executive roles
    exec_keywords = {"ceo", "cto", "cfo", "coo", "chief", "president", "vp", "vice president", "director"}
    is_exec = any(kw in title for kw in exec_keywords)
    if not is_exec and amount >= _SALARY_UNREALISTIC_THRESHOLD:
        return 0.2, f"Salary unrealistically high for role (${amount:,.0f}/yr)"

    return 0.0, None


def _rule_personal_email(job: dict) -> tuple[float, str | None]:
    # Check description for personal email domains
    text = (job.get("description") or "").lower()
    email_pattern = r"[\w\.-]+@([\w\.-]+\.\w+)"
    matches = re.findall(email_pattern, text)
    for domain in matches:
        if domain.lower() in _PERSONAL_EMAIL_DOMAINS:
            return 0.3, f"Recruiter using personal email domain: {domain}"
    return 0.0, None


def _rule_no_location(job: dict) -> tuple[float, str | None]:
    # Missing company is already penalised by _rule_no_company (+0.4).
    # This rule only adds an extra penalty when location is ALSO absent,
    # indicating an unusually anonymous posting.
    has_location = bool((job.get("location") or "").strip())
    has_company  = bool((job.get("company") or "").strip())
    if not has_location and not has_company:
        return 0.15, "No location provided"
    if not has_location:
        return 0.1, "No location provided"
    return 0.0, None


# ── Rule registry ─────────────────────────────────────────────────────────────

_RULES = [
    _rule_no_company,
    _rule_short_description,
    _rule_sensitive_info,
    _rule_scam_phrases,
    _rule_unrealistic_salary,
    _rule_personal_email,
    _rule_no_location,
]


# ── Main scorer ───────────────────────────────────────────────────────────────

def score_job(job: dict) -> dict:
    """
    Run all rules against a job dict.

    Returns:
        {
            "score":   float (0.0–1.0),
            "flag":    bool,
            "reasons": list[str],
            "layer":   "rule"
        }
    """
    total_score = 0.0
    reasons     = []

    for rule_fn in _RULES:
        try:
            score, reason = rule_fn(job)
            if score > 0:
                total_score += score
                if reason:
                    reasons.append(reason)
        except Exception as exc:
            logger.warning(f"Rule {rule_fn.__name__} failed on job {job.get('id')}: {exc}")

    # Cap at 1.0
    total_score = min(round(total_score, 3), 1.0)
    if (job.get("trust_source") or "").lower() == "government" and total_score > 0:
        total_score = max(round(total_score - 0.1, 3), 0.0)
        reasons.append("Government source lowers prior scam risk")
    flagged     = total_score >= HARD_FLAG_THRESHOLD

    return {
        "score":   total_score,
        "flag":    flagged,
        "reasons": reasons,
        "layer":   "rule",
    }


def needs_ml(result: dict) -> bool:
    """True if the job should proceed to ML layer."""
    return not result["flag"]


def needs_llm(rule_result: dict, ml_result: dict | None) -> bool:
    """
    True if the job is borderline and needs LLM re-scoring.
    Borderline = rule score 0.3–0.6 AND ml score 0.4–0.7
    """
    if rule_result["flag"]:
        return False
    rule_borderline = SUSPICIOUS_THRESHOLD <= rule_result["score"] < HARD_FLAG_THRESHOLD
    if ml_result is None:
        return rule_borderline
    ml_borderline   = 0.4 <= ml_result["score"] < 0.7
    return rule_borderline and ml_borderline
