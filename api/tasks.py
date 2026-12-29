"""SQLite-backed background task queue/status registry."""
from __future__ import annotations

import importlib
import json
import os
import socket
import threading
import time
import traceback
from contextlib import contextmanager
from contextvars import ContextVar
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from db.database import db_connection, utc_now_iso
from config import get_settings

DEFAULT_TASK_MODE = "thread"
STALE_RUNNING_GRACE_SECONDS = 30
TERMINAL_TASK_RETENTION = 1
_current_task_id: ContextVar[str | None] = ContextVar("current_task_id", default=None)
_user_lifecycle_locks: dict[int, threading.RLock] = {}
_user_lifecycle_locks_guard = threading.Lock()


@contextmanager
def user_task_lifecycle(user_id: int):
    """Serialize task submission/execution with account purge for one user only."""
    with _user_lifecycle_locks_guard:
        lock = _user_lifecycle_locks.setdefault(int(user_id), threading.RLock())
    with lock:
        yield


def _json_dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, default=str)


def _json_load(value: str | None, default: Any = None) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return default


def _callable_ref(fn: Callable[..., Any]) -> str:
    module = getattr(fn, "__module__", "")
    name = getattr(fn, "__qualname__", getattr(fn, "__name__", ""))
    if not module or not name or "<locals>" in name:
        raise ValueError("Background task function must be a top-level callable.")
    return f"{module}:{name}"


def _load_callable(ref: str) -> Callable[..., Any]:
    module_name, _, qualname = ref.partition(":")
    if not module_name or not qualname:
        raise ValueError(f"Invalid task callable reference: {ref}")
    target: Any = importlib.import_module(module_name)
    for part in qualname.split("."):
        target = getattr(target, part)
    if not callable(target):
        raise ValueError(f"Task target is not callable: {ref}")
    return target


def _row_to_task(row: Any) -> dict[str, Any]:
    task = dict(row)
    task["result"] = _json_load(task.get("result"), None)
    return task


def list_tasks(user_id: int, limit: int = 100) -> list[dict[str, Any]]:
    """Return one user's recent tasks newest first."""
    reconcile_stale_running_tasks()
    prune_terminal_tasks(user_id)
    with db_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, kind, label, status, created_at, started_at, finished_at,
                   message, result, error, attempts, worker_id, progress_current,
                   progress_total
            FROM background_tasks
            WHERE user_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (user_id, limit),
        ).fetchall()
    return [_row_to_task(row) for row in rows]


def get_task(task_id: str, user_id: int) -> dict[str, Any] | None:
    """Return one task by ID only when it belongs to the user."""
    reconcile_stale_running_tasks()
    with db_connection() as conn:
        row = conn.execute(
            """
            SELECT id, kind, label, status, created_at, started_at, finished_at,
                   message, result, error, attempts, worker_id, progress_current,
                   progress_total
            FROM background_tasks
            WHERE id = ? AND user_id = ?
            """,
            (task_id, user_id),
        ).fetchone()
    return _row_to_task(row) if row else None


def submit_task(
    kind: str,
    label: str,
    fn: Callable[..., Any],
    *args: Any,
    owner_user_id: int,
    **kwargs: Any,
) -> dict[str, Any]:
    """Queue a task and return its initial status.

    Modes:
    - thread: persist the task and run it in a daemon thread for local UX.
    - sqlite: persist only; run `python -m api.task_worker` out of process.
    - inline: run synchronously, mainly for tests.
    """
    # Fast rejection keeps local submissions from waiting behind an account
    # deletion lock. The same check is repeated inside the lock/insert txn to
    # close the race with deletion beginning immediately afterward.
    with db_connection() as conn:
        if not _user_is_active(conn, owner_user_id):
            raise ValueError("Background task owner must be an active user.")
    with user_task_lifecycle(owner_user_id):
        task_id = uuid4().hex
        payload = {
            "callable": _callable_ref(fn),
            "args": args,
            "kwargs": kwargs,
        }
        now = utc_now_iso()
        with db_connection() as conn:
            if not _user_is_active(conn, owner_user_id):
                raise ValueError("Background task owner must be an active user.")
            conn.execute(
                """
                INSERT INTO background_tasks (
                    id, user_id, kind, label, status, payload, created_at, message
                ) VALUES (?, ?, ?, ?, 'queued', ?, ?, 'Queued')
                """,
                (task_id, owner_user_id, kind, label, _json_dump(payload), now),
            )
            conn.commit()

        current_settings = get_settings()
        mode = current_settings.jobhunter_task_queue_mode or DEFAULT_TASK_MODE
        if current_settings.jobhunter_tasks_inline:
            mode = "inline"
        if mode == "inline":
            run_task(task_id)
        elif mode == "thread":
            thread = threading.Thread(
                target=run_task,
                args=(task_id,),
                name=f"jobhunter-{kind}-{task_id[:8]}",
                daemon=True,
            )
            thread.start()
        elif mode != "sqlite":
            mark_task_failed(task_id, f"Unsupported task queue mode: {mode}")

        return get_task(task_id, owner_user_id) or {
            "id": task_id,
            "kind": kind,
            "label": label,
            "status": "queued",
            "created_at": now,
            "started_at": None,
            "finished_at": None,
            "message": "Queued",
            "result": None,
            "error": None,
            "attempts": 0,
            "worker_id": None,
            "progress_current": None,
            "progress_total": None,
        }


