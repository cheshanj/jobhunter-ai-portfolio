"""
db/repositories/users.py — User, auth, and identity data access layer.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_user_by_id(conn: sqlite3.Connection, user_id: int) -> dict | None:
    """Return an active user row by id, or None."""
    row = conn.execute(
        "SELECT * FROM users WHERE id = ? AND COALESCE(is_active, 1) = 1", (user_id,)
    ).fetchone()
    return dict(row) if row else None


def get_user_by_email(conn: sqlite3.Connection, email: str) -> dict | None:
    """Return an active user row by email (case-insensitive), or None."""
    row = conn.execute(
        "SELECT * FROM users WHERE LOWER(email) = LOWER(?) AND COALESCE(is_active, 1) = 1",
        (email.strip(),),
    ).fetchone()
    return dict(row) if row else None


def create_user(
    conn: sqlite3.Connection,
    *,
    email: str,
    password_hash: str | None = None,
    display_name: str | None = None,
    avatar_url: str | None = None,
) -> int:
    """Insert a new user row and return its id."""
    now = _now()
    cur = conn.execute(
        """INSERT INTO users
           (email, password_hash, display_name, avatar_url, is_active, created_at, updated_at)
           VALUES (?, ?, ?, ?, 1, ?, ?)""",
        (email.strip().lower(), password_hash, display_name, avatar_url, now, now),
    )
    conn.commit()
    return int(cur.lastrowid)


def touch_user_login(conn: sqlite3.Connection, user_id: int) -> None:
    """Update last_login_at and updated_at timestamps."""
    now = _now()
    conn.execute(
        "UPDATE users SET last_login_at = ?, updated_at = ? WHERE id = ?",
        (now, now, user_id),
    )
    conn.commit()


def create_auth_session(
    conn: sqlite3.Connection, user_id: int, jti: str, expires_at: str
) -> None:
    """Insert a new JWT session record."""
    now = _now()
    conn.execute(
        """INSERT INTO auth_sessions (user_id, jti, created_at, expires_at)
           VALUES (?, ?, ?, ?)""",
        (user_id, jti, now, expires_at),
    )
    conn.commit()


def auth_session_is_active(conn: sqlite3.Connection, user_id: int, jti: str) -> bool:
    """Return True if the session exists, is not revoked, and has not expired."""
    row = conn.execute(
        """SELECT id FROM auth_sessions
           WHERE user_id = ? AND jti = ? AND revoked_at IS NULL AND expires_at > ?""",
        (user_id, jti, _now()),
    ).fetchone()
    return row is not None


def list_active_auth_sessions(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """Return active session rows for a user, newest first."""
    rows = conn.execute(
        """SELECT id, jti, created_at, expires_at, revoked_at
           FROM auth_sessions
           WHERE user_id = ? AND revoked_at IS NULL AND expires_at > ?
           ORDER BY created_at DESC, id DESC""",
        (user_id, _now()),
    ).fetchall()
    return [dict(row) for row in rows]


def revoke_auth_session(conn: sqlite3.Connection, jti: str) -> None:
    """Mark a specific session as revoked."""
    conn.execute(
        "UPDATE auth_sessions SET revoked_at = ? WHERE jti = ? AND revoked_at IS NULL",
        (_now(), jti),
    )
    conn.commit()


def revoke_user_session_by_id(conn: sqlite3.Connection, user_id: int, session_id: int) -> bool:
    """Revoke one active session owned by a user."""
    cur = conn.execute(
        """UPDATE auth_sessions
           SET revoked_at = ?
           WHERE id = ? AND user_id = ? AND revoked_at IS NULL""",
        (_now(), session_id, user_id),
    )
    conn.commit()
    return cur.rowcount > 0


def revoke_other_user_sessions(conn: sqlite3.Connection, user_id: int, current_jti: str) -> int:
    """Revoke all active sessions for a user except the current session."""
    cur = conn.execute(
        """UPDATE auth_sessions
           SET revoked_at = ?
           WHERE user_id = ? AND jti <> ? AND revoked_at IS NULL""",
        (_now(), user_id, current_jti),
    )
    conn.commit()
    return int(cur.rowcount)


def revoke_user_sessions(
    conn: sqlite3.Connection, user_id: int, *, commit: bool = True
) -> None:
    """Revoke all active sessions for a user (used on logout, password change, deactivation)."""
    conn.execute(
        "UPDATE auth_sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL",
        (_now(), user_id),
    )
    if commit:
        conn.commit()


def get_identity(
    conn: sqlite3.Connection, provider: str, provider_subject: str
) -> dict | None:
    """Return a user_identity row by (provider, subject), or None."""
    row = conn.execute(
        "SELECT * FROM user_identities WHERE provider = ? AND provider_subject = ?",
        (provider, provider_subject),
    ).fetchone()
    return dict(row) if row else None


def link_identity(
    conn: sqlite3.Connection,
    *,
    user_id: int,
    provider: str,
    provider_subject: str,
    email: str | None,
    email_verified: bool,
) -> None:
    """Insert or update a provider identity for a user."""
    now = _now()
    conn.execute(
        """INSERT INTO user_identities
           (user_id, provider, provider_subject, email, email_verified, created_at, last_login_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(provider, provider_subject) DO UPDATE SET
               email = excluded.email,
               email_verified = excluded.email_verified,
               last_login_at = excluded.last_login_at""",
        (user_id, provider, provider_subject, email, int(email_verified), now, now),
    )
    conn.commit()


def get_user_identities(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """Return all linked provider identities for a user."""
    rows = conn.execute(
        "SELECT id, provider, email, email_verified, created_at, last_login_at FROM user_identities WHERE user_id = ? ORDER BY provider",
        (user_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def unlink_identity(conn: sqlite3.Connection, user_id: int, provider: str) -> bool:
    """Unlink one non-email provider identity from a user."""
    cur = conn.execute(
        "DELETE FROM user_identities WHERE user_id = ? AND provider = ? AND provider <> 'email'",
        (user_id, provider),
    )
    conn.commit()
    return cur.rowcount > 0


def count_login_methods(conn: sqlite3.Connection, user_id: int) -> int:
    """Return usable login methods: password plus non-email OAuth identities."""
    row = conn.execute(
        "SELECT password_hash FROM users WHERE id = ? AND COALESCE(is_active, 1) = 1",
        (user_id,),
    ).fetchone()
    count = 1 if row and row["password_hash"] else 0
    oauth_count = conn.execute(
        "SELECT COUNT(*) FROM user_identities WHERE user_id = ? AND provider <> 'email'",
        (user_id,),
    ).fetchone()[0]
    return count + int(oauth_count or 0)


def list_users(conn: sqlite3.Connection) -> list[dict]:
    """Return all users (admin view)."""
    rows = conn.execute(
        """SELECT id, email, display_name, role, is_active, created_at, last_login_at
           FROM users
           ORDER BY id"""
    ).fetchall()
    return [dict(r) for r in rows]


def count_active_admins(conn: sqlite3.Connection) -> int:
    """Return the number of active users with role='admin'."""
    row = conn.execute(
        "SELECT COUNT(*) FROM users WHERE role = 'admin' AND COALESCE(is_active, 1) = 1"
    ).fetchone()
    return int(row[0])


def count_active_users(conn: sqlite3.Connection) -> int:
    """Return the number of active user accounts.

    Returns 0 if the ``users`` table does not exist yet (pre-auth SQLite DBs),
    so single-user CLI callers can treat "no users table" the same as "one user".
    """
    try:
        row = conn.execute(
            "SELECT COUNT(*) FROM users WHERE COALESCE(is_active, 1) = 1"
        ).fetchone()
    except sqlite3.OperationalError:
        return 0
    return int(row[0])


def update_user_role(conn: sqlite3.Connection, target_user_id: int, role: str, *, commit: bool = True) -> bool:
    """Update a user's role. Raises ValueError for invalid roles."""
    if role not in {"user", "admin"}:
        raise ValueError("Role must be 'user' or 'admin'.")
    cur = conn.execute(
        "UPDATE users SET role = ?, updated_at = ? WHERE id = ?",
        (role, _now(), target_user_id),
    )
    if commit:
        conn.commit()
    return cur.rowcount > 0


def update_user_password(conn: sqlite3.Connection, user_id: int, password_hash: str, *, commit: bool = True) -> None:
    """Replace the stored password hash for a user."""
    now = _now()
    conn.execute(
        "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
        (password_hash, now, user_id),
    )
    if commit:
        conn.commit()


def create_password_reset_token(
    conn: sqlite3.Connection, user_id: int, token_hash: str, expires_at: str
) -> None:
    """Insert a new password reset token record."""
    now = _now()
    conn.execute(
        """INSERT INTO password_reset_tokens (user_id, token_hash, expires_at, created_at)
           VALUES (?, ?, ?, ?)""",
        (user_id, token_hash, expires_at, now),
    )
    conn.commit()


def consume_password_reset_token(
    conn: sqlite3.Connection, token_hash: str, *, commit: bool = True
) -> int | None:
    """Atomically claim a valid reset token and return its user id."""
    now = _now()
    row = conn.execute(
        """UPDATE password_reset_tokens
           SET used_at = ?
           WHERE token_hash = ? AND used_at IS NULL AND expires_at > ?
           RETURNING user_id""",
        (now, token_hash, now),
    ).fetchone()
    if row is None:
        return None
    if commit:
        conn.commit()
    return int(row["user_id"])


def export_user_account(conn: sqlite3.Connection, user_id: int) -> dict:
    """Return a JSON-serializable export of user-owned account data."""
    tables = {
        "user": (
            "SELECT id, email, display_name, avatar_url, role, is_active, created_at, updated_at, last_login_at FROM users WHERE id = ?",
            (user_id,),
        ),
        "identities": (
            """SELECT provider, provider_subject, email, email_verified, created_at, last_login_at
               FROM user_identities WHERE user_id = ?""",
            (user_id,),
        ),
        "privacy_settings": (
            "SELECT retention_days, generated_retention_days, allow_training_data_use, created_at, updated_at FROM privacy_settings WHERE user_id = ?",
            (user_id,),
        ),
        "job_state": (
            "SELECT job_id, is_bookmarked, is_hidden, viewed_at, notes, updated_at FROM job_user_state WHERE user_id = ?",
            (user_id,),
        ),
        "search_profiles": ("SELECT * FROM search_profiles WHERE user_id = ?", (user_id,)),
        "user_settings": ("SELECT * FROM user_settings WHERE user_id = ?", (user_id,)),
        "resumes": (
            """SELECT id, source_path, file_name, file_type, raw_text, word_count,
                      imported_at, is_active FROM resumes WHERE user_id = ?""",
            (user_id,),
        ),
        "user_profiles": ("SELECT * FROM user_profiles WHERE user_id = ?", (user_id,)),
        "tailored_resumes": ("SELECT * FROM tailored_resumes WHERE user_id = ?", (user_id,)),
        "cover_letters": ("SELECT * FROM cover_letters WHERE user_id = ?", (user_id,)),
        "generated_artifacts": ("SELECT * FROM generated_artifacts WHERE user_id = ?", (user_id,)),
        "applications": ("SELECT * FROM applied_jobs WHERE user_id = ?", (user_id,)),
        "ml_training_events": ("SELECT * FROM ml_training_events WHERE user_id = ?", (user_id,)),
        "company_notes": ("SELECT * FROM company_notes WHERE user_id = ?", (user_id,)),
        "background_tasks": ("SELECT * FROM background_tasks WHERE user_id = ?", (user_id,)),
        "scrape_runs": ("SELECT * FROM scrape_runs WHERE user_id = ?", (user_id,)),
        "auth_sessions": (
            """SELECT id, created_at, expires_at, revoked_at FROM auth_sessions
               WHERE user_id = ?""",
            (user_id,),
        ),
        "password_reset_history": (
            """SELECT id, expires_at, used_at, created_at FROM password_reset_tokens
               WHERE user_id = ?""",
            (user_id,),
        ),
        "scam_overrides": (
            """SELECT id, title, company, override_at, override_reason, prior_scam_score,
                      prior_scam_flag, prior_scam_layer, scam_score, scam_flag, scam_reason
               FROM raw_jobs WHERE override_user_id = ?""",
            (user_id,),
        ),
        "audit_events": (
            "SELECT event_type, entity_type, entity_id, summary, metadata, created_at FROM audit_events WHERE user_id = ?",
            (user_id,),
        ),
    }
    export: dict = {"exported_at": _now(), "user_id": user_id}
    for key, (sql, params) in tables.items():
        rows = conn.execute(sql, params).fetchall()
        if key == "user":
            export[key] = dict(rows[0]) if rows else None
        else:
            export[key] = [dict(r) for r in rows]
    return export


def deactivate_user_account(
    conn: sqlite3.Connection, user_id: int, *, commit: bool = True
) -> None:
    """Soft-delete a user account: clear PII, remove identities, revoke sessions."""
    now = _now()
    conn.execute(
        """UPDATE users
           SET is_active = 0,
               email = 'deleted-user-' || id || '@local.invalid',
               password_hash = NULL,
               display_name = 'Deleted user',
               avatar_url = NULL,
               updated_at = ?
           WHERE id = ?""",
        (now, user_id),
    )
    conn.execute("DELETE FROM user_identities WHERE user_id = ?", (user_id,))
    revoke_user_sessions(conn, user_id, commit=False)
    if commit:
        conn.commit()


def mark_user_account_deleting(conn: sqlite3.Connection, user_id: int) -> bool:
    """Make account deletion visible to task submitters and workers atomically."""
    try:
        conn.execute("BEGIN IMMEDIATE")
        user = conn.execute(
            "SELECT role FROM users WHERE id = ? AND COALESCE(is_active, 1) = 1",
            (user_id,),
        ).fetchone()
        if user is None:
            conn.rollback()
            return False
        if user["role"] == "admin" and count_active_admins(conn) <= 1:
            raise ValueError("last_admin")
        cursor = conn.execute(
            """UPDATE users
               SET is_active = 0, updated_at = ?
               WHERE id = ? AND COALESCE(is_active, 1) = 1""",
            (_now(), user_id),
        )
        conn.commit()
        return cursor.rowcount == 1
    except Exception:
        conn.rollback()
        raise


def restore_user_account_active(conn: sqlite3.Connection, user_id: int) -> None:
    """Roll back the pre-purge deletion marker after a bounded deletion failure."""
    conn.execute(
        "UPDATE users SET is_active = 1, updated_at = ? WHERE id = ?",
        (_now(), user_id),
    )
    conn.commit()


def purge_user_account(conn: sqlite3.Connection, user_id: int) -> None:
    """Purge user-owned records and anonymize the retained account tombstone."""
    delete_tables = (
        "user_identities",
        "job_user_state",
        "privacy_settings",
        "user_settings",
        "ml_training_events",
        "password_reset_tokens",
        "auth_sessions",
        "search_profiles",
        "resumes",
        "user_profiles",
        "applied_jobs",
        "tailored_resumes",
        "cover_letters",
        "generated_artifacts",
        "background_tasks",
        "scrape_runs",
        "company_notes",
        "audit_events",
    )
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """DELETE FROM audit_events
               WHERE entity_type = 'user' AND entity_id = ? AND user_id IS NOT ?""",
            (str(user_id), user_id),
        )
        for table in delete_tables:
            exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
            ).fetchone()
            columns = {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')}
            if exists and "user_id" in columns:
                conn.execute(f'DELETE FROM "{table}" WHERE user_id = ?', (user_id,))

        for table, column in (("raw_jobs", "override_user_id"),):
            columns = {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')}
            if column in columns:
                conn.execute(f'UPDATE "{table}" SET "{column}" = NULL WHERE "{column}" = ?', (user_id,))

        now = _now()
        conn.execute(
            """UPDATE users
               SET is_active = 0,
                   email = 'deleted-user-' || id || '@local.invalid',
                   password_hash = NULL,
                   display_name = 'Deleted user',
                   avatar_url = NULL,
                   last_login_at = NULL,
                   updated_at = ?
               WHERE id = ?""",
            (now, user_id),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
