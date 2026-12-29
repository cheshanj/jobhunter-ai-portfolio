"""
services/resume.py — resume workflow operations.

Wraps resume/*, profile, and DB helpers so CLI/API callers get a single
clean interface for gap analysis, tailoring, and export.
"""
import json
import logging
import difflib
from pathlib import Path
from typing import Optional

from candidate_profile.fields import normalize_certifications, normalize_skills
from db.database import db_connection, utc_now_iso
from db.repositories.jobs import get_job_by_id
from db.repositories.resume import (
    activate_resume as db_activate_resume,
    archive_tailored_resume as db_archive_tailored_resume,
    delete_resume as db_delete_resume,
    get_active_resume,
    get_resume_by_id as db_get_resume_by_id,
    get_tailored_resume,
    get_tailored_resume_by_id as db_get_tailored_by_id,
    get_user_profile,
    insert_resume,
    list_resumes as db_list_resumes,
    list_tailored_resumes_for_job as db_list_tailored_history,
    mark_tailored_resume_exported,
    record_generated_artifact,
    save_tailored_resume,
    update_tailored_resume_changes,
    upsert_user_profile,
)
from resume.matcher import analyze_gap
from resume.tailor import build_tailor_draft, is_available as llm_available
from services.generated_outputs import cleanup_source_artifacts

logger = logging.getLogger(__name__)

_JSON_PROFILE_FIELDS = (
    "skills", "work_experience", "education", "certifications",
    "preferred_titles", "preferred_locations",
)
_PROFILE_FIELDS = (
    "full_name", "email", "phone", "phone_country_code", "city", "province",
    "country", "postal_code", "linkedin_url",
    "current_title", "years_experience", "summary", "preferred_titles",
    "salary_min", "salary_max", "work_type", "preferred_locations",
    "skills", "work_experience", "education", "certifications",
    "resume_raw_text", "resume_file_path", "onboarding_complete",
)
_PUBLIC_PROFILE_FIELDS = (
    "user_id", "full_name", "email", "phone", "phone_country_code", "city",
    "province", "country", "postal_code", "linkedin_url",
    "current_title", "years_experience", "summary", "preferred_titles",
    "salary_min", "salary_max", "work_type", "preferred_locations",
    "skills", "work_experience", "education", "certifications",
    "onboarding_complete",
)
_RESUME_PARSED_PROFILE_FIELDS = (
    "full_name", "email", "phone", "phone_country_code", "city", "province",
    "country", "postal_code", "linkedin_url", "summary",
    "skills", "work_experience", "education", "certifications",
)

OUTPUT_DIR = Path("outputs")
MIN_JOB_DESCRIPTION_WORDS = 8


def _job_description(job: dict) -> str:
    """Return job description text, failing on empty/very short postings."""
    text = (job.get("description") or "").strip()
    if len(text.split()) < MIN_JOB_DESCRIPTION_WORDS:
        raise RuntimeError("Job description is too short for reliable resume analysis.")
    return text


def _normalize_structured_sections(profile: dict) -> dict:
    """Coerce skills/certifications to canonical shapes in a decoded profile."""
    if isinstance(profile.get("skills"), list):
        profile["skills"] = normalize_skills(profile["skills"])
    if isinstance(profile.get("certifications"), list):
        profile["certifications"] = normalize_certifications(profile["certifications"])
    return profile


def _decode_profile(raw: dict) -> dict:
    """JSON-decode list fields stored as strings in user_profiles."""
    profile = dict(raw)
    for field in _JSON_PROFILE_FIELDS:
        val = profile.get(field)
        if isinstance(val, str) and val.strip():
            try:
                profile[field] = json.loads(val)
            except json.JSONDecodeError:
                profile[field] = []
        elif val is None:
            profile[field] = []
    return _normalize_structured_sections(profile)