def update_task_progress(
    task_id: str,
    current: int,
    total: int | None = None,
    message: str | None = None,
) -> None:
    """Persist progress for a countable background task."""
    safe_current = max(0, int(current))
    safe_total = None if total is None else max(0, int(total))
    with db_connection() as conn:
        conn.execute(
            """
            UPDATE background_tasks
            SET progress_current = ?,
                progress_total = COALESCE(?, progress_total),
                message = COALESCE(?, message)
            WHERE id = ?
            """,
            (safe_current, safe_total, message, task_id),
        )
        conn.commit()


def update_current_task_progress(
    current: int,
    total: int | None = None,
    message: str | None = None,
) -> None:
    """Persist progress for the task currently running in this worker context."""
    task_id = _current_task_id.get()
    if task_id:
        update_task_progress(task_id, current, total, message)


def claim_next_task(worker_id: str | None = None) -> dict[str, Any] | None:
    """Claim the oldest queued task for an external worker process."""
    worker = worker_id or _default_worker_id()
    with db_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            """
            SELECT background_tasks.*
            FROM background_tasks
            JOIN users ON users.id = background_tasks.user_id
            WHERE background_tasks.status = 'queued'
              AND COALESCE(users.is_active, 1) = 1
            ORDER BY created_at ASC
            LIMIT 1
            """
        ).fetchone()
        if row is None:
            conn.commit()
            return None
        now = utc_now_iso()
        conn.execute(
            """
            UPDATE background_tasks
            SET status = 'running',
                started_at = COALESCE(started_at, ?),
                message = 'Running',
                attempts = attempts + 1,
                worker_id = ?
            WHERE id = ? AND status = 'queued'
            """,
            (now, worker, row["id"]),
        )
        conn.commit()
        claimed = conn.execute("SELECT * FROM background_tasks WHERE id = ?", (row["id"],)).fetchone()
    return _row_to_task(claimed) if claimed else None


def run_task(task_id: str, worker_id: str | None = None) -> dict[str, Any] | None:
    """Claim and execute a specific queued task."""
    task = _claim_task(task_id, worker_id or _default_worker_id())
    if task is None:
        return _get_task_unscoped(task_id)
    return _execute_task(task)


def run_claimed_task(task: dict[str, Any]) -> dict[str, Any] | None:
    """Execute a task already claimed by `claim_next_task`."""
    return _execute_task(task)


def mark_task_failed(task_id: str, message: str) -> None:
    now = utc_now_iso()
    with db_connection() as conn:
        conn.execute(
            """
            UPDATE background_tasks
            SET status = 'failed', finished_at = ?, message = ?, error = ?
            WHERE id = ?
            """,
            (now, message, message, task_id),
        )
        conn.commit()


