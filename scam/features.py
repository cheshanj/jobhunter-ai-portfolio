"""
Feature extraction shared by ML training and local inference.
"""
import re
from typing import Any


META_FEATURE_COLUMNS = [
    "has_company",
    "has_salary",
    "has_location",
    "desc_len",
    "contains_sensitive_info",
    "contains_upfront_fee",
    "contains_fake_cheque",
    "contains_money_transfer",
    "contains_crypto_task",
    "contains_personal_email",
    "contains_chat_app",
    "contains_reshipping",
    "contains_easy_remote_money",
    "contains_no_interview",
    "contains_identity_docs",
    "salary_high_signal",
]


_PERSONAL_EMAIL_RE = re.compile(
    r"[\w\.-]+@(gmail|yahoo|hotmail|outlook|live|aol|icloud|mail|protonmail|ymail)\.com\b",
    re.IGNORECASE,
)

_PATTERNS = {
    "contains_sensitive_info": [
        r"\bsin\b",
        r"\bssn\b",
        r"social insurance",
        r"social security",
        r"direct deposit.*before",
    ],
    "contains_upfront_fee": [
        r"upfront.{0,40}\bfee\b",
        r"registration fee",
        r"training fee",
        r"equipment.{0,40}\bfee\b",
        r"activation fee",
        r"unlock.*task",
        r"deposit.*(crypto|wallet|account)",
        r"pay.*(before|prior to).*start",
    ],
    "contains_fake_cheque": [
        r"\bcheque\b",
        r"\bcheck\b",
        r"mobile deposit",
        r"deposit.*(cheque|check)",
        r"buy.*equipment",
        r"equipment.*vendor",
    ],
    "contains_money_transfer": [
        r"wire transfer",
        r"western union",
        r"moneygram",
        r"money gram",
        r"e-transfer",
        r"etransfer",
        r"gift card",
        r"send.*money",
        r"transfer.*funds",
    ],
    "contains_crypto_task": [
        r"\bcrypto\b",
        r"bitcoin",
        r"usdt",
        r"wallet",
        r"boost.*(product|app|video|merchant)",
        r"complete.*tasks?",
        r"task.*platform",
        r"optimi[sz]e.*orders?",
    ],
    "contains_chat_app": [
        r"whatsapp",
        r"telegram",
        r"signal app",
        r"interview.*chat",
        r"interview.*text",
    ],
    "contains_reshipping": [
        r"reship",
        r"re-ship",
        r"receive.*packages?",
        r"forward.*packages?",
        r"inspect.*packages?",
        r"parcel",
    ],
    "contains_easy_remote_money": [
        r"work from home.*(easy|unlimited|guaranteed)",
        r"make \$?[\d,]+.*(week|day|hour)",
        r"earn \$?[\d,]+.*(week|day|hour)",
        r"high pay.*(little|minimal|no).*experience",
        r"no experience (needed|required|necessary)",
        r"passive income",
        r"financial freedom",
    ],
    "contains_no_interview": [
        r"no interview",
        r"hired immediately",
        r"start today",
        r"act now",
    ],
    "contains_identity_docs": [
        r"\bpassport\b",
        r"driver'?s licen[cs]e",
        r"government id",
        r"photo id",
        r"identity document",
    ],
}

_COMPILED_PATTERNS = {
    name: [re.compile(pattern, re.IGNORECASE) for pattern in patterns]
    for name, patterns in _PATTERNS.items()
}


def _clean_text(value: Any) -> str:
    """Return a safe, normalized string for feature extraction."""
    if value is None:
        return ""
    return str(value).strip()


def _contains_any(text: str, patterns: list[re.Pattern]) -> int:
    """Return 1 when any regex pattern matches text."""
    return int(any(pattern.search(text) for pattern in patterns))


def _salary_high_signal(job: dict) -> int:
    """Detect high salary signal using live job fields when available."""
    sal_max = job.get("salary_max")
    sal_min = job.get("salary_min")
    interval = _clean_text(job.get("salary_interval") or "yearly").lower()
    title = _clean_text(job.get("title")).lower()
    amount = sal_max or sal_min
    if not amount:
        return 0
    try:
        amount = float(amount)
    except (TypeError, ValueError):
        return 0
    if interval == "hourly":
        amount *= 2080
    exec_terms = {"ceo", "cto", "cfo", "coo", "chief", "president", "vp", "vice president", "director"}
    is_exec = any(term in title for term in exec_terms)
    return int(amount >= 200_000 and not is_exec)


def extract_job_features(job: dict) -> dict:
    """
    Extract model features from a normalized job row.

    The returned dict contains one text field plus every column in
    META_FEATURE_COLUMNS, in that exact order.
    """
    title = _clean_text(job.get("title"))
    desc = _clean_text(job.get("description"))
    company = _clean_text(job.get("company"))
    location = _clean_text(job.get("location"))
    text = f"{title} {desc}".strip()
    lowered = text.lower()

    features = {
        "text": text,
        "has_company": int(bool(company)),
        "has_salary": int(bool(job.get("salary_min") or job.get("salary_max"))),
        "has_location": int(bool(location)),
        "desc_len": job.get("description_len") or len(desc.split()),
        "contains_personal_email": int(bool(_PERSONAL_EMAIL_RE.search(lowered))),
        "salary_high_signal": _salary_high_signal(job),
    }

    for name, patterns in _COMPILED_PATTERNS.items():
        features[name] = _contains_any(lowered, patterns)

    return {"text": features["text"], **{column: features[column] for column in META_FEATURE_COLUMNS}}
