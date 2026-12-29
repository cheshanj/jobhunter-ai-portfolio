"""
candidate_profile/parser.py — Parse PDF/DOCX resumes into structured profile data.

Extracts: contact info, summary, skills, work experience, education, certifications.
The onboarding flow shows parsed results and asks the user to confirm/correct each section.
"""
import re
import logging
from pathlib import Path
from typing import Optional

from candidate_profile.fields import normalize_certifications

logger = logging.getLogger(__name__)

EMAIL_RE = re.compile(r"[\w.+\-]+@[\w\-]+\.[\w.]+")
PHONE_RE = re.compile(r"\+?1?[\s.\-]?\(?\d{3}\)?[\s.\-]\d{3}[\s.\-]\d{4}")
LINKEDIN_RE = re.compile(r"(?:https?://)?(?:www\.)?linkedin\.com/in/([\w\-]+)", re.IGNORECASE)
CANADIAN_POSTAL_RE = re.compile(r"\b[ABCEGHJ-NPRSTVXY]\d[ABCEGHJ-NPRSTV-Z][\s\-]?\d[ABCEGHJ-NPRSTV-Z]\d\b", re.IGNORECASE)
US_ZIP_RE = re.compile(r"\b\d{5}(?:-\d{4})?\b")
DATE_RE = re.compile(
    r"(?:Jan(?:uary)?\.?|Feb(?:ruary)?\.?|Mar(?:ch)?\.?|Apr(?:il)?\.?|May\.?|Jun(?:e)?\.?|"
    r"Jul(?:y)?\.?|Aug(?:ust)?\.?|Sep(?:t|tember)?\.?|Oct(?:ober)?\.?|Nov(?:ember)?\.?|Dec(?:ember)?\.?)"
    r"[\s,]*\d{4}|\d{1,2}/\d{4}|\b(?:19|20)\d{2}\b|\b(?:Present|Current)\b",
    re.IGNORECASE,
)
BULLET_RE = re.compile(r"^[•●‣◦⁃∙‧▪\-\*]\s*")
SKILL_JOINERS = {
    ("electronic", "health records"): "Electronic Health Records",
    ("electronic", "health record"): "Electronic Health Records",
}

_SECTION_NAMES: dict[str, list[str]] = {
    "summary": [
        "summary", "profile", "objective", "about", "professional summary",
        "career objective", "professional profile", "career summary",
        "executive summary",
    ],
    "experience": [
        "experience", "work experience", "employment", "work history",
        "professional experience", "career history", "employment history",
        "relevant experience", "work & experience",
    ],
    "education": [
        "education", "academic background", "academic history",
        "qualifications", "academic qualifications", "educational background",
        "education & training",
    ],
    "skills": [
        "skills", "technical skills", "core competencies", "competencies",
        "expertise", "key skills", "technologies", "tools & technologies",
        "technical expertise", "areas of expertise", "core skills",
    ],
    "certifications": [
        "certifications", "licenses", "professional development",
        "certificates", "credentials", "professional certifications",
        "training & certifications",
    ],
}

_ALL_CAPS_RE = re.compile(r"^[A-Z][A-Z\s&/\-]{2,}$")
_CANADIAN_PROVINCES = {
    "AB": "Alberta",
    "BC": "British Columbia",
    "MB": "Manitoba",
    "NB": "New Brunswick",
    "NL": "Newfoundland and Labrador",
    "NS": "Nova Scotia",
    "NT": "Northwest Territories",
    "NU": "Nunavut",
    "ON": "Ontario",
    "PE": "Prince Edward Island",
    "QC": "Quebec",
    "SK": "Saskatchewan",
    "YT": "Yukon",
}
_US_STATES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "IA",
    "ID", "IL", "IN", "KS", "KY", "LA", "MA", "MD", "ME", "MI", "MN", "MO",
    "MS", "MT", "NC", "ND", "NE", "NH", "NJ", "NM", "NV", "NY", "OH", "OK",
    "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VA", "VT", "WA", "WI",
    "WV", "WY",
}


def _extract_text(file_path: str) -> str:
    """Extract raw text from a PDF or DOCX file."""
    path = Path(file_path)
    ext = path.suffix.lower()

    if ext == ".pdf":
        from resume.pdf import read_pdf_text
        return read_pdf_text(path)

    if ext in (".docx", ".doc"):
        try:
            from docx import Document
            doc = Document(str(path))
            return "\n".join(p.text for p in doc.paragraphs)
        except Exception as exc:
            raise ValueError(f"Could not read DOCX: {exc}") from exc

    raise ValueError(f"Unsupported file type '{ext}'. Use PDF or DOCX.")