def _profile_for_storage(profile: dict) -> dict:
    """Return a complete profile dict with JSON fields encoded for SQLite."""
    normalized = {field: None for field in _PROFILE_FIELDS}
    normalized.update(profile)
    _normalize_structured_sections(normalized)
    for field in _JSON_PROFILE_FIELDS:
        value = normalized.get(field)
        if isinstance(value, str):
            normalized[field] = value
        else:
            normalized[field] = json.dumps(value or [])
    normalized["onboarding_complete"] = int(normalized.get("onboarding_complete") or 0)
    return normalized


def _profile_for_api(profile: dict) -> dict:
    """Return a decoded profile dict suitable for API responses."""
    decoded = _decode_profile(profile)
    decoded["user_id"] = decoded.get("user_id") or 1
    return decoded


def _public_profile(profile: dict) -> dict:
    """Return export-safe profile fields without raw resume text."""
    decoded = _profile_for_api(profile)
    return {field: decoded.get(field) for field in _PUBLIC_PROFILE_FIELDS}


def _merge_resume_profile(existing: dict | None, parsed: dict, filename: str) -> dict:
    """Merge parser output into the profile without erasing user-only preferences."""
    base = _decode_profile(existing) if existing else {}
    merged = {
        **base,
        "resume_raw_text": parsed.get("raw_text") or base.get("resume_raw_text"),
        "resume_file_path": filename,
        "onboarding_complete": 1,
    }
    for field in _RESUME_PARSED_PROFILE_FIELDS:
        value = parsed.get(field)
        if value:
            merged[field] = value
    return _profile_for_storage(merged)


def _parsed_profile_fields(parsed: dict) -> set[str]:
    """Return visible profile fields populated by the resume parser."""
    return {field for field in _RESUME_PARSED_PROFILE_FIELDS if parsed.get(field)}


def _profile_suggestion(existing: dict, parsed: dict, filename: str) -> tuple[dict | None, list[str]]:
    """Build a user-reviewable profile suggestion and list fields that differ."""
    populated = _parsed_profile_fields(parsed)
    if not populated:
        return None, []

    decoded_existing = _decode_profile(existing)
    merged = _profile_for_api(_merge_resume_profile(existing, parsed, filename))
    changed = []
    for field in sorted(populated):
        if decoded_existing.get(field) != merged.get(field):
            changed.append(field)
    return merged, changed


def _active_resume_for_user(conn, user_id: int) -> Optional[dict]:
    try:
        return get_active_resume(conn, user_id)
    except TypeError:
        return get_active_resume(conn)


def get_profile(user_id: int = 1) -> Optional[dict]:
    """Return the decoded user profile, or None if onboarding hasn't been completed."""
    with db_connection() as conn:
        raw = get_user_profile(conn, user_id)
    return _decode_profile(raw) if raw else None


def update_profile(profile: dict, user_id: int = 1) -> int:
    """Upsert the user profile. Returns the profile row id."""
    with db_connection() as conn:
        existing = get_user_profile(conn, user_id)
        merged = {**(_decode_profile(existing) if existing else {}), **profile}
        return upsert_user_profile(conn, _profile_for_storage(merged), user_id)


def _has_text(value: object) -> bool:
    """Return True when a value has non-whitespace text."""
    return bool(str(value or "").strip())


def _list_len(value: object) -> int:
    """Return list length for profile collections."""
    return len(value) if isinstance(value, list) else 0


def _profile_section(
    section_id: str,
    label: str,
    checks: list[tuple[bool, str, bool]],
) -> dict:
    """Build one completeness section from required/recommended checks."""
    required_checks = [(ok, message) for ok, message, required in checks if required]
    recommended_checks = [(ok, message) for ok, message, required in checks if not required]
    required_passed = sum(1 for ok, _ in required_checks if ok)
    recommended_passed = sum(1 for ok, _ in recommended_checks if ok)
    missing = [message for ok, message, required in checks if not ok and required]
    warnings = [message for ok, message, required in checks if not ok and not required]
    counts_toward_score = bool(required_checks or recommended_passed)
    if required_checks:
        required_score = required_passed / len(required_checks)
        recommended_score = (recommended_passed / len(recommended_checks)) if recommended_checks else 1.0
        score = required_score if missing else 0.85 + (0.15 * recommended_score)
    else:
        score = 1.0 if recommended_passed else 0.0
    return {
        "id": section_id,
        "label": label,
        "score": round(score, 3),
        "complete": not missing,
        "counts_toward_score": counts_toward_score,
        "missing": missing,
        "warnings": warnings,
    }


