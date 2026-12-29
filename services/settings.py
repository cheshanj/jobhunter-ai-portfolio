"""services/settings.py — Settings, privacy, audit, backup, and ops business logic."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import tempfile
import threading
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from config import settings as app_settings
from db import database as database_module
from db.database import backup_database, db_connection, init_db, utc_now_iso
from db.repositories import jobs as jobs_repo
from db.repositories import resume as resume_repo
from db.repositories import settings as settings_repo
from relevance import model_loader as relevance_model_loader
from scam import ml_scorer


MAX_RESTORE_BYTES = 256 * 1024 * 1024
_RESTORE_LOCK = threading.Lock()
_REQUIRED_RESTORE_SCHEMA: dict[str, set[str]] = {
    "users": {"id", "email", "role", "is_active"},
    "raw_jobs": {"id", "title", "source_board", "hash"},
    "search_profiles": {"id", "user_id", "name"},
    "resumes": {"id", "user_id", "raw_text"},
    "privacy_settings": {"user_id", "retention_days", "generated_retention_days"},
    "user_profiles": {"id", "user_id"},
    "generated_artifacts": {"id", "user_id", "file_path"},
}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _sha256(path: Path) -> str:
    """Return SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _allowed_output_root() -> Path:
    """Return the canonical outputs directory."""
    return (Path.cwd() / "outputs").resolve()


# ── Status ────────────────────────────────────────────────────────────────────

def get_api_status() -> dict[str, Any]:
    """Return deployment readiness status derived from config.settings."""
    provider_status = {
        "google":    bool(app_settings.google_client_id and app_settings.google_client_secret),
        "apple":     bool(app_settings.apple_client_id and app_settings.apple_client_secret),
        "microsoft": bool(app_settings.microsoft_client_id and app_settings.microsoft_client_secret),
        "linkedin":  bool(app_settings.linkedin_client_id and app_settings.linkedin_client_secret),
    }
    auth_secret = app_settings.auth_secret_key
    auth_secret_strong = bool(
        auth_secret
        and auth_secret != "dev-only-change-me"
        and len(auth_secret) >= 32
    )
    auth_base_url_set = app_settings.auth_base_url != "http://localhost:8000"
    auth_base_url_localhost_in_prod = (
        app_settings.public_deployment_enabled
        and "localhost" in app_settings.auth_base_url
    )
    auth_cookie_secure = app_settings.auth_cookie_secure
    cors_origins = {
        origin.strip()
        for origin in app_settings.cors_allow_origins.split(",")
        if origin.strip()
    }
    cors_explicit = bool(cors_origins) and "*" not in cors_origins and cors_origins != {
        "http://localhost:5173"
    }
    public_private = not app_settings.public_deployment_enabled
    private_owner_restricted = bool(app_settings.private_owner_email)
    smtp_configured = bool(app_settings.smtp_host and app_settings.smtp_from)
    postgres_configured = app_settings.database_url.startswith(("postgres://", "postgresql://"))
    # The application data path still uses sqlite3 connections and SQLite SQL.
    # A PostgreSQL URL alone is therefore configuration intent, not runtime support.
    postgres_supported = False

    base_url = app_settings.auth_base_url.rstrip("/")
    callback_urls = {
        provider: f"{base_url}/api/v1/auth/{provider}/callback"
        for provider in provider_status
    }

    readiness: list[str] = []
    if not auth_secret_strong:
        readiness.append("Set a strong AUTH_SECRET_KEY with at least 32 characters.")
    if not auth_base_url_set:
        readiness.append("Set AUTH_BASE_URL to the deployed origin.")
    if auth_base_url_localhost_in_prod:
        readiness.append(
            "AUTH_BASE_URL contains 'localhost' but PUBLIC_DEPLOYMENT_ENABLED is true — "
            "set AUTH_BASE_URL to the public production origin."
        )
    if not auth_cookie_secure:
        readiness.append("Set AUTH_COOKIE_SECURE=true for production HTTPS.")
    if not cors_explicit:
        readiness.append(
            "Set CORS_ALLOW_ORIGINS to explicit production origins; wildcard origins are "
            "not allowed with authenticated credentialed requests."
        )
    if not provider_status["google"]:
        readiness.append("Configure Google OAuth credentials before production sign-in.")
    if not smtp_configured:
        readiness.append("Configure SMTP_HOST and SMTP_FROM for password reset email delivery.")
    if public_private and not private_owner_restricted:
        readiness.append(
            "Set PRIVATE_OWNER_EMAIL to the only account allowed to use this private deployment."
        )
    if app_settings.public_deployment_enabled:
        if not postgres_configured:
            readiness.append(
                "Configure PostgreSQL DATABASE_URL before public/cloud multi-user deployment."
            )
        elif not postgres_supported:
            readiness.append(
                "PostgreSQL DATABASE_URL is configured, but PostgreSQL runtime support is not "
                "implemented yet (adapter, driver, portable migrations, and integration tests "
                "are required). Keep this deployment private and use SQLite."
            )

    ready_for_deployment = not readiness
    return {
        "anthropic_key_set": bool(app_settings.anthropic_api_key),
        "haiku_model": app_settings.claude_scam_model,
        "sonnet_model": app_settings.claude_resume_model,
        "deployment_public_disabled": public_private,
        "deployment_mode": "private_single_user" if public_private else "public_multi_user",
        "private_owner_restricted": private_owner_restricted,
        "oauth_providers": provider_status,
        "auth_base_url_set": auth_base_url_set,
        "auth_base_url_localhost_in_prod": auth_base_url_localhost_in_prod,
        "auth_secret_strong": auth_secret_strong,
        "auth_cookie_secure": auth_cookie_secure,
        "cors_explicit": cors_explicit,
        "ready_for_deployment": ready_for_deployment,
        "ready_for_public": bool(app_settings.public_deployment_enabled and ready_for_deployment),
        "readiness": readiness,
        "smtp_configured": smtp_configured,
        "postgres_configured": postgres_configured,
        "postgres_supported": postgres_supported,
        "session_revocation_enabled": True,
        "oauth_callback_urls": callback_urls,
    }