def _identify_section(line: str) -> Optional[str]:
    """Return canonical section name if line looks like a section header."""
    stripped = line.strip().rstrip(":").lower()
    for section, names in _SECTION_NAMES.items():
        if stripped in names:
            return section
    # Match ALL-CAPS headers too
    if _ALL_CAPS_RE.match(line.strip()):
        for section, names in _SECTION_NAMES.items():
            if stripped in names:
                return section
    return None


def _split_sections(text: str) -> dict[str, str]:
    """Split resume text into named sections by detecting header lines."""
    lines = text.split("\n")
    sections: dict[str, list[str]] = {"header": []}
    current = "header"

    for line in lines:
        detected = _identify_section(line)
        if detected:
            current = detected
            sections.setdefault(current, [])
        else:
            sections.setdefault(current, []).append(line)

    return {k: "\n".join(v).strip() for k, v in sections.items()}


def _extract_contact(text: str) -> dict:
    """Extract name, email, phone, LinkedIn URL from raw text."""
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]

    email_m = EMAIL_RE.search(text)
    phone_m = PHONE_RE.search(text)
    linkedin_m = LINKEDIN_RE.search(text)

    # Name heuristic: first short line with no @ or digits that looks like First Last
    name = None
    for line in lines[:6]:
        if "@" not in line and not re.search(r"\d{4}", line) and len(line.split()) >= 2 and len(line) < 60:
            name = line
            break

    return {
        "full_name": name,
        "email": email_m.group(0) if email_m else None,
        "phone": phone_m.group(0).strip() if phone_m else None,
        "phone_country_code": "+1" if phone_m else None,
        "linkedin_url": f"linkedin.com/in/{linkedin_m.group(1)}" if linkedin_m else None,
    }


def _extract_location(text: str) -> dict:
    """Best-effort city/province/country/postal extraction from resume header lines."""
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    header = "\n".join(lines[:10])
    canadian_postal = CANADIAN_POSTAL_RE.search(header)
    us_zip = US_ZIP_RE.search(header)
    country = "Canada" if canadian_postal else "United States" if us_zip else None
    postal_code = None
    if canadian_postal:
        postal_code = canadian_postal.group(0).upper().replace("-", " ")
    elif us_zip:
        postal_code = us_zip.group(0)

    city = None
    province = None
    for line in lines[:10]:
        # Common header patterns: "Mission, BC", "Mission BC V2V 1A1", "Seattle, WA 98101".
        match = re.search(r"\b([A-Za-z][A-Za-z .'\-]+?)[,\s]+([A-Z]{2})\b", line)
        if not match:
            continue
        candidate_city = re.sub(r"\s+", " ", match.group(1)).strip(" ,")
        region = match.group(2).upper()
        if region in _CANADIAN_PROVINCES:
            city = candidate_city
            province = _CANADIAN_PROVINCES[region]
            country = country or "Canada"
            break
        if region in _US_STATES:
            city = candidate_city
            province = region
            country = country or "United States"
            break

    return {
        "city": city,
        "province": province,
        "country": country,
        "postal_code": postal_code,
    }


def _extract_summary(sections: dict[str, str]) -> str:
    """Return explicit resume summary, or a conservative header fallback."""
    summary = sections.get("summary", "").strip()
    if summary:
        return summary

    header_lines = [
        line.strip()
        for line in sections.get("header", "").split("\n")
        if line.strip()
    ]
    candidates: list[str] = []
    for line in header_lines[1:8]:
        if EMAIL_RE.search(line) or PHONE_RE.search(line) or LINKEDIN_RE.search(line):
            continue
        if CANADIAN_POSTAL_RE.search(line) or US_ZIP_RE.search(line):
            continue
        if len(line.split()) >= 8:
            candidates.append(line)
    return " ".join(candidates[:2]).strip()


def _extract_skills(section_text: str) -> list[dict]:
    """Parse the skills section into [{skill, years, level}] with years/level set to None."""
    if not section_text.strip():
        return []

    raw_skills: list[str] = []

    for line in section_text.split("\n"):
        line = BULLET_RE.sub("", line.strip()).strip()
        if not line:
            continue
        for part in re.split(r"[,|;]+", line):
            skill = part.strip().strip("•-*").strip()
            if skill and 1 < len(skill) < 50:
                raw_skills.append(skill)

    return [{"skill": skill, "years": None, "level": None} for skill in _normalize_skill_names(raw_skills)]


def _normalize_skill_names(skill_names: list[str]) -> list[str]:
    """Deduplicate skills and merge known resume parser line-break fragments."""
    normalized: list[str] = []
    i = 0
    while i < len(skill_names):
        current = skill_names[i].strip()
        next_skill = skill_names[i + 1].strip() if i + 1 < len(skill_names) else ""
        merged = SKILL_JOINERS.get((current.lower(), next_skill.lower()))
        if merged:
            normalized.append(merged)
            i += 2
            continue
        normalized.append(current)
        i += 1

    seen: set[str] = set()
    deduped: list[str] = []
    for skill in normalized:
        key = re.sub(r"\s+", " ", skill).strip().lower()
        if key and key not in seen:
            seen.add(key)
            deduped.append(re.sub(r"\s+", " ", skill).strip())
    return deduped