def validate_profile(user_id: int = 1) -> dict:
    """Return advisory profile validation and completeness scoring."""
    with db_connection() as conn:
        raw = get_user_profile(conn, user_id)
        active_resume = _active_resume_for_user(conn, user_id)

    profile = _profile_for_api(raw or {"user_id": user_id})
    skills = profile.get("skills") or []
    certifications = profile.get("certifications") or []
    work = profile.get("work_experience") or []
    education = profile.get("education") or []
    preferred_titles = profile.get("preferred_titles") or []
    preferred_locations = profile.get("preferred_locations") or []
    bullets = [
        bullet
        for entry in work
        if isinstance(entry, dict)
        for bullet in (entry.get("bullets") or [])
        if _has_text(bullet)
    ]

    sections = [
        _profile_section("identity", "Identity", [
            (_has_text(profile.get("full_name")), "Add your full name.", True),
            (_has_text(profile.get("current_title")), "Add your current or target title.", True),
            (_has_text(profile.get("summary")) and len(str(profile.get("summary")).split()) >= 12, "Add a 1-3 sentence summary.", True),
            (_has_text(profile.get("years_experience")), "Add years of experience.", False),
        ]),
        _profile_section("contact", "Contact", [
            (_has_text(profile.get("email")), "Add an email address.", True),
            (
                _has_text(profile.get("city")) and _has_text(profile.get("province")) and _has_text(profile.get("country")),
                "Add city, province/state, and country.",
                True,
            ),
            (_has_text(profile.get("postal_code")), "Add postal or ZIP code for better location matching.", False),
            (_has_text(profile.get("phone")), "Add a phone number for resume exports.", False),
            (_has_text(profile.get("linkedin_url")), "Add a LinkedIn URL if you use one.", False),
        ]),
        _profile_section("skills", "Skills", [
            # Entries without a usable name are dropped when the profile is
            # normalized, so this count also catches malformed imports.
            (_list_len(skills) >= 3, "Add at least three named skills.", True),
            (any(isinstance(s, dict) and _has_text(s.get("years")) for s in skills), "Add years for important skills.", False),
            (any(isinstance(s, dict) and _has_text(s.get("level")) for s in skills), "Add skill levels for stronger matching context.", False),
        ]),
        _profile_section("work", "Work History", [
            (_list_len(work) >= 1, "Add at least one work history entry.", True),
            (len(bullets) >= 3, "Add at least three evidence bullets across work history.", True),
            (_list_len(work) >= 1 and all(_has_text(e.get("company")) and _has_text(e.get("title")) for e in work if isinstance(e, dict)), "Add title and company for each work entry.", False),
            (any(isinstance(e, dict) and (_has_text(e.get("start")) or _has_text(e.get("end"))) for e in work), "Add dates for work history.", False),
        ]),
        _profile_section("education", "Education", [
            (_list_len(education) >= 1 or _list_len(certifications) >= 1, "Add education or certifications.", False),
            # Only checked once certifications exist, so an empty section still
            # scores 0 instead of passing this check vacuously.
            *([(
                all(_has_text(c.get("issuer")) for c in certifications if isinstance(c, dict)),
                "Add the issuing organization for each certification.",
                False,
            )] if certifications else []),
        ]),
        _profile_section("preferences", "Preferences", [
            (_list_len(preferred_titles) >= 1, "Add at least one preferred job title.", True),
            (_list_len(preferred_locations) >= 1, "Add at least one preferred location.", True),
            (_has_text(profile.get("work_type")), "Choose a work type preference.", False),
        ]),
        _profile_section("resume", "Imported Resume", [
            (active_resume is not None, "Import a resume file.", True),
            (bool(active_resume and int(active_resume.get("word_count") or 0) >= 150), "Import a resume with enough text for reliable matching.", False),
        ]),
    ]
    score_sections = [section for section in sections if section["counts_toward_score"]]
    score = round(sum(section["score"] for section in score_sections) / max(len(score_sections), 1), 3)
    missing_required = [item for section in sections for item in section["missing"]]
    warnings = [item for section in sections for item in section["warnings"]]
    return {
        "score": score,
        "complete": not missing_required and score >= 0.75,
        "sections": sections,
        "missing_required": missing_required,
        "warnings": warnings,
        "next_actions": missing_required[:4] or warnings[:4],
    }


