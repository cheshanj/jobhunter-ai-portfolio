"""API contract tests for versioning, error envelopes, and task records."""
from datetime import datetime, timedelta, timezone
import socket
import sqlite3
import json
import threading
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from api.auth import get_current_user_id as db_get_current_user_id
from api.main import app
from api import tasks as task_service
from api.tasks import get_task, list_tasks, prune_terminal_tasks, run_task, submit_task, user_task_lifecycle
from db import database as db
from services import auth as auth_service


client = TestClient(app)


def _sample_task(value: int) -> dict[str, int]:
    return {"value": value}


_blocking_task_started = threading.Event()
_blocking_task_release = threading.Event()
_inactive_task_called = threading.Event()


def _blocking_task() -> dict[str, bool]:
    _blocking_task_started.set()
    _blocking_task_release.wait(timeout=5)
    return {"done": True}


def _inactive_task() -> None:
    _inactive_task_called.set()


def test_api_v1_health_and_legacy_health_remain_available():
    assert client.get("/api/v1/health").json()["api_version"] == "v1"
    assert client.get("/api/health").json()["api_version"] == "v1"


def test_http_errors_use_structured_envelope():
    resp = client.get("/api/v1/does-not-exist")

    assert resp.status_code == 404
    error = resp.json()["error"]
    assert error["code"] == "not_found"
    assert isinstance(error["message"], str)


def test_validation_errors_include_machine_readable_code():
    resp = client.get("/api/v1/jobs/not-a-number")

    assert resp.status_code in {401, 422}
    error = resp.json()["error"]
    assert error["code"] in {"authentication_required", "validation_failed"}


def test_background_task_records_are_persisted(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "tasks.db")
    monkeypatch.setenv("JOBHUNTER_TASK_QUEUE_MODE", "inline")
    db.init_db()

    task = submit_task("test", "sample", _sample_task, 42, owner_user_id=1)
    saved = get_task(task["id"], 1)

    assert saved is not None
    assert saved["status"] == "succeeded"
    assert saved["result"] == {"value": 42}
    assert saved["attempts"] == 1
    assert "progress_current" in saved
    assert "progress_total" in saved


def test_task_owner_does_not_consume_callable_user_id_kwarg(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "task-payload.db")
    monkeypatch.setenv("JOBHUNTER_TASK_QUEUE_MODE", "sqlite")
    db.init_db()

    task = submit_task(
        "scrape", "profile", _sample_task, 42,
        owner_user_id=1, user_id=1,
    )

    with db.db_connection() as conn:
        row = conn.execute(
            "SELECT user_id, payload FROM background_tasks WHERE id = ?", (task["id"],)
        ).fetchone()
    assert row["user_id"] == 1
    assert json.loads(row["payload"])["kwargs"]["user_id"] == 1