def _split_company_location(value: str | None) -> tuple[str | None, str | None]:
    """Split common 'Company, Location' resume lines without over-parsing."""
    text = (value or "").strip()
    if not text:
        return None, None
    parts = [part.strip() for part in text.split(",") if part.strip()]
    if len(parts) >= 2:
        return parts[0], ", ".join(parts[1:])
    return text, None


def _extract_experience(section_text: str) -> list[dict]:
    """Parse work experience section into structured job blocks."""
    if not section_text.strip():
        return []

    blocks: list[dict] = []
    current: Optional[dict] = None
    pending_lines: list[str] = []

    for line in section_text.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue

        is_bullet = bool(BULLET_RE.match(stripped))
        has_date = bool(DATE_RE.search(stripped))
        if stripped.lower().startswith(("technologies:", "technologies/platforms:")):
            if pending_lines and current and current["bullets"]:
                current["bullets"][-1] = f"{current['bullets'][-1]} {' '.join(pending_lines)}"
                pending_lines = []
            continue

        if is_bullet and current is not None:
            if pending_lines and current["bullets"]:
                current["bullets"][-1] = f"{current['bullets'][-1]} {' '.join(pending_lines)}"
                pending_lines = []
            current["bullets"].append(BULLET_RE.sub("", stripped).strip())
            continue

        if has_date and not is_bullet:
            if current and (current["title"] or current["company"]):
                blocks.append(current)
            dates = DATE_RE.findall(stripped)
            company, location = _split_company_location(pending_lines[-1] if pending_lines else None)
            current = {
                "title": None,
                "company": company,
                "start": dates[0] if dates else None,
                "end": dates[1] if len(dates) > 1 else "Present",
                "location": location,
                "bullets": [],
            }
            pending_lines = []
            continue

        if current is None:
            pending_lines.append(stripped)
        elif current["title"] and current["company"] and current["bullets"]:
            pending_lines.append(stripped)
        elif not current["title"]:
            current["title"] = stripped
        elif not current["company"]:
            current["company"], current["location"] = _split_company_location(stripped)

    if current and (current["title"] or current["company"]):
        if pending_lines and current["bullets"]:
            current["bullets"][-1] = f"{current['bullets'][-1]} {' '.join(pending_lines)}"
        blocks.append(current)

    return blocks


def _extract_education(section_text: str) -> list[dict]:
    """Parse education section into [{degree, institution, field, year}]."""
    if not section_text.strip():
        return []

    entries: list[dict] = []
    current: Optional[dict] = None
    pending_lines: list[str] = []

    for line in section_text.split("\n"):
        stripped = BULLET_RE.sub("", line.strip()).strip()
        if not stripped:
            continue

        years = DATE_RE.findall(stripped)
        if years:
            if current:
                entries.append(current)
            current = {
                "degree": None,
                "institution": pending_lines[-1] if pending_lines else None,
                "field": None,
                "year": years[-1],
            }
            pending_lines = []
        elif current is None:
            pending_lines.append(stripped)
        elif current["degree"] and current["institution"]:
            pending_lines = [stripped]
        elif not current["degree"]:
            current["degree"] = stripped
        elif not current["institution"]:
            current["institution"] = stripped

    if current:
        entries.append(current)
    elif pending_lines:
        entries.append({"degree": pending_lines[0], "institution": pending_lines[1] if len(pending_lines) > 1 else None, "field": None, "year": None})

    return entries


def _extract_certifications(section_text: str) -> list[dict]:
    """Parse certifications section into canonical certification records."""
    if not section_text.strip():
        return []
    lines = [
        BULLET_RE.sub("", line).strip()
        for line in section_text.split("\n")
        if line.strip() and len(line.strip()) > 2
    ]
    # Only the name can be read reliably from free text; issuer/year/credential
    # stay empty for the user to fill in rather than being guessed.
    return normalize_certifications(lines)


def parse_resume_for_profile(file_path: str) -> dict:
    """
    Parse a resume file (PDF or DOCX) and return structured profile data.
    All extraction is best-effort; the onboarding flow confirms and corrects.
    """
    raw_text = _extract_text(file_path)
    sections = _split_sections(raw_text)

    return {
        "raw_text": raw_text,
        "resume_file_path": str(file_path),
        **_extract_contact(raw_text),
        **_extract_location(raw_text),
        "summary": _extract_summary(sections),
        "skills": _extract_skills(sections.get("skills", "")),
        "work_experience": _extract_experience(sections.get("experience", "")),
        "education": _extract_education(sections.get("education", "")),
        "certifications": _extract_certifications(sections.get("certifications", "")),
    }