def export_profile(user_id: int = 1) -> dict:
    """Return an exportable JSON profile package."""
    profile = get_profile(user_id)
    if profile is None:
        raise RuntimeError("No profile found.")
    return {
        "schema_version": 1,
        "exported_at": utc_now_iso(),
        "profile": _public_profile(profile),
        "validation": validate_profile(user_id),
    }


def import_profile(profile: dict, user_id: int = 1) -> dict:
    """Import profile JSON into the current user's profile."""
    incoming = profile.get("profile") if "profile" in profile and isinstance(profile.get("profile"), dict) else profile
    cleaned = {field: incoming.get(field) for field in _PUBLIC_PROFILE_FIELDS if field != "user_id"}
    cleaned["onboarding_complete"] = int(cleaned.get("onboarding_complete") or 1)
    update_profile(cleaned, user_id)
    updated = get_profile(user_id)
    return updated or {}


def diff_resumes(left_id: int, right_id: int, user_id: int = 1) -> dict:
    """Return a line-oriented diff between two imported resume versions."""
    with db_connection() as conn:
        left = db_get_resume_by_id(conn, left_id, user_id)
        right = db_get_resume_by_id(conn, right_id, user_id)
    if left is None or right is None:
        raise ValueError("One or both resume versions were not found.")

    left_lines = (left.get("raw_text") or "").splitlines()
    right_lines = (right.get("raw_text") or "").splitlines()
    matcher = difflib.SequenceMatcher(None, left_lines, right_lines, autojunk=False)
    lines = []
    summary = {"added": 0, "removed": 0, "unchanged": 0}
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for text in left_lines[i1:i2]:
                summary["unchanged"] += 1
                if len(lines) < 200:
                    lines.append({"kind": "unchanged", "text": text})
        elif tag == "delete":
            for text in left_lines[i1:i2]:
                summary["removed"] += 1
                if len(lines) < 200:
                    lines.append({"kind": "removed", "text": text})
        elif tag == "insert":
            for text in right_lines[j1:j2]:
                summary["added"] += 1
                if len(lines) < 200:
                    lines.append({"kind": "added", "text": text})
        else:
            for text in left_lines[i1:i2]:
                summary["removed"] += 1
                if len(lines) < 200:
                    lines.append({"kind": "removed", "text": text})
            for text in right_lines[j1:j2]:
                summary["added"] += 1
                if len(lines) < 200:
                    lines.append({"kind": "added", "text": text})

    return {
        "left": {key: left.get(key) for key in ("id", "file_name", "file_type", "word_count", "imported_at", "is_active")},
        "right": {key: right.get(key) for key in ("id", "file_name", "file_type", "word_count", "imported_at", "is_active")},
        "summary": summary,
        "truncated": len(lines) >= 200,
        "lines": lines,
    }


def get_resume(user_id: int = 1) -> Optional[dict]:
    """Return the active imported resume, or None if none has been imported."""
    with db_connection() as conn:
        return _active_resume_for_user(conn, user_id)


def list_resumes(user_id: int = 1) -> list[dict]:
    """Return all imported resumes for a user, newest first."""
    with db_connection() as conn:
        return db_list_resumes(conn, user_id)


def activate_resume(resume_id: int, user_id: int = 1) -> bool:
    """Set a specific resume as active. Returns False if not found."""
    with db_connection() as conn:
        return db_activate_resume(conn, resume_id, user_id)


