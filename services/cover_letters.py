"""
services/cover_letters.py — cover letter generation, approval, and export.

Uses the configured Claude Sonnet model. Never fabricates experience — letter content is
grounded only in the user profile and the job posting.
"""
import json
import logging
from pathlib import Path
from typing import Optional

from candidate_profile.fields import skill_names as profile_skill_names
from config import get_settings, settings as _settings
from db.database import db_connection, utc_now_iso
from db.repositories import cover_letters as cl_repo
from db.repositories.jobs import get_job_by_id
from db.repositories.resume import get_user_profile, list_cover_letters_for_job, record_generated_artifact
from services.generated_outputs import cleanup_source_artifacts

logger = logging.getLogger(__name__)

OUTPUT_DIR = Path("outputs/cover_letters")
_JSON_PROFILE_FIELDS = ("skills", "work_experience", "education", "certifications")
MAX_JOB_DESCRIPTION_WORDS = _settings.cover_letter_max_job_description_words
MAX_PROFILE_BULLETS = _settings.cover_letter_max_profile_bullets

_SYSTEM_PROMPT = """\
You are a professional cover letter writer helping a job seeker apply to a role.

CRITICAL RULES:
1. Only reference skills, experience, and achievements present in the provided profile.
2. Never invent metrics, companies, tools, or responsibilities not in the profile.
3. Write in first person, professional tone. No generic filler like "I am a results-driven professional."
4. Three paragraphs: (1) why this role + company, (2) relevant evidence from profile, (3) closing.
5. Target length: 250–320 words. No salutation header or signature — return body only.\
"""


def _decode_profile(raw: dict) -> dict:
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
    return profile


def _build_prompt(profile: dict, job: dict) -> str:
    name = profile.get("full_name") or "the applicant"
    title = profile.get("current_title") or "professional"
    summary = profile.get("summary") or ""
    yoe = profile.get("years_experience")
    skill_names = profile_skill_names(profile.get("skills", []), limit=10)

    bullets: list[str] = []
    for exp in profile.get("work_experience", [])[:2]:
        bullets.extend(exp.get("bullets", [])[:3])
    bullets = bullets[:MAX_PROFILE_BULLETS]
    description = _truncate_words(job.get("description") or "", MAX_JOB_DESCRIPTION_WORDS)

    profile_block = "\n".join(filter(None, [
        f"Name: {name}",
        f"Current title: {title}",
        f"Years of experience: {yoe}" if yoe else "",
        f"Summary: {summary}" if summary else "",
        f"Key skills: {', '.join(skill_names)}" if skill_names else "",
        "Recent experience bullets:\n" + "\n".join(f"  - {b}" for b in bullets[:6]) if bullets else "",
    ]))

    job_block = "\n".join(filter(None, [
        f"Job title: {job.get('title') or '—'}",
        f"Company: {job.get('company') or '—'}",
        f"Description excerpt:\n{description or 'Not provided'}",
    ]))

    return f"CANDIDATE PROFILE:\n{profile_block}\n\nTARGET JOB:\n{job_block}"


def _truncate_words(value: str, max_words: int) -> str:
    """Return text capped to a word budget."""
    words = str(value or "").split()
    if len(words) <= max_words:
        return " ".join(words)
    return " ".join(words[:max_words]) + " ... [truncated]"


def _unique_export_path(output_dir: Path, job_id: int) -> Path:
    """Return a collision-proof cover-letter export path."""
    from resume.exporter import _timestamp, _unique_path

    output_dir.mkdir(parents=True, exist_ok=True)
    return _unique_path(output_dir / f"cover_letter_job{job_id}_{_timestamp()}.docx")


def is_available() -> bool:
    """Return True if the Anthropic API key is set."""
    return bool(get_settings().anthropic_api_key)