# ── Preferences ───────────────────────────────────────────────────────────────

SETTINGS_DEFAULTS = {
    "default_boards": ["indeed", "linkedin", "jobbank", "workbc"],
    "default_radius_km": 50,
    "default_results_per_board": 50,
    "default_remote": False,
    "default_job_type": None,
    "export_default_format": "docx",
    "enabled_boards": ["indeed", "linkedin", "glassdoor", "zip_recruiter", "google", "craigslist", "jobbank", "workbc"],
    "scam_model": "claude-haiku-4-5-20251001",
    "resume_model": "claude-sonnet-5",
    "llm_requests_per_minute": 4,
    "llm_max_output_tokens": 300,
}


def get_preferences(user_id: int) -> dict[str, Any]:
    """Return user settings preferences, falling back to config defaults."""
    with db_connection() as conn:
        prefs = settings_repo.get_user_setting(conn, user_id, "settings_preferences", SETTINGS_DEFAULTS)
    prefs["scam_model"] = prefs.get("scam_model") or app_settings.claude_scam_model
    prefs["resume_model"] = prefs.get("resume_model") or app_settings.claude_resume_model
    prefs["llm_requests_per_minute"] = int(prefs.get("llm_requests_per_minute") or app_settings.claude_max_requests_per_minute)
    prefs["llm_max_output_tokens"] = int(prefs.get("llm_max_output_tokens") or app_settings.claude_max_output_tokens)
    return prefs


def update_preferences(user_id: int, prefs: dict[str, Any]) -> dict[str, Any]:
    """Persist user settings preferences and emit an audit event."""
    with db_connection() as conn:
        result = settings_repo.update_user_setting(conn, user_id, "settings_preferences", prefs)
        settings_repo.record_audit_event(
            conn,
            user_id=user_id,
            event_type="settings_preferences_updated",
            entity_type="user_settings",
            entity_id="settings_preferences",
            summary="Settings preferences updated",
            metadata=prefs,
        )
    return result


# ── Search profiles ───────────────────────────────────────────────────────────

def _decode_profile(row: Any) -> dict:
    data = dict(row)
    try:
        data["boards"] = json.loads(data.get("boards") or "[]")
    except json.JSONDecodeError:
        data["boards"] = []
    return data


def list_search_profiles(user_id: int) -> list[dict]:
    """Return all saved search profiles for a user."""
    with db_connection() as conn:
        rows = conn.execute(
            "SELECT id, name, keywords, location, radius_km, boards, results_per_board, "
            "remote, job_type, is_active, last_run_at "
            "FROM search_profiles WHERE user_id = ? ORDER BY name",
            (user_id,),
        ).fetchall()
    return [_decode_profile(r) for r in rows]


