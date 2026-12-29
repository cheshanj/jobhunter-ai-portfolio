"""
db/repositories/resume.py — Resume and tailoring data access layer.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def insert_resume(conn: sqlite3.Connection, resume: dict, user_id: int = 1) -> int:
    """Insert an imported resume and mark older imports inactive."""
    resume = {**resume, "user_id": user_id}
    conn.execute("UPDATE resumes SET is_active = 0 WHERE user_id = ?", (user_id,))
    cursor = conn.execute(
        """INSERT INTO resumes (
            user_id, source_path, file_name, file_type, raw_text,
            word_count, imported_at, is_active
        ) VALUES (
            :user_id, :source_path, :file_name, :file_type, :raw_text,
            :word_count, :imported_at, 1
        )""",
        resume,
    )
    conn.commit()
    return cursor.lastrowid


def get_active_resume(conn: sqlite3.Connection, user_id: int = 1) -> dict | None:
    """Return the active resume import, if one exists."""
    row = conn.execute(
        "SELECT * FROM resumes WHERE user_id = ? AND is_active = 1 ORDER BY imported_at DESC LIMIT 1",
        (user_id,),
    ).fetchone()
    return dict(row) if row else None


def list_resumes(conn: sqlite3.Connection, user_id: int = 1) -> list[dict]:
    """Return all imported resumes for a user, newest first."""
    rows = conn.execute(
        "SELECT id, file_name, file_type, word_count, imported_at, is_active FROM resumes WHERE user_id = ? ORDER BY imported_at DESC",
        (user_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def get_resume_by_id(conn: sqlite3.Connection, resume_id: int, user_id: int = 1) -> dict | None:
    """Return one imported resume with raw text for a user."""
    row = conn.execute(
        "SELECT * FROM resumes WHERE id = ? AND user_id = ?",
        (resume_id, user_id),
    ).fetchone()
    return dict(row) if row else None


def activate_resume(conn: sqlite3.Connection, resume_id: int, user_id: int = 1) -> bool:
    """Set a specific resume as active, deactivating all others. Returns False if not found."""
    row = conn.execute(
        "SELECT id FROM resumes WHERE id = ? AND user_id = ?", (resume_id, user_id)
    ).fetchone()
    if not row:
        return False
    conn.execute("UPDATE resumes SET is_active = 0 WHERE user_id = ?", (user_id,))
    conn.execute("UPDATE resumes SET is_active = 1 WHERE id = ? AND user_id = ?", (resume_id, user_id))
    conn.commit()
    return True


def delete_resume(conn: sqlite3.Connection, resume_id: int, user_id: int = 1) -> dict | None:
    """Hard-delete a resume import and promote the newest remaining resume if needed."""
    row = conn.execute(
        "SELECT id, is_active FROM resumes WHERE id = ? AND user_id = ?", (resume_id, user_id)
    ).fetchone()
    if not row:
        return None

    was_active = bool(row["is_active"])
    conn.execute("DELETE FROM resumes WHERE id = ? AND user_id = ?", (resume_id, user_id))
    next_active_id = None

    if was_active:
        next_row = conn.execute(
            """SELECT id FROM resumes
               WHERE user_id = ?
               ORDER BY imported_at DESC, id DESC
               LIMIT 1""",
            (user_id,),
        ).fetchone()
        if next_row:
            next_active_id = int(next_row["id"])
            conn.execute(
                "UPDATE resumes SET is_active = CASE WHEN id = ? THEN 1 ELSE 0 END WHERE user_id = ?",
                (next_active_id, user_id),
            )

    conn.commit()
    return {"deleted": True, "next_active_id": next_active_id}


def save_tailored_resume(
    conn: sqlite3.Connection,
    job_id: int,
    changes_made: list,
    has_unapproved: bool,
    gap_report: dict | None = None,
    user_id: int = 1,
) -> int:
    """Insert a tailored-resume record for a job. Returns row id."""
    now = _now()
    cursor = conn.execute(
        """INSERT INTO tailored_resumes
               (user_id, job_id, created_at, changes_made, gap_report, has_unapproved)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (
            user_id,
            job_id,
            now,
            json.dumps(changes_made),
            json.dumps(gap_report) if gap_report is not None else None,
            int(has_unapproved),
        ),
    )
    conn.commit()
    return cursor.lastrowid


def get_tailored_resume(
    conn: sqlite3.Connection, job_id: int, user_id: int = 1
) -> dict | None:
    """Return the most recent tailored resume record for a job, or None."""
    row = conn.execute(
        """SELECT * FROM tailored_resumes
           WHERE user_id = ? AND job_id = ?
           ORDER BY id DESC LIMIT 1""",
        (user_id, job_id),
    ).fetchone()
    return dict(row) if row else None


def mark_tailored_resume_exported(
    conn: sqlite3.Connection,
    tailored_id: int,
    export_path: str,
) -> None:
    """Record the export path and timestamp on a tailored_resumes row."""
    now = _now()
    conn.execute(
        "UPDATE tailored_resumes SET exported_at = ?, export_path = ? WHERE id = ?",
        (now, export_path, tailored_id),
    )
    conn.commit()