def delete_resume(resume_id: int, user_id: int = 1) -> dict | None:
    """Hard-delete a resume import without changing profile details."""
    with db_connection() as conn:
        return db_delete_resume(conn, resume_id, user_id)


def import_resume(file_bytes: bytes, filename: str, user_id: int = 1) -> dict:
    """Parse and save an uploaded resume.

    If the user has no profile yet, parser output initializes it. If a profile
    already exists, parsed fields are returned as suggestions for explicit user
    approval instead of overwriting profile data.
    """
    import tempfile
    from candidate_profile.parser import parse_resume_for_profile
    from resume.upload_guard import validate_bytes, UploadValidationError
    from config import settings

    ext = Path(filename).suffix.lower()
    if ext not in {".pdf", ".docx"}:
        raise ValueError(f"Unsupported file type '{ext}'. Upload a PDF or DOCX file.")

    # Content-based safety checks (size cap + magic-byte sniff) — same guard the
    # CLI path uses, so the network-reachable endpoint can't bypass them.
    try:
        validate_bytes(
            file_bytes, ext, max_bytes=settings.resume_max_upload_bytes
        )
    except UploadValidationError as exc:
        raise ValueError(str(exc)) from exc

    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
        tmp.write(file_bytes)
        tmp_path = tmp.name

    try:
        parsed_profile = parse_resume_for_profile(tmp_path)
    finally:
        Path(tmp_path).unlink(missing_ok=True)

    raw_text = parsed_profile.get("raw_text") or ""
    word_count = len(raw_text.split())
    with db_connection() as conn:
        insert_resume(
            conn,
            {
                "source_path": filename,
                "file_name": filename,
                "file_type": ext.lstrip("."),
                "raw_text": raw_text,
                "word_count": word_count,
                "imported_at": utc_now_iso(),
            },
            user_id,
        )
        existing_profile = get_user_profile(conn, user_id)
        profile_updated = False
        profile = None
        profile_suggestion = None
        profile_fields = []
        if existing_profile is None:
            upsert_user_profile(conn, _merge_resume_profile(None, parsed_profile, filename), user_id)
            profile = _profile_for_api(get_user_profile(conn, user_id) or {})
            profile_updated = True
        else:
            profile_suggestion, profile_fields = _profile_suggestion(existing_profile, parsed_profile, filename)
        row = get_active_resume(conn, user_id)
    return {
        "resume": dict(row) if row else {},
        "profile": profile,
        "profile_updated": profile_updated,
        "profile_suggestions": profile_suggestion,
        "profile_fields": profile_fields,
    }


def list_tailoring_history(job_id: int, user_id: int = 1) -> list[dict]:
    """Return all tailored resume summaries for a job, newest first."""
    with db_connection() as conn:
        rows = db_list_tailored_history(conn, job_id, user_id)
    summaries = []
    for row in rows:
        changes = _decode_changes(row.get("changes_made"))
        accepted = sum(1 for change in changes if change.get("status") in {"accepted", "edited"})
        rejected = sum(1 for change in changes if change.get("status") == "rejected")
        flagged = sum(1 for change in changes if change.get("change_type") == "gap_flagged")
        summaries.append({
            **{key: value for key, value in row.items() if key != "changes_made"},
            "change_count": len(changes),
            "accepted_count": accepted,
            "rejected_count": rejected,
            "flagged_count": flagged,
            "preview": _changes_preview(changes),
        })
    return summaries


def _decode_changes(raw: object) -> list[dict]:
    """Return stored tailored bullet changes as a list."""
    if isinstance(raw, list):
        return [change for change in raw if isinstance(change, dict)]
    if isinstance(raw, str) and raw:
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return []
        return [change for change in parsed if isinstance(change, dict)] if isinstance(parsed, list) else []
    return []


def _changes_preview(changes: list[dict], limit: int = 3) -> list[str]:
    """Return short preview text from tailored bullet changes."""
    preview = []
    for change in changes:
        text = change.get("rewritten") or change.get("original")
        if not text:
            continue
        preview.append(str(text).strip())
        if len(preview) >= limit:
            break
    return preview


