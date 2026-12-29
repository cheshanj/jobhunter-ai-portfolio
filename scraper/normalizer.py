"""
scraper/normalizer.py — standardize raw JobSpy rows into our DB schema
"""
import hashlib
import re
from datetime import datetime, timezone
from db.database import utc_now_iso


# ── Salary parsing ────────────────────────────────────────────────────────────

_SALARY_MULTIPLIERS = {
    "yearly":  1,
    "monthly": 12,
    "weekly":  52,
    "hourly":  2080,  # 40hrs × 52wks — stored as-is, interval kept for display
}

def _parse_salary(row: dict) -> tuple:
    """
    Return (salary_min, salary_max, currency, interval) from a JobSpy row.
    JobSpy exposes: min_amount, max_amount, currency, interval
    """
    try:
        sal_min  = float(row.get("min_amount") or 0) or None
        sal_max  = float(row.get("max_amount") or 0) or None
        currency = str(row.get("currency") or "CAD").upper()
        interval = str(row.get("interval") or "yearly").lower()
        return sal_min, sal_max, currency, interval
    except (TypeError, ValueError):
        return None, None, "CAD", "yearly"


# ── Location parsing ──────────────────────────────────────────────────────────

# Common BC / Canadian province abbreviations
_PROVINCE_MAP = {
    "british columbia": "BC", "bc": "BC",
    "alberta": "AB", "ab": "AB",
    "ontario": "ON", "on": "ON",
    "quebec": "QC", "qc": "QC",
    "nova scotia": "NS",
    "new brunswick": "NB",
    "manitoba": "MB",
    "saskatchewan": "SK",
    "newfoundland": "NL",
    "prince edward island": "PE",
    "northwest territories": "NT",
    "nunavut": "NU",
    "yukon": "YT",
}

def _parse_location(location_str: str) -> tuple:
    """
    Try to extract city, province from a location string like:
    'Vancouver, BC, Canada' or 'Victoria, British Columbia'
    Returns (city, province, country)
    """
    if not location_str:
        return None, None, "Canada"

    parts = [p.strip() for p in location_str.split(",")]
    city     = parts[0] if parts else None
    province = None
    country  = "Canada"

    for part in parts[1:]:
        low = part.lower().strip()
        if low in ("canada", "ca"):
            country = "Canada"
            continue
        if low in ("united states", "us", "usa"):
            country = "USA"
            continue
        mapped = _PROVINCE_MAP.get(low)
        if mapped:
            province = mapped

    return city, province, country


# ── Date parsing ──────────────────────────────────────────────────────────────

def _parse_date(value) -> str | None:
    """Convert various date inputs to ISO 8601 string, or None."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    if hasattr(value, "isoformat"):   # date object
        return value.isoformat()
    try:
        from dateutil import parser as dp
        return dp.parse(str(value)).isoformat()
    except Exception:
        return str(value) if value else None


# ── Description cleaning ──────────────────────────────────────────────────────

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")

def _clean_description(text: str | None) -> tuple[str | None, int]:
    """Strip HTML, collapse whitespace. Returns (clean_text, word_count)."""
    if not text:
        return None, 0
    text = _HTML_TAG_RE.sub(" ", text)
    text = _WHITESPACE_RE.sub(" ", text).strip()
    word_count = len(text.split())
    return text, word_count


# ── Hash ─────────────────────────────────────────────────────────────────────

def _make_hash(title: str, company: str, location: str) -> str:
    """Stable deduplication hash from (title + company + location)."""
    raw = f"{(title or '').lower().strip()}|{(company or '').lower().strip()}|{(location or '').lower().strip()}"
    return hashlib.sha256(raw.encode()).hexdigest()


# ── Main normalizer ───────────────────────────────────────────────────────────

def normalize_job(row, source_board: str, search_keywords: str, search_location: str) -> dict:
    """
    Convert a single JobSpy result row (pandas Series or dict) into
    a clean dict matching our raw_jobs schema.
    """
    # Handle both pandas Series and plain dict
    if hasattr(row, "to_dict"):
        row = row.to_dict()

    title    = str(row.get("title") or "").strip() or "Untitled"
    company  = str(row.get("company") or "").strip() or None
    location = str(row.get("location") or "").strip() or None

    city, province, country = _parse_location(location)
    sal_min, sal_max, currency, interval = _parse_salary(row)
    description, desc_len = _clean_description(row.get("description"))
    posted_at  = _parse_date(row.get("date_posted"))
    scraped_at = utc_now_iso()

    # JobSpy job_type values: fulltime, parttime, contract, internship
    job_type = str(row.get("job_type") or "").lower() or None
    is_remote = 1 if str(row.get("is_remote") or "").lower() in ("true", "1", "yes", "remote") else 0

    job_hash = _make_hash(title, company, location)

    return {
        "title":           title,
        "company":         company,
        "location":        location,
        "city":            city,
        "province":        province,
        "country":         country,
        "job_type":        job_type,
        "is_remote":       is_remote,
        "salary_min":      sal_min,
        "salary_max":      sal_max,
        "salary_currency": currency,
        "salary_interval": interval,
        "description":     description,
        "description_len": desc_len,
        "source_board":    source_board,
        "trust_source":    str(row.get("trust_source") or "commercial"),
        "url":             str(row.get("job_url") or row.get("url") or ""),
        "job_id_external": str(row.get("id") or ""),
        "posted_at":       posted_at,
        "scraped_at":      scraped_at,
        "hash":            job_hash,
        "search_keywords": search_keywords,
        "search_location": search_location,
    }