def reconcile_stale_running_tasks() -> int:
    """Fail running tasks whose recorded local worker process no longer exists."""
    now = utc_now_iso()
    stale_ids: list[str] = []
    with db_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, started_at, worker_id
            FROM background_tasks
            WHERE status = 'running'
            """
        ).fetchall()
        for row in rows:
            if not _task_can_be_reconciled(row["started_at"], row["worker_id"]):
                continue
            stale_ids.append(str(row["id"]))
        if stale_ids:
            conn.executemany(
                """
                UPDATE background_tasks
                SET status = 'failed',
                    finished_at = ?,
                    message = 'Task worker stopped before completing.',
                    error = 'Task worker stopped before completing.'
                WHERE id = ? AND status = 'running'
                """,
                [(now, task_id) for task_id in stale_ids],
            )
            conn.commit()
    return len(stale_ids)


def prune_terminal_tasks(user_id: int, retain: int = TERMINAL_TASK_RETENTION) -> int:
    """Delete one user's older terminal records while preserving every other user's tasks."""
    keep = max(0, int(retain))
    with db_connection() as conn:
        terminal_ids = [
            str(row["id"])
            for row in conn.execute(
                """
                SELECT id
                FROM background_tasks
                WHERE user_id = ? AND status IN ('succeeded', 'failed')
                ORDER BY COALESCE(finished_at, created_at) DESC, created_at DESC
                """,
                (user_id,),
            ).fetchall()
        ]
        delete_ids = terminal_ids[keep:]
        if delete_ids:
            conn.executemany(
                """DELETE FROM background_tasks
                   WHERE id = ? AND user_id = ? AND status IN ('succeeded', 'failed')""",
                [(task_id, user_id) for task_id in delete_ids],
            )
            conn.commit()
    return len(delete_ids)


def work_once(worker_id: str | None = None) -> dict[str, Any] | None:
    """Run one queued task, if any."""
    task = claim_next_task(worker_id)
    if task is None:
        return None
    return run_claimed_task(task)


def work_forever(worker_id: str | None = None, poll_seconds: float = 2.0) -> None:
    """Simple long-running SQLite worker loop."""
    worker = worker_id or _default_worker_id()
    while True:
        if work_once(worker) is None:
            time.sleep(poll_seconds)


def _claim_task(task_id: str, worker_id: str) -> dict[str, Any] | None:
    with db_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            """SELECT background_tasks.*
               FROM background_tasks
               JOIN users ON users.id = background_tasks.user_id
               WHERE background_tasks.id = ?
                 AND COALESCE(users.is_active, 1) = 1""",
            (task_id,),
        ).fetchone()
        if row is None or row["status"] != "queued":
            conn.commit()
            return _row_to_task(row) if row else None
        now = utc_now_iso()
        conn.execute(
            """
            UPDATE background_tasks
            SET status = 'running',
                started_at = COALESCE(started_at, ?),
                message = 'Running',
                attempts = attempts + 1,
                worker_id = ?
            WHERE id = ? AND status = 'queued'
            """,
            (now, worker_id, task_id),
        )
        conn.commit()
        claimed = conn.execute("SELECT * FROM background_tasks WHERE id = ?", (task_id,)).fetchone()
    return _row_to_task(claimed) if claimed else None


def _execute_task(task: dict[str, Any]) -> dict[str, Any] | None:
    task_id = task["id"]
    owner_user_id = int(task["user_id"])
    with user_task_lifecycle(owner_user_id):
        with db_connection() as conn:
            if not _user_is_active(conn, owner_user_id):
                message = "Background task owner is not active."
                conn.execute(
                    """UPDATE background_tasks
                       SET status = 'failed', finished_at = ?, message = ?, error = ?
                       WHERE id = ? AND user_id = ?""",
                    (utc_now_iso(), message, message, task_id, owner_user_id),
                )
                conn.commit()
                return _get_task_unscoped(task_id)

        payload = _json_load(task.get("payload"), {})
        token = _current_task_id.set(task_id)
        try:
            fn = _load_callable(str(payload["callable"]))
            result = fn(*(payload.get("args") or []), **(payload.get("kwargs") or {}))
        except Exception as exc:  # pragma: no cover - provider failures vary
            error = "".join(traceback.format_exception_only(type(exc), exc)).strip()
            now = utc_now_iso()
            with db_connection() as conn:
                conn.execute(
                    """
                    UPDATE background_tasks
                    SET status = 'failed', finished_at = ?, message = ?, error = ?
                    WHERE id = ?
                    """,
                    (now, str(exc), error, task_id),
                )
                conn.commit()
            return _get_task_unscoped(task_id)
        finally:
            _current_task_id.reset(token)

        now = utc_now_iso()
        with db_connection() as conn:
            conn.execute(
                """
                UPDATE background_tasks
                SET status = 'succeeded',
                    finished_at = ?,
                    message = 'Done',
                    result = ?
                WHERE id = ?
                """,
                (now, _json_dump(result), task_id),
            )
            conn.commit()
        return _get_task_unscoped(task_id)


def _get_task_unscoped(task_id: str) -> dict[str, Any] | None:
    """Return a task for trusted worker internals without exposing it through an API path."""
    with db_connection() as conn:
        row = conn.execute("SELECT * FROM background_tasks WHERE id = ?", (task_id,)).fetchone()
    return _row_to_task(row) if row else None


def _user_is_active(conn: Any, user_id: int) -> bool:
    row = conn.execute("SELECT is_active FROM users WHERE id = ?", (user_id,)).fetchone()
    return bool(row and row["is_active"])


def _default_worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


def _task_can_be_reconciled(started_at: str | None, worker_id: str | None) -> bool:
    if not started_at or not worker_id:
        return False
    try:
        started = datetime.fromisoformat(started_at)
    except ValueError:
        return False
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    age_seconds = (datetime.now(timezone.utc) - started).total_seconds()
    if age_seconds < STALE_RUNNING_GRACE_SECONDS:
        return False
    return not _worker_is_alive(worker_id)


def _worker_is_alive(worker_id: str) -> bool:
    host, sep, pid_text = worker_id.rpartition(":")
    if not sep or host != socket.gethostname():
        return True
    try:
        pid = int(pid_text)
    except ValueError:
        return True
    if pid == os.getpid():
        return True
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True
