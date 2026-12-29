"""services/auth.py — Account management and admin user operations."""
from __future__ import annotations

import logging
import shutil
import time
from pathlib import Path
from uuid import uuid4

from api.auth import verify_password
from api.tasks import user_task_lifecycle
from db.database import db_connection
from db.repositories.resume import list_generated_artifacts, mark_generated_artifacts_deleted
from db.repositories.settings import record_audit_event
from db.repositories.users import (
    count_active_admins,
    deactivate_user_account,
    export_user_account,
    get_user_by_id,
    list_users,
    mark_user_account_deleting,
    purge_user_account,
    restore_user_account_active,
    update_user_role,
)

logger = logging.getLogger(__name__)
ACCOUNT_DELETION_TASK_TIMEOUT_SECONDS = 30.0
ACCOUNT_DELETION_TASK_POLL_SECONDS = 0.05

def _output_root() -> Path:
    """Return the canonical generated-output root."""
    return (Path.cwd() / "outputs").resolve()


def _uploads_root() -> Path:
    """Return the canonical root for retained CLI resume uploads."""
    return (Path.cwd() / "uploads").resolve()


def export_account(user_id: int) -> dict:
    """Return a JSON-serializable export of user-owned account data and record audit event."""
    with db_connection() as conn:
        payload = export_user_account(conn, user_id)
        record_audit_event(
            conn,
            user_id=user_id,
            event_type="account_exported",
            entity_type="user",
            entity_id=str(user_id),
            summary="Account data exported",
        )
    return payload


def delete_account(user_id: int) -> int:
    """Purge a user account and clean up owned files.

    Returns the number of artifact files deleted.
    """
    with db_connection() as conn:
        user = get_user_by_id(conn, user_id)
        if user is None:
            return 0
        if user.get("role") == "admin" and count_active_admins(conn) <= 1:
            raise ValueError("last_admin")
        if not mark_user_account_deleting(conn, user_id):
            return 0

    try:
        # The local lock drains in-process work. The database wait below is what
        # also coordinates workers running in other Python processes.
        with user_task_lifecycle(user_id):
            _wait_for_running_tasks(user_id)
            return _delete_account_locked(user_id)
    except Exception:
        with db_connection() as conn:
            restore_user_account_active(conn, user_id)
        raise


