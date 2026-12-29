"""Focused backup/restore and privacy lifecycle tests."""
from __future__ import annotations

import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from api.auth import get_current_user
from api import auth as api_auth
from api.main import app
from api.routers import settings as settings_router
from db import database as db
from services import auth as auth_service
from services import settings as settings_service


def _insert_user(conn: sqlite3.Connection, email: str, role: str = "user") -> int:
    now = datetime.now(timezone.utc).isoformat()
    cursor = conn.execute(
        """INSERT INTO users (email, role, is_active, created_at, updated_at)
           VALUES (?, ?, 1, ?, ?)""",
        (email, role, now, now),
    )
    conn.commit()
    return int(cursor.lastrowid)


def test_global_backup_requires_admin(monkeypatch):
    monkeypatch.setattr(settings_router, "require_recent_auth", lambda request: None)
    app.dependency_overrides[get_current_user] = lambda: {
        "id": 1,
        "role": "user",
        "email": "plain@example.com",
        "is_active": 1,
    }
    response = TestClient(app).post("/api/v1/settings/backup", json={"confirm": "BACKUP"})
    assert response.status_code == 403


def test_restore_rejects_oversized_content_length(monkeypatch):
    monkeypatch.setattr(settings_service, "MAX_RESTORE_BYTES", 4)
    monkeypatch.setattr(settings_router, "require_recent_auth", lambda request: None)
    response = TestClient(app).post(
        "/api/v1/settings/restore",
        content=b"12345",
        headers={"x-restore-confirm": "RESTORE"},
    )
    assert response.status_code == 413


