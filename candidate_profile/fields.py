"""
candidate_profile/fields.py — canonical shapes for structured profile sections.

`user_profiles.skills` and `user_profiles.certifications` are user-editable JSON
that arrives from three directions: the resume parser, the web profile editor,
and hand-edited profile JSON imports. This module is the single place that
decides what those records look like and how they render as plain text, so every
consumer (web UI, DOCX/PDF/ATS/LaTeX export, cover letters, CLI) agrees.

Canonical shapes:
    skills         -> [{"skill": str, "years": int | None, "level": str | None}]
    certifications -> [{"name": str, "issuer": str | None,
                        "year": str | None, "credential_id": str | None}]

Both normalizers accept legacy and alternate inputs — plain strings, and dicts
keyed `name` for skills — so older rows and hand-edited exports load without a
migration and without raising.
"""
from __future__ import annotations

import re
from typing import Any

SKILL_FIELDS = ("skill", "years", "level")
CERTIFICATION_FIELDS = ("name", "issuer", "year", "credential_id")

# Alternate keys accepted for the skill name, in priority order. Hand-edited
# exports and some LLM output use `name` where the canonical key is `skill`.
_SKILL_NAME_KEYS = ("skill", "name", "title")
_CERTIFICATION_NAME_KEYS = ("name", "certification", "title", "credential")


def _clean(value: Any) -> str:
    """Return collapsed, stripped plain text for a scalar profile value."""
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def _clean_or_none(value: Any) -> str | None:
    """Return cleaned text, or None when the value is empty."""
    text = _clean(value)
    return text or None


def _first_text(record: dict, keys: tuple[str, ...]) -> str:
    """Return the first non-empty cleaned value among the given keys."""
    for key in keys:
        text = _clean(record.get(key))
        if text:
            return text
    return ""


def skill_name(value: Any) -> str:
    """Return the display name of a skill entry in any accepted shape."""
    if isinstance(value, dict):
        return _first_text(value, _SKILL_NAME_KEYS)
    return _clean(value)


def normalize_skill(value: Any) -> dict | None:
    """Return one skill in canonical shape, or None when it has no name."""
    name = skill_name(value)
    if not name:
        return None
    if not isinstance(value, dict):
        return {"skill": name, "years": None, "level": None}

    years = value.get("years")
    if isinstance(years, str):
        digits = re.search(r"\d+", years)
        years = int(digits.group()) if digits else None
    elif isinstance(years, bool) or not isinstance(years, (int, float)):
        years = None
    else:
        years = int(years)

    return {"skill": name, "years": years, "level": _clean_or_none(value.get("level"))}


def normalize_skills(values: Any) -> list[dict]:
    """Return a list of canonical skill records, dropping unusable entries."""
    if not isinstance(values, list):
        return []
    normalized = [normalize_skill(item) for item in values]
    return [item for item in normalized if item]


def certification_name(value: Any) -> str:
    """Return the display name of a certification entry in any accepted shape."""
    if isinstance(value, dict):
        return _first_text(value, _CERTIFICATION_NAME_KEYS)
    return _clean(value)


def normalize_certification(value: Any) -> dict | None:
    """Return one certification in canonical shape, or None when it has no name."""
    name = certification_name(value)
    if not name:
        return None
    if not isinstance(value, dict):
        return {"name": name, "issuer": None, "year": None, "credential_id": None}
    return {
        "name": name,
        "issuer": _clean_or_none(value.get("issuer") or value.get("organization")),
        "year": _clean_or_none(value.get("year") or value.get("date")),
        "credential_id": _clean_or_none(
            value.get("credential_id") or value.get("credential") or value.get("id")
        ),
    }


def normalize_certifications(values: Any) -> list[dict]:
    """Return a list of canonical certification records, dropping empty entries."""
    if not isinstance(values, list):
        return []
    normalized = [normalize_certification(item) for item in values]
    return [item for item in normalized if item]


def certification_text(value: Any) -> str:
    """
    Return one plain-text line for a certification.

    Uses ASCII-safe punctuation because the same string is written into DOCX,
    PDF, LaTeX, and plain-text ATS exports.
    """
    record = normalize_certification(value)
    if record is None:
        return ""
    line = record["name"]
    if record["issuer"]:
        line += f" - {record['issuer']}"
    if record["year"]:
        line += f" ({record['year']})"
    if record["credential_id"]:
        line += f", ID {record['credential_id']}"
    return line


def certification_lines(values: Any) -> list[str]:
    """Return plain-text lines for a list of certifications."""
    lines = [certification_text(item) for item in values or []]
    return [line for line in lines if line]


def skill_names(values: Any, limit: int | None = None) -> list[str]:
    """Return non-empty skill names, optionally capped at `limit` entries."""
    names = [skill_name(item) for item in values or []]
    names = [name for name in names if name]
    return names[:limit] if limit is not None else names