def record_generated_artifact(
    conn: sqlite3.Connection,
    *,
    user_id: int,
    artifact_type: str,
    file_path: str | Path,
    source_table: str | None = None,
    source_id: int | None = None,
    job_id: int | None = None,
    mime_type: str | None = None,
) -> int:
    """Create or refresh ownership metadata for a generated file."""
    path = Path(file_path).resolve()
    size = path.stat().st_size if path.exists() else 0
    now = _now()
    cursor = conn.execute(
        """INSERT INTO generated_artifacts
               (user_id, artifact_type, source_table, source_id, job_id,
                file_path, file_name, mime_type, file_size, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(file_path) DO UPDATE SET
                user_id = excluded.user_id,
                artifact_type = excluded.artifact_type,
                source_table = excluded.source_table,
                source_id = excluded.source_id,
                job_id = excluded.job_id,
                file_name = excluded.file_name,
                mime_type = excluded.mime_type,
                file_size = excluded.file_size,
                deleted_at = NULL""",
        (
            user_id,
            artifact_type,
            source_table,
            source_id,
            job_id,
            str(path),
            path.name,
            mime_type,
            size,
            now,
        ),
    )
    conn.commit()
    if cursor.lastrowid:
        return int(cursor.lastrowid)
    row = conn.execute(
        "SELECT id FROM generated_artifacts WHERE file_path = ?", (str(path),)
    ).fetchone()
    return int(row["id"]) if row else 0