def test_global_backup_rejects_stale_session(monkeypatch):
    now = int(time.time())
    stale_at = now - api_auth.get_settings().auth_sensitive_reauth_seconds - 1
    monkeypatch.setattr(api_auth.time, "time", lambda: stale_at)
    token = api_auth.create_session_token(1, "stale-sensitive-session", exp=now + 3600)
    monkeypatch.setattr(api_auth.time, "time", lambda: now)
    monkeypatch.setattr(settings_service, "create_backup", lambda user_id: "should-not-run.db")

    client = TestClient(app)
    client.cookies.set(api_auth.COOKIE_NAME, token)
    response = client.post("/api/v1/settings/backup", json={"confirm": "BACKUP"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "recent_auth_required"


def test_restore_validates_application_schema_and_cleans_temp_files(tmp_path, monkeypatch):
    target = tmp_path / "target.db"
    monkeypatch.setattr(db, "DB_PATH", target)
    db.init_db()
    invalid = tmp_path / "not-an-app.db"
    with sqlite3.connect(invalid) as conn:
        conn.execute("CREATE TABLE unrelated (id INTEGER PRIMARY KEY)")

    restore_dir = settings_service.Path("outputs/restore_uploads")
    before = set(restore_dir.glob("restore_*.db")) if restore_dir.exists() else set()
    with pytest.raises(ValueError, match="missing required tables"):
        settings_service.restore_backup(1, invalid.read_bytes())
    after = set(restore_dir.glob("restore_*.db")) if restore_dir.exists() else set()
    assert after == before


def test_restore_replaces_database_using_valid_backup(tmp_path, monkeypatch):
    source_path = tmp_path / "source.db"
    monkeypatch.setattr(db, "DB_PATH", source_path)
    db.init_db()
    with db.db_connection() as conn:
        user_id = _insert_user(conn, "from-backup@example.com", "admin")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    payload = source_path.read_bytes()

    target_path = tmp_path / "target.db"
    monkeypatch.setattr(db, "DB_PATH", target_path)
    db.init_db()
    with db.db_connection() as conn:
        _insert_user(conn, "old@example.com", "admin")

    settings_service.restore_backup(user_id, payload)
    with db.db_connection() as conn:
        emails = {row[0] for row in conn.execute("SELECT email FROM users")}
    assert "from-backup@example.com" in emails
    assert "old@example.com" not in emails


def test_backup_database_uses_online_snapshot_and_includes_wal_commits(tmp_path, monkeypatch):
    source_path = tmp_path / "live.db"
    destination = tmp_path / "backups" / "snapshot.db"
    monkeypatch.setattr(db, "DB_PATH", source_path)
    db.init_db()
    with db.db_connection() as conn:
        conn.execute("PRAGMA wal_autocheckpoint=0")
        _insert_user(conn, "snapshot@example.com", "admin")
        assert db.backup_database(destination) == destination
    with sqlite3.connect(destination) as snapshot:
        assert snapshot.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert snapshot.execute(
            "SELECT email FROM users WHERE email = 'snapshot@example.com'"
        ).fetchone()[0] == "snapshot@example.com"


def test_restore_rejects_foreign_key_corruption(tmp_path, monkeypatch):
    source_path = tmp_path / "fk-corrupt.db"
    monkeypatch.setattr(db, "DB_PATH", source_path)
    db.init_db()
    with db.db_connection() as conn:
        user_id = _insert_user(conn, "fk@example.com", "admin")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    with sqlite3.connect(source_path) as conn:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute(
            """INSERT INTO job_user_state (user_id, job_id, updated_at)
               VALUES (?, 999999, ?)""",
            (user_id, datetime.now(timezone.utc).isoformat()),
        )
        conn.commit()
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    target_path = tmp_path / "fk-target.db"
    monkeypatch.setattr(db, "DB_PATH", target_path)
    db.init_db()
    with pytest.raises(ValueError, match="foreign-key validation"):
        settings_service.restore_backup(user_id, source_path.read_bytes())


def test_restore_waits_for_active_database_access(tmp_path, monkeypatch):
    source_path = tmp_path / "concurrent-source.db"
    monkeypatch.setattr(db, "DB_PATH", source_path)
    db.init_db()
    with db.db_connection() as conn:
        user_id = _insert_user(conn, "concurrent@example.com", "admin")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    payload = source_path.read_bytes()

    target_path = tmp_path / "concurrent-target.db"
    monkeypatch.setattr(db, "DB_PATH", target_path)
    db.init_db()
    holding = threading.Event()
    release = threading.Event()
    restored = threading.Event()

    def hold_connection() -> None:
        with db.db_connection():
            holding.set()
            release.wait(5)

    def run_restore() -> None:
        settings_service.restore_backup(user_id, payload)
        restored.set()

    holder = threading.Thread(target=hold_connection)
    restorer = threading.Thread(target=run_restore)
    holder.start()
    assert holding.wait(2)
    restorer.start()
    assert not restored.wait(0.2)
    release.set()
    holder.join(5)
    restorer.join(10)
    assert restored.is_set()


def test_retention_cleanup_removes_expired_inactive_data(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "retention.db")
    output_root = tmp_path / "outputs"
    output_root.mkdir()
    monkeypatch.setattr(settings_service, "_allowed_output_root", lambda: output_root.resolve())
    db.init_db()
    old = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat()
    resume_file = output_root / "old-resume.pdf"
    artifact_file = output_root / "old-export.pdf"
    resume_file.write_bytes(b"resume")
    artifact_file.write_bytes(b"artifact")

    with db.db_connection() as conn:
        user_id = _insert_user(conn, "privacy@example.com")
        conn.execute(
            """INSERT INTO resumes
               (user_id, source_path, file_name, file_type, raw_text, word_count, imported_at, is_active)
               VALUES (?, ?, 'old.pdf', 'pdf', 'private', 1, ?, 0)""",
            (user_id, str(resume_file), old),
        )
        conn.execute(
            """INSERT INTO generated_artifacts
               (user_id, artifact_type, file_path, file_name, created_at)
               VALUES (?, 'resume_export', ?, 'old-export.pdf', ?)""",
            (user_id, str(artifact_file), old),
        )
        conn.commit()

    settings_service.update_privacy(user_id, 30, 30)
    with db.db_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM resumes WHERE user_id = ?", (user_id,)).fetchone()[0] == 0
        assert conn.execute(
            "SELECT COUNT(*) FROM generated_artifacts WHERE user_id = ?", (user_id,)
        ).fetchone()[0] == 0
    assert not resume_file.exists()
    assert not artifact_file.exists()


def test_privacy_access_prunes_expired_upload_but_preserves_recent(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "uploads-retention.db")
    monkeypatch.chdir(tmp_path)
    db.init_db()
    with db.db_connection() as conn:
        user_id = _insert_user(conn, "uploads@example.com")
    settings_service.update_privacy(user_id, 30, 30)

    upload_dir = tmp_path / "uploads" / str(user_id)
    upload_dir.mkdir(parents=True)
    old_upload = upload_dir / "old.pdf"
    active_upload = upload_dir / "active.pdf"
    old_upload.write_bytes(b"old")
    active_upload.write_bytes(b"active")
    old_time = (datetime.now(timezone.utc) - timedelta(days=40)).timestamp()
    active_time = (datetime.now(timezone.utc) - timedelta(days=1)).timestamp()
    import os

    os.utime(old_upload, (old_time, old_time))
    os.utime(active_upload, (active_time, active_time))

    settings_service.get_privacy(user_id)
    assert not old_upload.exists()
    assert active_upload.exists()


def test_privacy_access_does_not_preserve_expired_newest_upload(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "orphan-upload.db")
    monkeypatch.chdir(tmp_path)
    db.init_db()
    with db.db_connection() as conn:
        user_id = _insert_user(conn, "orphan@example.com")
    settings_service.update_privacy(user_id, 30, 30)
    upload_dir = tmp_path / "uploads" / str(user_id)
    upload_dir.mkdir(parents=True)
    orphan = upload_dir / "newest-but-expired.pdf"
    orphan.write_bytes(b"orphan")
    old_time = (datetime.now(timezone.utc) - timedelta(days=31)).timestamp()
    import os

    os.utime(orphan, (old_time, old_time))
    settings_service.get_privacy(user_id)
    assert not orphan.exists()


def test_delete_account_blocks_last_admin_before_mutation(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "last-admin.db")
    db.init_db()
    with db.db_connection() as conn:
        user_id = _insert_user(conn, "only-admin@example.com", "admin")

    with pytest.raises(ValueError, match="last_admin"):
        auth_service.delete_account(user_id)
    with db.db_connection() as conn:
        row = conn.execute("SELECT email, is_active FROM users WHERE id = ?", (user_id,)).fetchone()
    assert tuple(row) == ("only-admin@example.com", 1)


def test_concurrent_admin_deletions_leave_one_active_admin(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "concurrent-admin-delete.db")
    monkeypatch.setattr(auth_service, "_uploads_root", lambda: (tmp_path / "uploads").resolve())
    monkeypatch.setattr(auth_service, "_output_root", lambda: (tmp_path / "outputs").resolve())
    db.init_db()
    with db.db_connection() as conn:
        first_id = _insert_user(conn, "first-admin@example.com", "admin")
        second_id = _insert_user(conn, "second-admin@example.com", "admin")

    def delete(user_id):
        try:
            auth_service.delete_account(user_id)
            return "ok"
        except ValueError as exc:
            return str(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(delete, (first_id, second_id)))

    assert sorted(results) == ["last_admin", "ok"]
    with db.db_connection() as conn:
        active_admins = conn.execute(
            "SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_active = 1"
        ).fetchone()[0]
    assert active_admins == 1


def test_delete_account_purges_owned_rows_and_anonymizes_user(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "purge.db")
    monkeypatch.setattr(auth_service, "_uploads_root", lambda: (tmp_path / "uploads").resolve())
    monkeypatch.setattr(auth_service, "_output_root", lambda: (tmp_path / "outputs").resolve())
    db.init_db()
    now = datetime.now(timezone.utc).isoformat()
    with db.db_connection() as conn:
        _insert_user(conn, "admin@example.com", "admin")
        user_id = _insert_user(conn, "delete@example.com")
        conn.execute(
            "INSERT INTO privacy_settings (user_id, created_at, updated_at) VALUES (?, ?, ?)",
            (user_id, now, now),
        )
        conn.execute(
            """INSERT INTO user_profiles (user_id, full_name, email, created_at, updated_at)
               VALUES (?, 'Private Name', 'private@example.com', ?, ?)""",
            (user_id, now, now),
        )
        conn.execute(
            "INSERT INTO company_notes (user_id, company_name, notes, updated_at) VALUES (?, 'Co', 'secret', ?)",
            (user_id, now),
        )
        conn.execute(
            "INSERT INTO audit_events (user_id, event_type, summary, created_at) VALUES (?, 'old', 'private', ?)",
            (user_id, now),
        )
        conn.execute(
            """INSERT INTO audit_events
               (user_id, event_type, entity_type, entity_id, summary, metadata, created_at)
               VALUES (1, 'admin_user_deactivated', 'user', ?, ?, ?, ?)""",
            (
                str(user_id),
                "Admin deactivated delete@example.com",
                '{"target_email":"delete@example.com"}',
                now,
            ),
        )
        job_id = conn.execute(
            """INSERT INTO raw_jobs
               (title, source_board, scraped_at, hash) VALUES ('Role', 'test', ?, 'purge-job')""",
            (now,),
        ).lastrowid
        tailored_id = conn.execute(
            """INSERT INTO tailored_resumes (user_id, job_id, created_at)
               VALUES (?, ?, ?)""",
            (user_id, job_id, now),
        ).lastrowid
        letter_id = conn.execute(
            """INSERT INTO cover_letters (user_id, job_id, created_at, content)
               VALUES (?, ?, ?, 'private letter')""",
            (user_id, job_id, now),
        ).lastrowid
        conn.execute(
            """INSERT INTO applied_jobs
               (user_id, job_id, applied_at, updated_at, tailored_resume_id, cover_letter_id)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (user_id, job_id, now, now, tailored_id, letter_id),
        )
        conn.execute("PRAGMA foreign_keys=ON")
        conn.commit()

    upload_dir = tmp_path / "uploads" / str(user_id)
    upload_dir.mkdir(parents=True, exist_ok=True)
    upload = upload_dir / "private-resume.pdf"
    upload.write_bytes(b"private")

    auth_service.delete_account(user_id)
    assert not upload_dir.exists()
    with db.db_connection() as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        assert user["is_active"] == 0
        assert user["email"] == f"deleted-user-{user_id}@local.invalid"
        assert user["password_hash"] is None
        for table in (
            "privacy_settings",
            "user_profiles",
            "company_notes",
            "applied_jobs",
            "tailored_resumes",
            "cover_letters",
        ):
            assert conn.execute(
                f'SELECT COUNT(*) FROM "{table}" WHERE user_id = ?', (user_id,)
            ).fetchone()[0] == 0
        assert conn.execute(
            "SELECT COUNT(*) FROM audit_events WHERE user_id = ?", (user_id,)
        ).fetchone()[0] == 0
        assert conn.execute(
            "SELECT COUNT(*) FROM audit_events WHERE event_type = 'account_deleted' AND user_id IS NULL"
        ).fetchone()[0] == 1
        retained_audit = " ".join(
            str(value)
            for row in conn.execute("SELECT summary, metadata FROM audit_events").fetchall()
            for value in row
        )
        assert "delete@example.com" not in retained_audit


def test_delete_account_rolls_back_staged_files_when_database_purge_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "purge-failure.db")
    output_root = tmp_path / "outputs"
    uploads_root = tmp_path / "uploads"
    monkeypatch.setattr(auth_service, "_output_root", lambda: output_root.resolve())
    monkeypatch.setattr(auth_service, "_uploads_root", lambda: uploads_root.resolve())
    db.init_db()
    now = datetime.now(timezone.utc).isoformat()
    artifact = output_root / "resume.pdf"
    artifact.parent.mkdir()
    artifact.write_bytes(b"artifact")
    with db.db_connection() as conn:
        _insert_user(conn, "admin2@example.com", "admin")
        user_id = _insert_user(conn, "rollback@example.com")
        conn.execute(
            """INSERT INTO generated_artifacts
               (user_id, artifact_type, file_path, file_name, created_at)
               VALUES (?, 'resume_export', ?, 'resume.pdf', ?)""",
            (user_id, str(artifact), now),
        )
        conn.commit()
    upload_dir = uploads_root / str(user_id)
    upload_dir.mkdir(parents=True)
    upload = upload_dir / "upload.pdf"
    upload.write_bytes(b"upload")

    monkeypatch.setattr(
        auth_service,
        "purge_user_account",
        lambda conn, target_user_id: (_ for _ in ()).throw(RuntimeError("purge failed")),
    )
    with pytest.raises(RuntimeError, match="purge failed"):
        auth_service.delete_account(user_id)

    assert artifact.read_bytes() == b"artifact"
    assert upload.read_bytes() == b"upload"
    with db.db_connection() as conn:
        assert conn.execute("SELECT is_active FROM users WHERE id = ?", (user_id,)).fetchone()[0] == 1
    quarantine_root = output_root / ".account-deletion-quarantine"
    assert not quarantine_root.exists() or not any(quarantine_root.iterdir())


def test_account_export_includes_owned_content_without_auth_secrets(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "export.db")
    db.init_db()
    now = datetime.now(timezone.utc).isoformat()
    with db.db_connection() as conn:
        user_id = _insert_user(conn, "export@example.com")
        conn.execute(
            """INSERT INTO resumes
               (user_id, source_path, file_name, file_type, raw_text, word_count, imported_at)
               VALUES (?, 'resume.pdf', 'resume.pdf', 'pdf', 'private resume text', 3, ?)""",
            (user_id, now),
        )
        conn.execute(
            "INSERT INTO user_settings (user_id, key, value, updated_at) VALUES (?, 'theme', 'dark', ?)",
            (user_id, now),
        )
        conn.execute(
            """INSERT INTO ml_training_events
               (user_id, event_type, label, metadata, created_at)
               VALUES (?, 'save', 'relevant', 'private label', ?)""",
            (user_id, now),
        )
        conn.execute(
            "INSERT INTO company_notes (user_id, company_name, notes, updated_at) VALUES (?, 'Co', 'private note', ?)",
            (user_id, now),
        )
        conn.execute(
            """INSERT INTO background_tasks
               (id, user_id, kind, status, payload, created_at)
               VALUES ('export-task', ?, 'scrape', 'succeeded', '{""query"": ""private""}', ?)""",
            (user_id, now),
        )
        conn.execute(
            """INSERT INTO scrape_runs (profile_name, started_at, status, user_id)
               VALUES ('Private search', ?, 'done', ?)""",
            (now, user_id),
        )
        conn.execute(
            """INSERT INTO auth_sessions (user_id, jti, created_at, expires_at)
               VALUES (?, 'secret-jti', ?, ?)""",
            (user_id, now, (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()),
        )
        conn.commit()

    payload = auth_service.export_account(user_id)
    assert payload["resumes"][0]["raw_text"] == "private resume text"
    assert payload["user_settings"][0]["value"] == "dark"
    assert payload["ml_training_events"][0]["metadata"] == "private label"
    assert payload["company_notes"][0]["notes"] == "private note"
    assert payload["background_tasks"][0]["id"] == "export-task"
    assert payload["scrape_runs"][0]["profile_name"] == "Private search"
    assert "password_hash" not in payload["user"]
    assert "jti" not in payload["auth_sessions"][0]