def test_legacy_background_tasks_are_migrated_to_local_user(tmp_path, monkeypatch):
    db_path = tmp_path / "legacy-tasks.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """CREATE TABLE background_tasks (
               id TEXT PRIMARY KEY, kind TEXT NOT NULL, label TEXT, status TEXT NOT NULL,
               payload TEXT NOT NULL, created_at TEXT NOT NULL, started_at TEXT,
               finished_at TEXT, message TEXT, result TEXT, error TEXT,
               attempts INTEGER DEFAULT 0, worker_id TEXT
            )"""
        )
        conn.execute(
            """INSERT INTO background_tasks (id, kind, status, payload, created_at)
               VALUES ('legacy-task', 'test', 'succeeded', '{}', '2026-07-19T00:00:00+00:00')"""
        )

    monkeypatch.setattr(db, "DB_PATH", db_path)
    db.init_db()

    with db.db_connection() as conn:
        migrated = conn.execute(
            "SELECT user_id FROM background_tasks WHERE id = 'legacy-task'"
        ).fetchone()
        user_id_column = next(
            row for row in conn.execute("PRAGMA table_info(background_tasks)")
            if row["name"] == "user_id"
        )
        user_foreign_keys = conn.execute("PRAGMA foreign_key_list(background_tasks)").fetchall()
    assert migrated["user_id"] == 1
    assert user_id_column["notnull"] == 1
    assert any(
        row["table"] == "users" and row["from"] == "user_id" and row["to"] == "id"
        for row in user_foreign_keys
    )
    with db.db_connection() as conn, pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            """INSERT INTO background_tasks
               (id, user_id, kind, status, payload, created_at)
               VALUES ('orphan-task', 9999, 'test', 'queued', '{}', ?)""",
            (db.utc_now_iso(),),
        )


def test_inactive_owner_cannot_submit_or_execute_tasks(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "inactive-task-owner.db")
    monkeypatch.setattr(
        task_service,
        "get_settings",
        lambda: SimpleNamespace(jobhunter_task_queue_mode="sqlite", jobhunter_tasks_inline=False),
    )
    db.init_db()
    _inactive_task_called.clear()

    queued = submit_task("test", "inactive", _inactive_task, owner_user_id=1)
    with db.db_connection() as conn:
        conn.execute("UPDATE users SET is_active = 0 WHERE id = 1")
        conn.commit()

    result = run_task(queued["id"])

    assert result is not None
    assert result["status"] == "queued"
    assert not _inactive_task_called.is_set()
    try:
        submit_task("test", "rejected", _inactive_task, owner_user_id=1)
    except ValueError as exc:
        assert "active user" in str(exc)
    else:
        raise AssertionError("Inactive owner submission should be rejected.")


def test_account_purge_waits_for_running_task_then_removes_tasks(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "task-purge-race.db")
    monkeypatch.setattr(
        task_service,
        "get_settings",
        lambda: SimpleNamespace(jobhunter_task_queue_mode="sqlite", jobhunter_tasks_inline=False),
    )
    db.init_db()
    with db.db_connection() as conn:
        now = db.utc_now_iso()
        conn.execute(
            """INSERT INTO users (id, email, role, is_active, created_at, updated_at)
               VALUES (2, 'task-owner@example.com', 'user', 1, ?, ?)""",
            (now, now),
        )
        conn.commit()

    _blocking_task_started.clear()
    _blocking_task_release.clear()
    running = submit_task("test", "running", _blocking_task, owner_user_id=2)
    queued = submit_task("test", "queued", _sample_task, 1, owner_user_id=2)
    worker = threading.Thread(target=run_task, args=(running["id"],))
    worker.start()
    assert _blocking_task_started.wait(timeout=2)

    deletion = threading.Thread(target=auth_service.delete_account, args=(2,))
    deletion.start()
    time.sleep(0.1)
    assert deletion.is_alive()

    _blocking_task_release.set()
    worker.join(timeout=3)
    deletion.join(timeout=3)
    assert not worker.is_alive()
    assert not deletion.is_alive()

    with db.db_connection() as conn:
        owner = conn.execute("SELECT is_active FROM users WHERE id = 2").fetchone()
        task_count = conn.execute(
            "SELECT COUNT(*) FROM background_tasks WHERE user_id = 2"
        ).fetchone()[0]
    assert owner["is_active"] == 0
    assert task_count == 0
    assert get_task(queued["id"], 2) is None


def test_account_purge_coordinates_with_out_of_process_worker(tmp_path, monkeypatch):
    """The DB lifecycle, not the in-memory lock, must protect worker processes."""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "cross-process-purge.db")
    monkeypatch.setattr(auth_service, "_output_root", lambda: tmp_path / "outputs")
    monkeypatch.setattr(auth_service, "_uploads_root", lambda: tmp_path / "uploads")
    monkeypatch.setattr(
        task_service,
        "get_settings",
        lambda: SimpleNamespace(jobhunter_task_queue_mode="sqlite", jobhunter_tasks_inline=False),
    )
    db.init_db()
    now = db.utc_now_iso()
    with db.db_connection() as conn:
        conn.execute(
            """INSERT INTO users (id, email, display_name, role, is_active, created_at, updated_at)
               VALUES (2, 'worker-owner@example.com', 'Original', 'user', 1, ?, ?)""",
            (now, now),
        )
        conn.execute(
            """INSERT INTO background_tasks
               (id, user_id, kind, status, payload, created_at, started_at, worker_id)
               VALUES ('external-running', 2, 'test', 'running', '{}', ?, ?, 'remote:42')""",
            (now, now),
        )
        conn.execute(
            """INSERT INTO background_tasks
               (id, user_id, kind, status, payload, created_at)
               VALUES ('external-queued', 2, 'test', 'queued', '{}', ?)""",
            (now,),
        )
        conn.commit()

    external_worker_release = threading.Event()

    def external_worker() -> None:
        external_worker_release.wait(timeout=3)
        with db.db_connection() as conn:
            # Simulate user-owned data written near the end of a task running in
            # another process, then durably publish the task's terminal state.
            conn.execute("UPDATE users SET display_name = 'Late worker write' WHERE id = 2")
            conn.execute(
                """INSERT INTO audit_events (user_id, event_type, summary, created_at)
                   VALUES (2, 'late_worker_write', 'late write', ?)""",
                (db.utc_now_iso(),),
            )
            conn.execute(
                """UPDATE background_tasks
                   SET status = 'succeeded', finished_at = ?
                   WHERE id = 'external-running'""",
                (db.utc_now_iso(),),
            )
            conn.commit()

    worker = threading.Thread(target=external_worker)
    worker.start()
    deletion = threading.Thread(target=auth_service.delete_account, args=(2,))
    deletion.start()

    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        with db.db_connection() as conn:
            if conn.execute("SELECT is_active FROM users WHERE id = 2").fetchone()[0] == 0:
                break
        time.sleep(0.01)
    else:
        raise AssertionError("Account was not durably marked inactive before the wait.")

    assert task_service.claim_next_task("other-process:99") is None
    with pytest.raises(ValueError, match="active user"):
        submit_task("test", "rejected", _inactive_task, owner_user_id=2)
    assert deletion.is_alive()

    external_worker_release.set()
    worker.join(timeout=3)
    deletion.join(timeout=3)
    assert not worker.is_alive()
    assert not deletion.is_alive()

    with db.db_connection() as conn:
        owner = conn.execute(
            "SELECT is_active, email, display_name FROM users WHERE id = 2"
        ).fetchone()
        assert dict(owner) == {
            "is_active": 0,
            "email": "deleted-user-2@local.invalid",
            "display_name": "Deleted user",
        }
        assert conn.execute(
            "SELECT COUNT(*) FROM background_tasks WHERE user_id = 2"
        ).fetchone()[0] == 0
        assert conn.execute(
            "SELECT COUNT(*) FROM audit_events WHERE user_id = 2"
        ).fetchone()[0] == 0


def test_account_deletion_timeout_reactivates_account(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "purge-timeout.db")
    monkeypatch.setattr(auth_service, "ACCOUNT_DELETION_TASK_TIMEOUT_SECONDS", 0.02)
    monkeypatch.setattr(auth_service, "ACCOUNT_DELETION_TASK_POLL_SECONDS", 0.005)
    db.init_db()
    now = db.utc_now_iso()
    with db.db_connection() as conn:
        conn.execute(
            """INSERT INTO users (id, email, role, is_active, created_at, updated_at)
               VALUES (2, 'timeout@example.com', 'user', 1, ?, ?)""",
            (now, now),
        )
        conn.execute(
            """INSERT INTO background_tasks
               (id, user_id, kind, status, payload, created_at, started_at, worker_id)
               VALUES ('still-running', 2, 'test', 'running', '{}', ?, ?, 'remote:42')""",
            (now, now),
        )
        conn.commit()

    with pytest.raises(RuntimeError, match="Timed out"):
        auth_service.delete_account(2)

    with db.db_connection() as conn:
        assert conn.execute("SELECT is_active FROM users WHERE id = 2").fetchone()[0] == 1
        assert conn.execute(
            "SELECT status FROM background_tasks WHERE id = 'still-running'"
        ).fetchone()[0] == "running"


def test_user_task_lifecycle_does_not_block_other_users():
    acquired = threading.Event()

    def acquire_other_user() -> None:
        with user_task_lifecycle(2):
            acquired.set()

    with user_task_lifecycle(1):
        thread = threading.Thread(target=acquire_other_user)
        thread.start()
        assert acquired.wait(timeout=1)
    thread.join(timeout=1)


def test_stale_running_background_tasks_are_failed(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "tasks.db")
    db.init_db()
    started = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    dead_worker = f"{socket.gethostname()}:999999"
    with db.db_connection() as conn:
        conn.execute(
            """
            INSERT INTO background_tasks (
                id, user_id, kind, label, status, payload, created_at, started_at,
                message, attempts, worker_id
            ) VALUES (
                'stale-task', 1, 'scrape', 'HR', 'running', '{}', ?, ?,
                'Running', 1, ?
            )
            """,
            (started, started, dead_worker),
        )
        conn.commit()

    task = next(item for item in list_tasks(1) if item["id"] == "stale-task")

    assert task["status"] == "failed"
    assert task["message"] == "Task worker stopped before completing."
    assert task["error"] == "Task worker stopped before completing."


def test_prune_terminal_tasks_keeps_active_and_recent_terminal(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "tasks.db")
    db.init_db()
    with db.db_connection() as conn:
        for index in range(7):
            conn.execute(
                """
                INSERT INTO background_tasks (
                    id, user_id, kind, label, status, payload, created_at, finished_at, message
                ) VALUES (?, 1, 'score', 'score-all', 'failed', '{}', ?, ?, 'failed')
                """,
                (f"terminal-{index}", f"2026-06-02T00:0{index}:00+00:00", f"2026-06-02T00:0{index}:01+00:00"),
            )
        conn.execute(
            """
            INSERT INTO background_tasks (
                id, user_id, kind, label, status, payload, created_at, started_at, message
            ) VALUES (
                'active-task', 1, 'score', 'score-all', 'running', '{}',
                '2026-06-02T00:10:00+00:00', '2026-06-02T00:10:01+00:00', 'Running'
            )
            """
        )
        conn.commit()

    deleted = prune_terminal_tasks(1, retain=1)
    tasks = list_tasks(1)
    task_ids = {task["id"] for task in tasks}

    assert deleted == 6
    assert task_ids == {"active-task", "terminal-6"}


def test_background_tasks_are_isolated_by_user(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "tasks.db")
    monkeypatch.setenv("JOBHUNTER_TASK_QUEUE_MODE", "sqlite")
    db.init_db()
    with db.db_connection() as conn:
        now = db.utc_now_iso()
        conn.execute(
            "INSERT INTO users (id, created_at, updated_at, is_active) VALUES (2, ?, ?, 1)",
            (now, now),
        )
        conn.commit()

    first = submit_task("test", "first", _sample_task, 1, owner_user_id=1)
    second = submit_task("test", "second", _sample_task, 2, owner_user_id=2)

    assert {task["id"] for task in list_tasks(1)} == {first["id"]}
    assert {task["id"] for task in list_tasks(2)} == {second["id"]}
    assert get_task(first["id"], 2) is None
    assert get_task(second["id"], 1) is None

    app.dependency_overrides[db_get_current_user_id] = lambda: 2
    try:
        response = client.get(f"/api/v1/settings/tasks/{first['id']}")
    finally:
        app.dependency_overrides[db_get_current_user_id] = lambda: 1

    assert response.status_code == 404


def test_pruning_one_user_does_not_delete_another_users_tasks(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "tasks.db")
    db.init_db()
    with db.db_connection() as conn:
        now = db.utc_now_iso()
        conn.execute(
            "INSERT INTO users (id, created_at, updated_at, is_active) VALUES (2, ?, ?, 1)",
            (now, now),
        )
        for user_id in (1, 2):
            for index in range(2):
                conn.execute(
                    """INSERT INTO background_tasks
                       (id, user_id, kind, status, payload, created_at, finished_at)
                       VALUES (?, ?, 'test', 'succeeded', '{}', ?, ?)""",
                    (f"user-{user_id}-{index}", user_id, f"2026-07-19T00:0{index}:00+00:00", now),
                )
        conn.commit()

    assert prune_terminal_tasks(1, retain=0) == 2
    with db.db_connection() as conn:
        other_count = conn.execute(
            "SELECT COUNT(*) FROM background_tasks WHERE user_id = 2"
        ).fetchone()[0]
    assert other_count == 2