def list_generated_artifacts(
    conn: sqlite3.Connection, user_id: int, include_deleted: bool = False
) -> list[dict]:
    """Return generated artifact metadata for one user."""
    where = "user_id = ?"
    if not include_deleted:
        where += " AND deleted_at IS NULL"
    rows = conn.execute(
        f"""SELECT id, artifact_type, source_table, source_id, job_id, file_path,
                   file_name, mime_type, file_size, created_at, downloaded_at, deleted_at
            FROM generated_artifacts
            WHERE {where}
            ORDER BY created_at DESC""",
        (user_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def list_generated_artifacts_for_source(
    conn: sqlite3.Connection,
    user_id: int,
    source_table: str,
    source_id: int,
    include_deleted: bool = False,
) -> list[dict]:
    """Return generated artifacts for one owned source record."""
    where = "user_id = ? AND source_table = ? AND source_id = ?"
    if not include_deleted:
        where += " AND deleted_at IS NULL"
    rows = conn.execute(
        f"""SELECT id, artifact_type, source_table, source_id, job_id, file_path,
                   file_name, mime_type, file_size, created_at, downloaded_at, deleted_at
            FROM generated_artifacts
            WHERE {where}
            ORDER BY created_at DESC""",
        (user_id, source_table, source_id),
    ).fetchall()
    return [dict(row) for row in rows]


def generated_artifact_stats(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """Return active generated artifact counts and sizes grouped by type."""
    rows = conn.execute(
        """SELECT artifact_type, COUNT(*) AS count, COALESCE(SUM(file_size), 0) AS bytes
           FROM generated_artifacts
           WHERE user_id = ? AND deleted_at IS NULL
           GROUP BY artifact_type
           ORDER BY artifact_type""",
        (user_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def mark_generated_artifacts_deleted(
    conn: sqlite3.Connection, artifact_ids: list[int], *, commit: bool = True
) -> None:
    """Soft-delete artifact metadata after the backing files are removed."""
    if not artifact_ids:
        return
    now = _now()
    placeholders = ",".join("?" for _ in artifact_ids)
    conn.execute(
        f"UPDATE generated_artifacts SET deleted_at = ? WHERE id IN ({placeholders})",
        (now, *artifact_ids),
    )
    if commit:
        conn.commit()


def get_user_profile(conn: sqlite3.Connection, user_id: int = 1) -> dict | None:
    """Return the user profile, or None if onboarding hasn't been run."""
    row = conn.execute(
        "SELECT * FROM user_profiles WHERE user_id = ? ORDER BY id DESC LIMIT 1",
        (user_id,),
    ).fetchone()
    return dict(row) if row else None


def upsert_user_profile(conn: sqlite3.Connection, profile: dict, user_id: int = 1) -> int:
    """Insert or update user profile. Returns profile id."""
    now = _now()
    conn.execute(
        "INSERT OR IGNORE INTO users (id, created_at, updated_at) VALUES (?, ?, ?)",
        (user_id, now, now),
    )
    existing = conn.execute(
        "SELECT id FROM user_profiles WHERE user_id = ?", (user_id,)
    ).fetchone()
    profile = {**profile, "user_id": user_id, "updated_at": now}
    if existing:
        conn.execute(
            """UPDATE user_profiles SET
                full_name=:full_name, email=:email, phone=:phone,
                phone_country_code=:phone_country_code,
                city=:city, province=:province, country=:country,
                postal_code=:postal_code, linkedin_url=:linkedin_url,
                current_title=:current_title, years_experience=:years_experience,
                summary=:summary, preferred_titles=:preferred_titles,
                salary_min=:salary_min, salary_max=:salary_max,
                work_type=:work_type, preferred_locations=:preferred_locations,
                skills=:skills, work_experience=:work_experience,
                education=:education, certifications=:certifications,
                resume_raw_text=:resume_raw_text, resume_file_path=:resume_file_path,
                onboarding_complete=:onboarding_complete, updated_at=:updated_at
            WHERE user_id=:user_id""",
            profile,
        )
        conn.commit()
        return existing[0]
    if "created_at" not in profile:
        profile["created_at"] = now
    cursor = conn.execute(
        """INSERT INTO user_profiles (
            user_id, full_name, email, phone, phone_country_code,
            city, province, country, postal_code, linkedin_url,
            current_title, years_experience, summary, preferred_titles,
            salary_min, salary_max, work_type, preferred_locations,
            skills, work_experience, education, certifications,
            resume_raw_text, resume_file_path, onboarding_complete,
            created_at, updated_at
        ) VALUES (
            :user_id, :full_name, :email, :phone, :phone_country_code,
            :city, :province, :country, :postal_code, :linkedin_url,
            :current_title, :years_experience, :summary, :preferred_titles,
            :salary_min, :salary_max, :work_type, :preferred_locations,
            :skills, :work_experience, :education, :certifications,
            :resume_raw_text, :resume_file_path, :onboarding_complete,
            :created_at, :updated_at
        )""",
        profile,
    )
    conn.commit()
    return cursor.lastrowid


def update_tailored_resume_changes(
    conn: sqlite3.Connection,
    tailored_id: int,
    changes_json: str,
    has_unapproved: int,
) -> bool:
    """Update bullet changes and approval state on a tailored resume. Returns True on success."""
    cur = conn.execute(
        "UPDATE tailored_resumes SET changes_made = ?, has_unapproved = ? WHERE id = ?",
        (changes_json, has_unapproved, tailored_id),
    )
    conn.commit()
    return cur.rowcount > 0


def list_tailored_resumes_for_job(
    conn: sqlite3.Connection, job_id: int, user_id: int = 1
) -> list[dict]:
    """Return all tailored resume versions for a job, newest first."""
    rows = conn.execute(
        """SELECT id, job_id, user_id, created_at, has_unapproved, exported_at, export_path,
                  archived_at, changes_made
           FROM tailored_resumes
           WHERE user_id = ? AND job_id = ?
           ORDER BY id DESC""",
        (user_id, job_id),
    ).fetchall()
    return [dict(r) for r in rows]


def get_tailored_resume_by_id(
    conn: sqlite3.Connection, tailored_id: int, user_id: int = 1
) -> dict | None:
    """Return a specific tailored resume record by its ID, or None."""
    row = conn.execute(
        "SELECT * FROM tailored_resumes WHERE id = ? AND user_id = ?",
        (tailored_id, user_id),
    ).fetchone()
    return dict(row) if row else None


def archive_tailored_resume(
    conn: sqlite3.Connection, tailored_id: int, user_id: int = 1
) -> bool:
    """Soft-archive a tailored resume version. Returns True on success."""
    cur = conn.execute(
        "UPDATE tailored_resumes SET archived_at = ? WHERE id = ? AND user_id = ?",
        (_now(), tailored_id, user_id),
    )
    conn.commit()
    return cur.rowcount > 0


def list_cover_letters_for_job(
    conn: sqlite3.Connection, job_id: int, user_id: int = 1
) -> list[dict]:
    """Return all cover letter versions for a job, newest first."""
    rows = conn.execute(
        """SELECT id, job_id, user_id, created_at, approved, exported_at, export_path,
                  archived_at, substr(content, 1, 240) AS excerpt
           FROM cover_letters
           WHERE user_id = ? AND job_id = ?
           ORDER BY id DESC""",
        (user_id, job_id),
    ).fetchall()
    return [dict(r) for r in rows]


def set_application_attachments(
    conn: sqlite3.Connection,
    job_id: int,
    user_id: int,
    tailored_resume_id: int | None,
    cover_letter_id: int | None,
) -> bool:
    """Link a tailored resume and/or cover letter to an applied job. Returns False if not tracked."""
    row = conn.execute(
        "SELECT id FROM applied_jobs WHERE job_id = ? AND user_id = ?",
        (job_id, user_id),
    ).fetchone()
    if row is None:
        return False
    conn.execute(
        """UPDATE applied_jobs SET tailored_resume_id = ?, cover_letter_id = ?, updated_at = ?
           WHERE job_id = ? AND user_id = ?""",
        (tailored_resume_id, cover_letter_id, _now(), job_id, user_id),
    )
    conn.commit()
    return True