def _apply_approved_tailored_changes(profile: dict, changes_raw: object) -> dict:
    """Return a profile copy with accepted/edited tailored bullets applied."""
    changes = _decode_changes(changes_raw)
    replacements: dict[str, str] = {}
    for change in changes:
        if change.get("status") not in {"accepted", "edited"}:
            continue
        original = str(change.get("original") or "").strip()
        rewritten = str(change.get("rewritten") or "").strip()
        if original and rewritten:
            replacements[original] = rewritten

    if not replacements:
        return profile

    updated = dict(profile)
    work_experience = []
    for entry in profile.get("work_experience", []) or []:
        if not isinstance(entry, dict):
            work_experience.append(entry)
            continue
        updated_entry = dict(entry)
        updated_entry["bullets"] = [
            replacements.get(str(bullet).strip(), bullet)
            for bullet in (entry.get("bullets") or [])
        ]
        work_experience.append(updated_entry)
    updated["work_experience"] = work_experience
    return updated


def get_tailored_by_id(tailored_id: int, user_id: int = 1) -> Optional[dict]:
    """Return a specific tailored resume record with parsed changes, or None."""
    with db_connection() as conn:
        record = db_get_tailored_by_id(conn, tailored_id, user_id)
    if record is None:
        return None
    out = dict(record)
    out["changes_made"] = _decode_changes(out.get("changes_made"))
    return out


def get_tailored_preview(tailored_id: int, user_id: int = 1) -> Optional[dict]:
    """Return one tailored resume version with parsed changes."""
    record = get_tailored_by_id(tailored_id, user_id)
    if record is None:
        return None
    return {
        "id": record["id"],
        "job_id": record["job_id"],
        "user_id": record["user_id"],
        "created_at": record.get("created_at"),
        "has_unapproved": record.get("has_unapproved"),
        "exported_at": record.get("exported_at"),
        "export_path": record.get("export_path"),
        "archived_at": record.get("archived_at"),
        "changes": record.get("changes_made", []),
    }


def archive_tailored_version(tailored_id: int, user_id: int = 1, cleanup_outputs: bool = False) -> bool:
    """Soft-archive one tailored resume version, optionally deleting generated files."""
    with db_connection() as conn:
        ok = db_archive_tailored_resume(conn, tailored_id, user_id)
    if ok and cleanup_outputs:
        cleanup_source_artifacts(user_id, "tailored_resumes", tailored_id)
    return ok


def get_gaps(job_id: int, user_id: int = 1) -> dict:
    """
    Run keyword gap analysis between the active resume and a job posting.

    Raises:
        ValueError: If the job is not found.
        RuntimeError: If no resume has been imported.
    """
    with db_connection() as conn:
        job = get_job_by_id(conn, job_id)
        resume = _active_resume_for_user(conn, user_id)

    if job is None:
        raise ValueError(f"Job ID {job_id} not found.")
    if resume is None:
        raise RuntimeError("No active resume found. Import one with: resume import <path>")

    resume_text = resume.get("raw_text", "")
    job_text = _job_description(job) + " " + (job.get("title") or "")
    return analyze_gap(resume_text, job_text)


def get_tailor_draft(job_id: int, user_id: int = 1) -> dict:
    """
    Build a rule-based tailoring draft for a job (no LLM, no DB write).

    Raises:
        ValueError: If the job is not found.
        RuntimeError: If no resume has been imported.
    """
    with db_connection() as conn:
        job = get_job_by_id(conn, job_id)
        resume = _active_resume_for_user(conn, user_id)

    if job is None:
        raise ValueError(f"Job ID {job_id} not found.")
    if resume is None:
        raise RuntimeError("No active resume found. Import one with: resume import <path>")

    return build_tailor_draft(
        resume_text=resume.get("raw_text", ""),
        job_title=job.get("title", ""),
        company=job.get("company"),
        job_text=_job_description(job),
    )