def get_search_profile_by_name(user_id: int, name: str) -> dict | None:
    """Return a search profile by name, or None if not found."""
    with db_connection() as conn:
        row = conn.execute(
            "SELECT * FROM search_profiles WHERE user_id = ? AND name = ?", (user_id, name)
        ).fetchone()
    return _decode_profile(row) if row else None


def create_search_profile(user_id: int, data: dict) -> dict:
    """Insert a new search profile; raises ValueError on duplicate name."""
    now = utc_now_iso()
    with db_connection() as conn:
        try:
            cur = conn.execute(
                """INSERT INTO search_profiles
                   (user_id, name, keywords, location, radius_km, boards, results_per_board,
                    remote, job_type, is_active, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    user_id,
                    data["name"],
                    data["keywords"],
                    data["location"],
                    data["radius_km"],
                    json.dumps(data["boards"]),
                    data["results_per_board"],
                    int(data["remote"]),
                    data.get("job_type"),
                    int(data.get("is_active", True)),
                    now,
                ),
            )
            conn.commit()
        except Exception as exc:
            raise ValueError(f"Profile '{data['name']}' already exists.") from exc
        row = conn.execute(
            "SELECT * FROM search_profiles WHERE id = ? AND user_id = ?", (cur.lastrowid, user_id)
        ).fetchone()
    return _decode_profile(row)


def update_search_profile(user_id: int, name: str, data: dict) -> dict | None:
    """Update an existing search profile; returns None if not found."""
    with db_connection() as conn:
        cur = conn.execute(
            """UPDATE search_profiles SET
               name = ?, keywords = ?, location = ?, radius_km = ?, boards = ?,
               results_per_board = ?, remote = ?, job_type = ?, is_active = ?
               WHERE user_id = ? AND name = ?""",
            (
                data["name"],
                data["keywords"],
                data["location"],
                data["radius_km"],
                json.dumps(data["boards"]),
                data["results_per_board"],
                int(data["remote"]),
                data.get("job_type"),
                int(data.get("is_active", True)),
                user_id,
                name,
            ),
        )
        conn.commit()
        if cur.rowcount == 0:
            return None
        row = conn.execute(
            "SELECT * FROM search_profiles WHERE user_id = ? AND name = ?",
            (user_id, data["name"]),
        ).fetchone()
    return _decode_profile(row)


def delete_search_profile(user_id: int, name: str) -> bool:
    """Delete a search profile; returns False if not found."""
    with db_connection() as conn:
        cur = conn.execute(
            "DELETE FROM search_profiles WHERE user_id = ? AND name = ?", (user_id, name)
        )
        conn.commit()
    return cur.rowcount > 0


def set_search_profile_active(user_id: int, name: str, active: bool) -> bool:
    """Set is_active on a search profile; returns False if not found."""
    with db_connection() as conn:
        cur = conn.execute(
            "UPDATE search_profiles SET is_active = ? WHERE user_id = ? AND name = ?",
            (int(active), user_id, name),
        )
        conn.commit()
    return cur.rowcount > 0


def refresh_active_search_profiles(user_id: int) -> dict:
    """Run all active saved searches sequentially and return aggregate counts."""
    from api.tasks import update_current_task_progress
    from scraper.runner import run_profile

    profiles = [profile for profile in list_search_profiles(user_id) if profile.get("is_active")]
    if not profiles:
        raise RuntimeError("No active search profiles. Create or activate one in Settings first.")

    count_keys = (
        "jobs_found",
        "jobs_new",
        "jobs_duplicate",
        "jobs_cross_board",
        "jobs_failed",
    )
    totals = {key: 0 for key in count_keys}
    completed = 0
    failures: list[dict[str, str]] = []
    total_profiles = len(profiles)
    update_current_task_progress(0, total_profiles, f"Preparing {total_profiles} search profile(s)")

    for index, profile in enumerate(profiles, start=1):
        name = str(profile.get("name") or f"Profile {index}")
        update_current_task_progress(index - 1, total_profiles, f"Refreshing {name}")
        try:
            stats = run_profile(profile, False, user_id=user_id)
            completed += 1
            for key in count_keys:
                totals[key] += int(stats.get(key) or 0)
        except Exception as exc:  # provider/network failures are isolated per profile
            failures.append({"profile": name, "error": str(exc)})
        finally:
            with db_connection() as conn:
                conn.execute(
                    "UPDATE search_profiles SET last_run_at = ? WHERE user_id = ? AND name = ?",
                    (utc_now_iso(), user_id, name),
                )
                conn.commit()
        update_current_task_progress(index, total_profiles, f"Finished {name}")

    if completed == 0:
        raise RuntimeError("Every active search profile failed. Review the task and board health details.")

    return {
        "profiles_run": completed,
        "profiles_failed": len(failures),
        "profile_failures": failures,
        **totals,
    }


# ── Privacy ───────────────────────────────────────────────────────────────────

def get_privacy(user_id: int) -> dict:
    """Enforce due retention and return privacy settings for a user."""
    apply_retention_cleanup(user_id)
    with db_connection() as conn:
        return settings_repo.get_privacy_settings(conn, user_id)


def update_privacy(
    user_id: int,
    retention_days: int,
    generated_retention_days: int,
    allow_training_data_use: bool = False,
) -> dict:
    """Persist privacy settings and emit an audit event."""
    with db_connection() as conn:
        previous = settings_repo.get_privacy_settings(conn, user_id)
        result = settings_repo.update_privacy_settings(
            conn,
            user_id,
            retention_days=retention_days,
            generated_retention_days=generated_retention_days,
            allow_training_data_use=allow_training_data_use,
        )
        training_changed = bool(previous.get("allow_training_data_use")) != bool(result.get("allow_training_data_use"))
        settings_repo.record_audit_event(
            conn,
            user_id=user_id,
            event_type="privacy_settings_updated",
            entity_type="privacy_settings",
            entity_id=str(user_id),
            summary="Privacy settings updated",
            metadata={
                "retention_days": retention_days,
                "generated_retention_days": generated_retention_days,
                "allow_training_data_use": bool(allow_training_data_use),
                "training_consent_changed": training_changed,
            },
        )
    cleanup = apply_retention_cleanup(user_id)
    if cleanup["resumes"] or cleanup["artifacts"] or cleanup["uploads"]:
        with db_connection() as conn:
            settings_repo.record_audit_event(
                conn,
                user_id=user_id,
                event_type="privacy_retention_cleanup",
                entity_type="privacy_settings",
                entity_id=str(user_id),
                summary="Expired user data removed under configured retention settings",
                metadata=cleanup,
            )
    return result


def apply_retention_cleanup(user_id: int) -> dict[str, int]:
    """Remove expired inactive resumes, artifacts, and retained CLI uploads."""
    with db_connection() as conn:
        privacy = settings_repo.get_privacy_settings(conn, user_id)
        resume_cutoff = (
            datetime.now(timezone.utc) - timedelta(days=int(privacy["retention_days"]))
        ).isoformat()
        artifact_cutoff = (
            datetime.now(timezone.utc) - timedelta(days=int(privacy["generated_retention_days"]))
        ).isoformat()
        artifact_rows = conn.execute(
            """SELECT id, file_path FROM generated_artifacts
               WHERE user_id = ? AND created_at < ?""",
            (user_id, artifact_cutoff),
        ).fetchall()
        resume_rows = conn.execute(
            """SELECT id, source_path AS file_path FROM resumes
               WHERE user_id = ? AND COALESCE(is_active, 0) = 0 AND imported_at < ?""",
            (user_id, resume_cutoff),
        ).fetchall()

        artifact_ids = [int(row["id"]) for row in artifact_rows]
        resume_ids = [int(row["id"]) for row in resume_rows]
        if artifact_ids:
            placeholders = ",".join("?" for _ in artifact_ids)
            conn.execute(f"DELETE FROM generated_artifacts WHERE id IN ({placeholders})", artifact_ids)
        if resume_ids:
            placeholders = ",".join("?" for _ in resume_ids)
            conn.execute(f"DELETE FROM resumes WHERE id IN ({placeholders})", resume_ids)
        conn.commit()

    deleted_files = 0
    for row in [*artifact_rows, *resume_rows]:
        if _delete_owned_output_file(row["file_path"]):
            deleted_files += 1

    deleted_uploads = 0
    uploads_root = (Path.cwd() / "uploads").resolve()
    user_uploads = (uploads_root / str(user_id)).resolve()
    if user_uploads.parent == uploads_root and user_uploads.is_dir():
        try:
            files = [path for path in user_uploads.iterdir() if path.is_file()]
        except OSError:
            files = []
        cutoff_timestamp = (
            datetime.now(timezone.utc) - timedelta(days=int(privacy["retention_days"]))
        ).timestamp()
        for path in files:
            try:
                # stored_path is not persisted, so age is the only trustworthy
                # lifecycle signal. Recent/current uploads remain; every expired
                # upload, including an orphan newest file, eventually ages out.
                if path.stat().st_mtime < cutoff_timestamp:
                    path.unlink()
                    deleted_uploads += 1
            except OSError:
                continue
        try:
            user_uploads.rmdir()
        except OSError:
            pass
    return {
        "resumes": len(resume_ids),
        "artifacts": len(artifact_ids),
        "files": deleted_files,
        "uploads": deleted_uploads,
    }


def _delete_owned_output_file(raw_path: str | None) -> bool:
    """Delete a file only when it resolves below the application outputs root."""
    if not raw_path:
        return False
    path = Path(str(raw_path)).resolve()
    try:
        path.relative_to(_allowed_output_root())
    except ValueError:
        return False
    if not path.is_file():
        return False
    try:
        path.unlink()
        return True
    except OSError:
        return False


# ── Generated outputs ─────────────────────────────────────────────────────────

def get_output_types(user_id: int) -> list[dict]:
    """Return artifact type stats for a user."""
    with db_connection() as conn:
        return resume_repo.generated_artifact_stats(conn, user_id)


def clear_outputs(user_id: int, artifact_type: str | None = None) -> int:
    """Delete generated output files (optionally filtered by type); returns count deleted."""
    root = _allowed_output_root()
    if not root.exists():
        return 0
    with db_connection() as conn:
        all_artifacts = resume_repo.list_generated_artifacts(conn, user_id)

    artifacts = (
        [a for a in all_artifacts if a["artifact_type"] == artifact_type]
        if artifact_type
        else all_artifacts
    )

    deleted = 0
    deleted_ids: list[int] = []
    for artifact in artifacts:
        path = Path(str(artifact["file_path"])).resolve()
        try:
            path.relative_to(root)
        except ValueError:
            continue
        if path.is_file():
            path.unlink()
            deleted += 1
        deleted_ids.append(int(artifact["id"]))

    if not artifact_type:
        for folder in sorted([p for p in root.rglob("*") if p.is_dir()], reverse=True):
            try:
                folder.rmdir()
            except OSError:
                pass

    with db_connection() as conn:
        resume_repo.mark_generated_artifacts_deleted(conn, deleted_ids)
        event_type = "generated_outputs_type_cleared" if artifact_type else "generated_outputs_cleared"
        meta: dict[str, Any] = {"deleted_files": deleted}
        if artifact_type:
            meta["artifact_type"] = artifact_type
        settings_repo.record_audit_event(
            conn,
            user_id=user_id,
            event_type=event_type,
            entity_type="outputs",
            entity_id=artifact_type,
            summary=f"Cleared {deleted} generated {artifact_type or ''} files".strip(),
            metadata=meta,
        )
    return deleted


# ── Backup / restore ──────────────────────────────────────────────────────────

def create_backup(user_id: int) -> str:
    """Create a timestamped database backup; returns the backup path string."""
    name = f"jobhunter_backup_{utc_now_iso().replace(':', '-').replace('+', '_')}.db"
    path = Path("outputs/backups") / name
    backup_database(path)
    with db_connection() as conn:
        settings_repo.record_audit_event(
            conn,
            user_id=user_id,
            event_type="backup_created",
            entity_type="backup",
            entity_id=str(path),
            summary="Database backup created",
        )
    return str(path)


def restore_backup(user_id: int, file_bytes: bytes) -> None:
    """Validate and safely restore an application SQLite backup."""
    if not file_bytes:
        raise ValueError("Backup file is empty.")
    if len(file_bytes) > MAX_RESTORE_BYTES:
        raise ValueError("Backup file exceeds the restore size limit.")
    tmp_dir = Path("outputs/restore_uploads")
    tmp_dir.mkdir(parents=True, exist_ok=True)
    temp_handle = tempfile.NamedTemporaryFile(
        mode="wb", prefix="restore_", suffix=".db", dir=tmp_dir, delete=False
    )
    tmp = Path(temp_handle.name).resolve()
    try:
        with temp_handle:
            temp_handle.write(file_bytes)
            temp_handle.flush()

        with _RESTORE_LOCK, database_module.database_maintenance():
            with closing(sqlite3.connect(f"file:{tmp.as_posix()}?mode=ro", uri=True)) as source:
                ok = source.execute("PRAGMA integrity_check").fetchone()[0]
                if ok != "ok":
                    raise ValueError("Backup failed SQLite integrity check.")
                if source.execute("PRAGMA foreign_key_check").fetchall():
                    raise ValueError("Backup failed SQLite foreign-key validation.")
                tables = {
                    str(row[0])
                    for row in source.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
                }
                missing_tables = sorted(set(_REQUIRED_RESTORE_SCHEMA) - tables)
                if missing_tables:
                    raise ValueError(f"Backup is missing required tables: {', '.join(missing_tables)}.")
                for table, required_columns in _REQUIRED_RESTORE_SCHEMA.items():
                    columns = {
                        str(row[1]) for row in source.execute(f'PRAGMA table_info("{table}")')
                    }
                    missing_columns = sorted(required_columns - columns)
                    if missing_columns:
                        raise ValueError(
                            f"Backup table '{table}' is missing required columns: "
                            f"{', '.join(missing_columns)}."
                        )

                target_path = database_module.DB_PATH
                target_path.parent.mkdir(parents=True, exist_ok=True)
                with closing(sqlite3.connect(str(target_path), timeout=30)) as target:
                    target.execute("PRAGMA busy_timeout=30000")
                    source.backup(target)
                    target.execute("PRAGMA wal_checkpoint(TRUNCATE)")

            init_db()
            with db_connection() as conn:
                restored_user = conn.execute(
                    "SELECT id FROM users WHERE id = ?", (user_id,)
                ).fetchone()
                settings_repo.record_audit_event(
                    conn,
                    user_id=user_id if restored_user else None,
                    event_type="backup_restored",
                    entity_type="backup",
                    entity_id=None,
                    summary="Database backup restored",
                )
    except sqlite3.DatabaseError as exc:
        raise ValueError("Uploaded file is not a valid SQLite database.") from exc
    finally:
        tmp.unlink(missing_ok=True)


# ── Audit log ─────────────────────────────────────────────────────────────────

def get_audit_log(user_id: int, limit: int = 100) -> list[dict]:
    """Return recent audit events for a user."""
    with db_connection() as conn:
        return settings_repo.list_audit_events(conn, user_id, max(1, min(limit, 500)))


# ── Model health ──────────────────────────────────────────────────────────────

def get_model_health() -> dict[str, Any]:
    """Return ML model artifact health and hash verification status."""
    expected: dict[str, str] = {}
    if ml_scorer.HASHES_PATH.exists():
        try:
            expected = json.loads(ml_scorer.HASHES_PATH.read_text(encoding="utf-8"))
        except Exception:
            expected = {}

    artifacts = []
    vectorizer_path, vectorizer_key = ml_scorer._vectorizer_artifact()
    for path, key in [
        (ml_scorer.MODEL_PATH,      "scam_model_onnx"),
        (vectorizer_path,           vectorizer_key),
        (ml_scorer.METADATA_PATH,   "metadata"),
        (ml_scorer.HASHES_PATH,     "hashes"),
    ]:
        actual = _sha256(path) if path.exists() else None
        exp = expected.get(key)
        artifacts.append({
            "name": key,
            "path": str(path),
            "exists": path.exists(),
            "expected_sha256": exp,
            "actual_sha256": actual,
            "hash_ok": None if (exp is None or actual is None) else exp == actual,
        })

    metadata_ok = ml_scorer.METADATA_PATH.exists() and ml_scorer._load_metadata() is not None
    return {
        "available": ml_scorer.is_available(),
        "metadata_ok": metadata_ok,
        "artifacts": artifacts,
        "relevance_model": relevance_model_loader.health(),
    }


# ── Board health ──────────────────────────────────────────────────────────────

def get_board_health() -> Any:
    """Return per-board null-description rates and recent failed scrape runs."""
    with db_connection() as conn:
        return jobs_repo.get_board_health(conn)


# ── Ops dashboard ─────────────────────────────────────────────────────────────

def get_ops_dashboard() -> dict[str, Any]:
    """Return raw ops dashboard data (scrape runs, DB stats, trends)."""
    with db_connection() as conn:
        return jobs_repo.get_ops_dashboard(conn)