def _delete_account_locked(user_id: int) -> int:
    """Delete an account while its per-user task lifecycle lock is held."""
    output_root = _output_root()
    with db_connection() as conn:
        owned_paths = [str(row["file_path"]) for row in list_generated_artifacts(conn, user_id)]
        for table, column in (
            ("resumes", "source_path"),
            ("user_profiles", "resume_file_path"),
            ("tailored_resumes", "export_path"),
            ("cover_letters", "export_path"),
        ):
            columns = {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')}
            if column in columns:
                owned_paths.extend(
                    str(row[0]) for row in conn.execute(
                        f'SELECT "{column}" FROM "{table}" WHERE user_id = ? AND "{column}" IS NOT NULL',
                        (user_id,),
                    )
                )

    output_root.mkdir(parents=True, exist_ok=True)
    quarantine = (output_root / ".account-deletion-quarantine" / uuid4().hex).resolve()
    quarantine.relative_to(output_root)
    staged: list[tuple[Path, Path]] = []
    deleted_files = 0
    try:
        for raw_path in dict.fromkeys(owned_paths):
            path = Path(raw_path).resolve()
            try:
                relative = path.relative_to(output_root)
            except ValueError:
                continue
            if not path.is_file() or ".account-deletion-quarantine" in relative.parts:
                continue
            destination = quarantine / "outputs" / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            path.replace(destination)
            staged.append((path, destination))
            deleted_files += 1

        uploads_root = _uploads_root()
        user_uploads = (uploads_root / str(user_id)).resolve()
        if user_uploads.parent == uploads_root and user_uploads.is_dir():
            upload_count = sum(1 for item in user_uploads.rglob("*") if item.is_file())
            destination = quarantine / "uploads" / str(user_id)
            destination.parent.mkdir(parents=True, exist_ok=True)
            user_uploads.replace(destination)
            staged.append((user_uploads, destination))
            deleted_files += upload_count
    except Exception:
        _restore_staged_account_files(staged)
        shutil.rmtree(quarantine, ignore_errors=True)
        raise

    try:
        with db_connection() as conn:
            purge_user_account(conn, user_id)
    except Exception:
        _restore_staged_account_files(staged)
        shutil.rmtree(quarantine, ignore_errors=True)
        raise

    try:
        with db_connection() as conn:
            record_audit_event(
                conn,
                user_id=None,
                event_type="account_deleted",
                entity_type="user",
                entity_id=str(user_id),
                summary="Account data purged and account anonymized",
                metadata={"deleted_files": deleted_files},
            )
    except Exception as exc:
        logger.warning("Could not record account deletion audit event for user %s: %s", user_id, exc)
    try:
        shutil.rmtree(quarantine)
    except OSError as exc:
        logger.warning("Could not remove account deletion quarantine %s: %s", quarantine, exc)
    return deleted_files


def _wait_for_running_tasks(user_id: int) -> None:
    """Wait until every already-running task has durably reached a terminal state."""
    deadline = time.monotonic() + ACCOUNT_DELETION_TASK_TIMEOUT_SECONDS
    while True:
        with db_connection() as conn:
            running = conn.execute(
                """SELECT COUNT(*) FROM background_tasks
                   WHERE user_id = ? AND status = 'running'""",
                (user_id,),
            ).fetchone()[0]
        if running == 0:
            return
        if time.monotonic() >= deadline:
            raise RuntimeError("Timed out waiting for running account tasks to finish.")
        time.sleep(ACCOUNT_DELETION_TASK_POLL_SECONDS)


def _restore_staged_account_files(staged: list[tuple[Path, Path]]) -> None:
    """Restore staged account files after a database purge failure."""
    rollback_errors: list[str] = []
    for original, staged_path in reversed(staged):
        try:
            original.parent.mkdir(parents=True, exist_ok=True)
            staged_path.replace(original)
        except OSError as exc:
            rollback_errors.append(f"{staged_path}: {exc}")
    if rollback_errors:
        raise RuntimeError("Could not roll back staged account files: " + "; ".join(rollback_errors))


def admin_list_users() -> list[dict]:
    """Return all users for admin view."""
    with db_connection() as conn:
        return list_users(conn)


def admin_update_role(target_user_id: int, role: str, admin_user_id: int) -> dict | None:
    """Update a user's role with last-admin and self-demotion guards.

    Raises ValueError('self_role_change') if admin tries to change their own role.
    Raises ValueError('last_admin') if demoting the last active admin.
    Returns updated user dict or None if target user not found.
    """
    if target_user_id == admin_user_id:
        raise ValueError("self_role_change")

    with db_connection() as conn:
        try:
            conn.execute("BEGIN IMMEDIATE")
            current = get_user_by_id(conn, target_user_id)
            if current is None:
                conn.rollback()
                return None

            if current.get("role") == "admin" and role != "admin":
                if count_active_admins(conn) <= 1:
                    raise ValueError("last_admin")

            ok = update_user_role(conn, target_user_id, role, commit=False)
            if not ok:
                conn.rollback()
                return None

            record_audit_event(
                conn,
                user_id=admin_user_id,
                event_type="admin_role_changed",
                entity_type="user",
                entity_id=str(target_user_id),
                summary=f"Role set to {role}",
                commit=False,
            )
            updated = get_user_by_id(conn, target_user_id)
            conn.commit()
            return updated
        except Exception:
            conn.rollback()
            raise


def admin_deactivate_user(
    target_user_id: int,
    confirm_email: str,
    admin_password: str,
    admin_user_id: int,
) -> bool:
    """Deactivate a user account after verifying admin password and confirm_email match.

    Raises ValueError('confirm_mismatch') if confirm_email does not match target user's email.
    Raises ValueError('wrong_password') if admin_password does not match the admin's stored hash.
    Returns True on success.
    """
    with db_connection() as conn:
        try:
            conn.execute("BEGIN IMMEDIATE")
            target = get_user_by_id(conn, target_user_id)
            if target is None:
                conn.rollback()
                return False

            if (target.get("email") or "").lower() != confirm_email.strip().lower():
                raise ValueError("confirm_mismatch")

            admin = get_user_by_id(conn, admin_user_id)
            if admin is None or not admin.get("password_hash"):
                raise ValueError("wrong_password")

            if not verify_password(admin_password, str(admin["password_hash"])):
                raise ValueError("wrong_password")

            if target.get("role") == "admin" and count_active_admins(conn) <= 1:
                raise ValueError("last_admin")

            output_root = (Path.cwd() / "outputs").resolve()
            deleted_artifact_ids: list[int] = []
            for artifact in list_generated_artifacts(conn, target_user_id):
                path = Path(str(artifact["file_path"])).resolve()
                try:
                    path.relative_to(output_root)
                except ValueError:
                    continue
                if path.is_file():
                    path.unlink()
                deleted_artifact_ids.append(int(artifact["id"]))
            mark_generated_artifacts_deleted(conn, deleted_artifact_ids, commit=False)

            deactivate_user_account(conn, target_user_id, commit=False)

            record_audit_event(
                conn,
                user_id=admin_user_id,
                event_type="admin_user_deactivated",
                entity_type="user",
                entity_id=str(target_user_id),
                summary="Admin deactivated a user account",
                metadata={"deleted_artifacts": len(deleted_artifact_ids)},
                commit=False,
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    return True