def export_draft(job_id: int, user_id: int = 1) -> Path:
    """
    Build a rule-based draft and export it as a DOCX report. No LLM, no approval needed.

    Raises:
        ValueError: If the job is not found.
        RuntimeError: If no resume has been imported.
    """
    with db_connection() as conn:
        job = get_job_by_id(conn, job_id)
        resume = _active_resume_for_user(conn, user_id)

    if job is None:
        raise ValueError(f"Job ID {job_id} not found.")
    if resume is None:
        raise RuntimeError("No active resume found. Import one with: resume import <path>")

    draft = build_tailor_draft(
        resume_text=resume.get("raw_text", ""),
        job_title=job.get("title", ""),
        company=job.get("company"),
        job_text=_job_description(job),
    )

    from resume.exporter import export_tailor_draft_docx
    output_dir = OUTPUT_DIR / "resume_drafts"
    path = export_tailor_draft_docx(draft, resume.get("raw_text", ""), job, output_dir)
    with db_connection() as conn:
        record_generated_artifact(
            conn,
            user_id=user_id,
            artifact_type="resume_draft",
            source_table="raw_jobs",
            source_id=job_id,
            job_id=job_id,
            file_path=path,
            mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
    return path


def tailor_with_llm(job_id: int, user_id: int = 1) -> dict:
    """
    Run LLM-powered bullet rewriting for a job and save the result to tailored_resumes.

    The caller is responsible for running the approval flow before exporting.

    Raises:
        ValueError: If the job is not found.
        RuntimeError: If no resume imported, no profile found, or API key missing.
    """
    if not llm_available():
        raise RuntimeError(
            "ANTHROPIC_API_KEY is not set. Add it to your .env file before tailoring."
        )

    with db_connection() as conn:
        job = get_job_by_id(conn, job_id)
        resume = _active_resume_for_user(conn, user_id)
        profile = get_user_profile(conn, user_id)

    if job is None:
        raise ValueError(f"Job ID {job_id} not found.")
    if resume is None:
        raise RuntimeError("No active resume found. Import one with: resume import <path>")
    if profile is None:
        raise RuntimeError("No user profile found. Run: profile setup")
    job_description = _job_description(job)

    decoded = _decode_profile(profile)
    bullets = []
    for exp in decoded.get("work_experience", []):
        bullets.extend(exp.get("bullets", []))

    from resume.tailor import tailor_bullets
    changes = tailor_bullets(
        bullets=bullets,
        job_title=job.get("title", ""),
        job_text=job_description,
    )

    gap = analyze_gap(resume.get("raw_text", ""), job_description)

    from resume.approval import has_unapproved_critical
    has_unapproved = has_unapproved_critical(changes)

    with db_connection() as conn:
        save_tailored_resume(conn, job_id, changes, has_unapproved, gap_report=gap, user_id=user_id)

    return {"job_id": job_id, "changes": changes, "gap": gap, "has_unapproved": has_unapproved}


def get_tailored_bullets(job_id: int, user_id: int = 1) -> Optional[dict]:
    """Return the most recent tailored resume record with parsed changes, or None."""
    with db_connection() as conn:
        record = get_tailored_resume(conn, job_id, user_id)
    if record is None:
        return None
    out = dict(record)
    changes = out.get("changes_made")
    if isinstance(changes, str) and changes:
        try:
            out["changes_made"] = json.loads(changes)
        except json.JSONDecodeError:
            out["changes_made"] = []
    elif changes is None:
        out["changes_made"] = []
    return out


def update_bullet(
    job_id: int,
    index: int,
    status: str,
    edited_text: Optional[str] = None,
    user_id: int = 1,
) -> bool:
    """
    Update one bullet's status in tailored_resumes.changes_made.
    Recalculates has_unapproved after update. Returns False if record/index missing.

    status: 'accepted' | 'rejected' | 'edited' | 'skipped'
    """
    valid_statuses = {"accepted", "rejected", "edited", "skipped", "flagged"}
    if status not in valid_statuses:
        raise ValueError(f"Invalid status '{status}'. Use: {', '.join(sorted(valid_statuses))}")

    with db_connection() as conn:
        record = get_tailored_resume(conn, job_id, user_id)
        if record is None:
            return False

        changes_raw = record.get("changes_made")
        if isinstance(changes_raw, str) and changes_raw:
            try:
                changes = json.loads(changes_raw)
            except json.JSONDecodeError:
                changes = []
        else:
            changes = list(changes_raw) if changes_raw else []

        if not isinstance(changes, list) or index < 0 or index >= len(changes):
            return False

        bullet = dict(changes[index])
        bullet["status"] = status
        if status == "edited" and edited_text is not None:
            bullet["rewritten"] = edited_text.strip()
        changes[index] = bullet

        critical_types = {"reframed", "strengthened", "quantified"}
        has_unapproved = any(
            c.get("change_type") in critical_types and c.get("status") not in {"accepted", "rejected", "edited"}
            for c in changes
        )

        update_tailored_resume_changes(conn, record["id"], json.dumps(changes), int(has_unapproved))

    return True


def export(job_id: int, fmt: str = "docx", user_id: int = 1, tailored_id: int | None = None) -> Path:
    """
    Export a tailored resume for a job in the requested format.

    fmt: 'docx' | 'pdf' | 'tex' | 'ats' | 'all'
    'all' produces a zip archive containing all four formats.

    Raises:
        ValueError: If format is invalid or job not found.
        RuntimeError: If the tailored resume hasn't been approved yet.
    """
    valid_formats = {"docx", "pdf", "tex", "ats", "all"}
    if fmt not in valid_formats:
        raise ValueError(f"Invalid format '{fmt}'. Use one of: {', '.join(sorted(valid_formats))}")

    with db_connection() as conn:
        job = get_job_by_id(conn, job_id)
        if tailored_id is not None:
            tailored = db_get_tailored_by_id(conn, tailored_id, user_id)
        else:
            tailored = get_tailored_resume(conn, job_id, user_id)
        profile = get_user_profile(conn, user_id)

    if job is None:
        raise ValueError(f"Job ID {job_id} not found.")
    if tailored is None:
        raise RuntimeError(f"No tailored resume found for job {job_id}. Run tailor first.")
    if int(tailored.get("job_id", job_id)) != int(job_id):
        raise RuntimeError("Selected tailored resume version does not belong to this job.")
    if tailored.get("has_unapproved"):
        raise RuntimeError("Export blocked: unapproved critical changes remain. Complete the approval flow first.")
    if profile is None:
        raise RuntimeError("No user profile found. Run: profile setup")

    decoded_profile = _apply_approved_tailored_changes(
        _decode_profile(profile),
        tailored.get("changes_made"),
    )
    output_dir = OUTPUT_DIR / "resume_approved"

    from resume.exporter import (
        export_resume_all,
        export_resume_ats_txt,
        export_resume_docx,
        export_resume_pdf,
        export_resume_tex,
    )

    if fmt == "docx":
        path = export_resume_docx(decoded_profile, job_id, output_dir)
    elif fmt == "pdf":
        path = export_resume_pdf(decoded_profile, job_id, output_dir)
    elif fmt == "tex":
        path = export_resume_tex(decoded_profile, job_id, output_dir)
    elif fmt == "ats":
        path = export_resume_ats_txt(decoded_profile, job_id, output_dir)
    else:
        # fmt == "all": export all formats and zip them
        import zipfile
        from resume.exporter import _timestamp, _safe_name
        paths = export_resume_all(decoded_profile, job_id, output_dir)
        zip_name = f"resume_all_{_safe_name(str(job_id))}_{_timestamp()}.zip"
        path = output_dir / zip_name
        output_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            for p in paths:
                zf.write(p, p.name)

    with db_connection() as conn:
        mark_tailored_resume_exported(conn, int(tailored["id"]), str(path))
        record_generated_artifact(
            conn,
            user_id=user_id,
            artifact_type="resume_export",
            source_table="tailored_resumes",
            source_id=int(tailored["id"]),
            job_id=job_id,
            file_path=path,
            mime_type={
                "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "pdf": "application/pdf",
                "tex": "application/x-tex",
                "ats": "text/plain",
                "all": "application/zip",
            }[fmt],
        )
    return path