def generate(job_id: int, user_id: int = 1) -> dict:
    """
    Generate a cover letter for a job using the configured Claude Sonnet model.

    Saves the result to cover_letters and returns the record.

    Raises:
        RuntimeError: If API key missing, no profile, or no job found.
        ValueError: If job not found.
    """
    current_settings = get_settings()
    api_key = current_settings.anthropic_api_key
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY is not set.")

    with db_connection() as conn:
        job = get_job_by_id(conn, job_id)
        profile_raw = get_user_profile(conn, user_id)

    if job is None:
        raise ValueError(f"Job ID {job_id} not found.")
    if profile_raw is None:
        raise RuntimeError("No user profile found. Run: profile setup")
    if len((job.get("description") or "").split()) < 8:
        raise RuntimeError("Job description is too short to generate a safe cover letter.")

    profile = _decode_profile(profile_raw)
    user_message = _build_prompt(profile, job)

    try:
        from anthropic import Anthropic
        client = Anthropic(api_key=api_key)
    except ImportError as exc:
        raise RuntimeError("anthropic package not installed.") from exc

    try:
        response = client.messages.create(
            model=current_settings.claude_resume_model,
            max_tokens=current_settings.cover_letter_max_tokens,
            system=_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message}],
        )
        content = response.content[0].text.strip()
    except Exception as exc:
        logger.warning("Cover-letter LLM generation failed for job_id=%s: %s", job_id, exc)
        raise RuntimeError("Cover letter generation failed. Check API key, rate limits, or try again later.") from exc

    if len(content.split()) < 40:
        raise RuntimeError("Cover letter generation returned incomplete content. Try again later.")

    now = utc_now_iso()
    with db_connection() as conn:
        letter_id = cl_repo.insert_cover_letter(conn, user_id, job_id, content)

    logger.info("Generated cover letter id=%d for job_id=%d", letter_id, job_id)
    return {"id": letter_id, "job_id": job_id, "user_id": user_id,
            "content": content, "approved": 0, "created_at": now}


def list_history(job_id: int, user_id: int = 1) -> list[dict]:
    """Return all cover letter versions for a job, newest first."""
    with db_connection() as conn:
        return list_cover_letters_for_job(conn, job_id, user_id)


def get(job_id: int, user_id: int = 1) -> Optional[dict]:
    """Return the most recent cover letter for a job, or None."""
    with db_connection() as conn:
        return cl_repo.get_cover_letter(conn, job_id, user_id)


def get_by_id(letter_id: int, user_id: int = 1) -> Optional[dict]:
    """Return a cover letter by its ID, or None."""
    with db_connection() as conn:
        return cl_repo.get_cover_letter_by_id(conn, letter_id, user_id)


def approve(letter_id: int, user_id: int = 1) -> bool:
    """Mark a cover letter as approved. Returns True on success."""
    with db_connection() as conn:
        return cl_repo.approve_cover_letter(conn, letter_id, user_id)


def update_content(letter_id: int, content: str, user_id: int = 1) -> bool:
    """Replace the letter body (user edits before approval)."""
    if not content.strip():
        raise ValueError("Cover letter content cannot be empty.")
    with db_connection() as conn:
        return cl_repo.update_cover_letter_content(conn, letter_id, content, user_id)


def archive(letter_id: int, user_id: int = 1, cleanup_outputs: bool = False) -> bool:
    """Soft-archive one cover letter version, optionally deleting generated files."""
    with db_connection() as conn:
        ok = cl_repo.archive_cover_letter(conn, letter_id, user_id)
    if ok and cleanup_outputs:
        cleanup_source_artifacts(user_id, "cover_letters", letter_id)
    return ok


def export_letter(letter_id: int, user_id: int = 1) -> Path:
    """
    Export an approved cover letter as DOCX.

    Raises:
        RuntimeError: If letter not found or not approved.
    """
    letter = get_by_id(letter_id, user_id)
    if letter is None:
        raise RuntimeError(f"Cover letter ID {letter_id} not found.")
    if not letter["approved"]:
        raise RuntimeError("Export blocked: cover letter has not been approved yet.")

    try:
        from docx import Document
    except ImportError as exc:
        raise RuntimeError("python-docx is required for DOCX export.") from exc

    path = _unique_export_path(OUTPUT_DIR, int(letter["job_id"]))

    doc = Document()
    doc.add_heading("Cover Letter", level=1)
    for para in letter["content"].split("\n\n"):
        if para.strip():
            doc.add_paragraph(para.strip())
    doc.save(str(path))

    with db_connection() as conn:
        exported_at = utc_now_iso()
        cl_repo.mark_cover_letter_exported(conn, letter_id, exported_at, path, user_id)
        record_generated_artifact(
            conn,
            user_id=user_id,
            artifact_type="cover_letter",
            source_table="cover_letters",
            source_id=letter_id,
            job_id=int(letter["job_id"]),
            file_path=path,
            mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )

    return path
