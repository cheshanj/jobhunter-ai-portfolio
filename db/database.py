"""
db/database.py — SQLite connection and query helpers (compatibility shim).

Domain query functions live in db/repositories/. This module keeps connection,
startup migration, backup, and backward-compatible re-export responsibilities
for existing callers.
"""
import sqlite3
import logging
import threading
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "data" / "jobhunter.db"
SCHEMA_PATH = Path(__file__).parent / "schema.sql"
logger = logging.getLogger(__name__)

_PROVINCE_FILTER = "province = ?"
_BUSY_TIMEOUT_MS: int | None = None


class _DatabaseMaintenanceGate:
    """Reader/writer gate used to quiesce SQLite access during maintenance."""

    def __init__(self) -> None:
        self._condition = threading.Condition(threading.RLock())
        self._readers = 0
        self._writer_thread: int | None = None
        self._writer_depth = 0
        self._waiting_writers = 0

    @contextmanager
    def access(self):
        thread_id = threading.get_ident()
        with self._condition:
            if self._writer_thread == thread_id:
                yield_directly = True
            else:
                yield_directly = False
                while self._writer_thread is not None or self._waiting_writers:
                    self._condition.wait()
                self._readers += 1
        try:
            yield
        finally:
            if not yield_directly:
                with self._condition:
                    self._readers -= 1
                    if self._readers == 0:
                        self._condition.notify_all()

    @contextmanager
    def maintenance(self):
        thread_id = threading.get_ident()
        with self._condition:
            if self._writer_thread == thread_id:
                self._writer_depth += 1
            else:
                self._waiting_writers += 1
                try:
                    while self._writer_thread is not None or self._readers:
                        self._condition.wait()
                    self._writer_thread = thread_id
                    self._writer_depth = 1
                finally:
                    self._waiting_writers -= 1
        try:
            yield
        finally:
            with self._condition:
                self._writer_depth -= 1
                if self._writer_depth == 0:
                    self._writer_thread = None
                    self._condition.notify_all()


_DATABASE_MAINTENANCE_GATE = _DatabaseMaintenanceGate()


def database_access():
    """Return a context manager for ordinary application database access."""
    return _DATABASE_MAINTENANCE_GATE.access()


def database_maintenance():
    """Return an exclusive, process-wide database maintenance context."""
    return _DATABASE_MAINTENANCE_GATE.maintenance()


def utc_now_iso() -> str:
    """Return the current UTC time as an ISO 8601 string with timezone offset."""
    return datetime.now(timezone.utc).isoformat()


def busy_timeout_ms() -> int:
    """Return the configured SQLite busy timeout, loaded once per process."""
    global _BUSY_TIMEOUT_MS
    if _BUSY_TIMEOUT_MS is None:
        from config import get_settings

        _BUSY_TIMEOUT_MS = int(get_settings().database_busy_timeout_ms)
    return _BUSY_TIMEOUT_MS


def reset_busy_timeout_cache() -> None:
    """Clear the cached busy timeout so settings changes take effect."""
    global _BUSY_TIMEOUT_MS
    _BUSY_TIMEOUT_MS = None


def get_connection() -> sqlite3.Connection:
    """Return a configured SQLite connection."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    timeout_ms = busy_timeout_ms()
    conn = sqlite3.connect(str(DB_PATH), timeout=timeout_ms / 1000)
    conn.row_factory = sqlite3.Row          # rows behave like dicts
    conn.execute("PRAGMA journal_mode=WAL") # safer concurrent writes
    conn.execute("PRAGMA foreign_keys=ON")
    # Wait for long background writers (scrape/score-all) instead of raising
    # "database is locked" at the default 5s ceiling.
    conn.execute(f"PRAGMA busy_timeout={timeout_ms}")
    return conn


@contextmanager
def db_connection():
    """Context manager that always closes the connection on exit."""
    with database_access():
        conn = get_connection()
        try:
            yield conn
        finally:
            conn.close()


def init_db() -> None:
    """Create all tables if they don't exist yet, then run any pending Alembic migrations."""
    with database_maintenance():
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(DB_PATH))
        conn.row_factory = sqlite3.Row
        try:
            conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
            _migrate(conn)
            conn.commit()
        finally:
            conn.close()
        from db.init import run_migrations
        run_migrations(f"sqlite:///{DB_PATH.resolve().as_posix()}")
        logger.info("Database ready at %s", DB_PATH)


_TEXT_NULL = "TEXT DEFAULT NULL"
_INT_NULL  = "INTEGER DEFAULT NULL"
_REAL_NULL = "REAL DEFAULT NULL"


def _migrate(conn: sqlite3.Connection) -> None:
    """Add columns that were introduced after the initial schema."""
    raw_jobs_columns = [
        ("relevance_score",  _REAL_NULL),
        ("relevance_flag",   _INT_NULL),
        ("relevance_reason", _TEXT_NULL),
        ("trust_source",     "TEXT DEFAULT 'commercial'"),
        ("override_at",      _TEXT_NULL),
        ("override_reason",  _TEXT_NULL),
        ("prior_scam_score", _REAL_NULL),
        ("prior_scam_flag",  _INT_NULL),
        ("prior_scam_layer", _TEXT_NULL),
        ("override_user_id", _INT_NULL),
    ]
    existing = {row[1] for row in conn.execute("PRAGMA table_info(raw_jobs)").fetchall()}
    for col_name, col_def in raw_jobs_columns:
        if col_name not in existing:
            conn.execute(f"ALTER TABLE raw_jobs ADD COLUMN {col_name} {col_def}")

    _ensure_columns(conn, "users", [
        ("email", _TEXT_NULL),
        ("password_hash", _TEXT_NULL),
        ("display_name", _TEXT_NULL),
        ("avatar_url", _TEXT_NULL),
        ("role", "TEXT DEFAULT 'user'"),
        ("is_active", "INTEGER DEFAULT 1"),
        ("last_login_at", _TEXT_NULL),
    ])
    _ensure_columns(conn, "scrape_runs", [
        ("jobs_cross_board", "INTEGER DEFAULT 0"),
        ("user_id", _INT_NULL),
    ])
    _ensure_columns(conn, "resumes", [("user_id", "INTEGER NOT NULL DEFAULT 1")])
    _ensure_columns(conn, "search_profiles", [("user_id", "INTEGER NOT NULL DEFAULT 1")])
    _remove_legacy_search_profile_name_unique(conn)
    _ensure_columns(conn, "user_profiles", [
        ("phone_country_code", "TEXT DEFAULT '+1'"),
        ("country", "TEXT DEFAULT 'Canada'"),
        ("postal_code", _TEXT_NULL),
    ])
    _ensure_columns(conn, "background_tasks", [
        ("user_id", _INT_NULL),
        ("progress_current", _INT_NULL),
        ("progress_total", _INT_NULL),
    ])

    conn.execute("""
        CREATE TABLE IF NOT EXISTS user_identities (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id          INTEGER NOT NULL REFERENCES users(id),
            provider         TEXT NOT NULL,
            provider_subject TEXT NOT NULL,
            email            TEXT,
            email_verified   INTEGER DEFAULT 0,
            created_at       TEXT NOT NULL,
            last_login_at    TEXT DEFAULT NULL,
            UNIQUE(provider, provider_subject)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS job_user_state (
            user_id       INTEGER NOT NULL REFERENCES users(id),
            job_id        INTEGER NOT NULL REFERENCES raw_jobs(id),
            is_bookmarked INTEGER DEFAULT 0,
            is_hidden     INTEGER DEFAULT 0,
            viewed_at     TEXT DEFAULT NULL,
            notes         TEXT DEFAULT NULL,
            updated_at    TEXT NOT NULL,
            PRIMARY KEY (user_id, job_id)
        )
    """)
    _ensure_columns(conn, "job_user_state", [("notes", "TEXT DEFAULT NULL")])
    conn.execute("""
        CREATE TABLE IF NOT EXISTS privacy_settings (
            user_id                  INTEGER PRIMARY KEY REFERENCES users(id),
            retention_days           INTEGER DEFAULT 365,
            generated_retention_days INTEGER DEFAULT 90,
            allow_training_data_use  INTEGER DEFAULT 0,
            created_at               TEXT NOT NULL,
            updated_at               TEXT NOT NULL
        )
    """)
    _ensure_columns(conn, "privacy_settings", [("allow_training_data_use", "INTEGER DEFAULT 0")])
    conn.execute("""
        CREATE TABLE IF NOT EXISTS user_settings (
            user_id    INTEGER NOT NULL REFERENCES users(id),
            key        TEXT NOT NULL,
            value      TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (user_id, key)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS audit_events (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER REFERENCES users(id),
            event_type  TEXT NOT NULL,
            entity_type TEXT,
            entity_id   TEXT,
            summary     TEXT,
            metadata    TEXT,
            created_at  TEXT NOT NULL
        )
    """)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_audit_events_user_created ON audit_events(user_id, created_at)"
    )
    conn.execute("""
        CREATE TABLE IF NOT EXISTS ml_training_events (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL REFERENCES users(id),
            job_id      INTEGER REFERENCES raw_jobs(id),
            event_type  TEXT NOT NULL,
            label       TEXT NOT NULL,
            weight      REAL DEFAULT 1.0,
            metadata    TEXT,
            created_at  TEXT NOT NULL
        )
    """)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_ml_training_events_user_created ON ml_training_events(user_id, created_at)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_ml_training_events_job ON ml_training_events(job_id)"
    )
    conn.execute("""
        CREATE TABLE IF NOT EXISTS password_reset_tokens (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id    INTEGER NOT NULL REFERENCES users(id),
            token_hash TEXT NOT NULL UNIQUE,
            expires_at TEXT NOT NULL,
            used_at    TEXT DEFAULT NULL,
            created_at TEXT NOT NULL
        )
    """)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_password_reset_user ON password_reset_tokens(user_id, expires_at)"
    )
    conn.execute("""
        CREATE TABLE IF NOT EXISTS auth_sessions (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id    INTEGER NOT NULL REFERENCES users(id),
            jti        TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            revoked_at TEXT DEFAULT NULL
        )
    """)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_auth_sessions_user ON auth_sessions(user_id, expires_at, revoked_at)"
    )
    now = utc_now_iso()
    conn.execute(
        "INSERT OR IGNORE INTO users (id, created_at, updated_at, is_active) VALUES (1, ?, ?, 1)",
        (now, now),
    )
    # Legacy task rows predate tenant ownership. Assign them to the legacy local
    # user so upgrades preserve task history without exposing it to newer users.
    conn.execute("UPDATE background_tasks SET user_id = 1 WHERE user_id IS NULL")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_background_tasks_user_status "
        "ON background_tasks(user_id, status, created_at)"
    )

    # tailored_resumes may exist from before gap_report was added
    tr_table_exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='tailored_resumes'"
    ).fetchone()
    if tr_table_exists:
        tr_existing = {row[1] for row in conn.execute("PRAGMA table_info(tailored_resumes)").fetchall()}
        if "gap_report" not in tr_existing:
            conn.execute("ALTER TABLE tailored_resumes ADD COLUMN gap_report TEXT DEFAULT NULL")
        if "archived_at" not in tr_existing:
            conn.execute("ALTER TABLE tailored_resumes ADD COLUMN archived_at TEXT DEFAULT NULL")

    conn.execute("""
        CREATE TABLE IF NOT EXISTS applied_jobs (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id             INTEGER NOT NULL,
            job_id              INTEGER NOT NULL REFERENCES raw_jobs(id),
            applied_at          TEXT NOT NULL,
            status              TEXT DEFAULT 'applied',
            notes               TEXT,
            follow_up_at        TEXT,
            contact_person      TEXT,
            application_url      TEXT,
            portal_login_note   TEXT,
            interview_date      TEXT,
            next_action         TEXT,
            follow_up_notes     TEXT,
            rejection_reason    TEXT,
            updated_at          TEXT NOT NULL,
            tailored_resume_id  INTEGER DEFAULT NULL REFERENCES tailored_resumes(id),
            cover_letter_id     INTEGER DEFAULT NULL REFERENCES cover_letters(id),
            UNIQUE(user_id, job_id)
        )
    """)
    _ensure_columns(conn, "applied_jobs", [
        ("tailored_resume_id", "INTEGER DEFAULT NULL"),
        ("cover_letter_id", "INTEGER DEFAULT NULL"),
        ("contact_person", "TEXT DEFAULT NULL"),
        ("application_url", "TEXT DEFAULT NULL"),
        ("portal_login_note", "TEXT DEFAULT NULL"),
        ("interview_date", "TEXT DEFAULT NULL"),
        ("next_action", "TEXT DEFAULT NULL"),
        ("follow_up_notes", "TEXT DEFAULT NULL"),
        ("rejection_reason", "TEXT DEFAULT NULL"),
    ])
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_applied_jobs_user_status ON applied_jobs(user_id, status)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_applied_jobs_follow_up ON applied_jobs(user_id, follow_up_at)"
    )

    conn.execute("""
        CREATE TABLE IF NOT EXISTS cover_letters (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id      INTEGER NOT NULL,
            job_id       INTEGER NOT NULL REFERENCES raw_jobs(id),
            created_at   TEXT NOT NULL,
            content      TEXT NOT NULL,
            approved     INTEGER DEFAULT 0,
            exported_at  TEXT,
            export_path  TEXT,
            archived_at  TEXT DEFAULT NULL
        )
    """)
    _ensure_columns(conn, "cover_letters", [
        ("archived_at", "TEXT DEFAULT NULL"),
    ])
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_cover_letters_user_job ON cover_letters(user_id, job_id)"
    )
    conn.execute("""
        CREATE TABLE IF NOT EXISTS generated_artifacts (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id        INTEGER NOT NULL REFERENCES users(id),
            artifact_type  TEXT NOT NULL,
            source_table   TEXT,
            source_id      INTEGER,
            job_id         INTEGER REFERENCES raw_jobs(id),
            file_path      TEXT NOT NULL UNIQUE,
            file_name      TEXT NOT NULL,
            mime_type      TEXT,
            file_size      INTEGER DEFAULT 0,
            created_at     TEXT NOT NULL,
            downloaded_at  TEXT DEFAULT NULL,
            deleted_at     TEXT DEFAULT NULL
        )
    """)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_generated_artifacts_user ON generated_artifacts(user_id, deleted_at)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_generated_artifacts_source ON generated_artifacts(source_table, source_id)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_resumes_user_active ON resumes(user_id, is_active)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_search_profiles_user_name ON search_profiles(user_id, name)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_job_user_state_user ON job_user_state(user_id)"
    )

    conn.execute("""
        CREATE TABLE IF NOT EXISTS job_sources (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id           INTEGER NOT NULL REFERENCES raw_jobs(id) ON DELETE CASCADE,
            source_board     TEXT NOT NULL,
            url              TEXT,
            job_id_external  TEXT,
            trust_source     TEXT DEFAULT 'commercial',
            salary_min       REAL,
            salary_max       REAL,
            salary_currency  TEXT DEFAULT 'CAD',
            salary_interval  TEXT,
            scraped_at       TEXT NOT NULL,
            UNIQUE(job_id, source_board)
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_job_sources_job ON job_sources(job_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_job_sources_board ON job_sources(source_board)")

    conn.execute("""
        CREATE TABLE IF NOT EXISTS company_notes (
            user_id      INTEGER NOT NULL REFERENCES users(id),
            company_name TEXT NOT NULL,
            notes        TEXT NOT NULL DEFAULT '',
            updated_at   TEXT NOT NULL,
            PRIMARY KEY (user_id, company_name)
        )
    """)

    # Verify dedup hash uniqueness constraint. PRAGMA metadata also covers
    # SQLite autoindexes, whose sqlite_master.sql value is NULL.
    hash_unique = False
    for index_row in conn.execute("PRAGMA index_list(raw_jobs)").fetchall():
        if not index_row["unique"]:
            continue
        index_name = str(index_row["name"]).replace('"', '""')
        index_columns = conn.execute(f'PRAGMA index_info("{index_name}")').fetchall()
        if any(column["name"] == "hash" for column in index_columns):
            hash_unique = True
            break
    if not hash_unique:
        logger.warning(
            "raw_jobs.hash lacks a UNIQUE index — duplicate jobs may slip through. "
            "Re-initialize the database to fix: back up data, delete jobhunter.db, run 'jobhunter init'."
        )

    conn.commit()


def _ensure_columns(conn: sqlite3.Connection, table: str, columns: list[tuple[str, str]]) -> None:
    existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    for col_name, col_def in columns:
        if col_name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}")


def _remove_legacy_search_profile_name_unique(conn: sqlite3.Connection) -> None:
    """Rebuild legacy search_profiles tables that still have UNIQUE(name)."""
    legacy_unique_name = False
    for index_row in conn.execute("PRAGMA index_list(search_profiles)").fetchall():
        if not index_row["unique"]:
            continue
        index_name = str(index_row["name"]).replace('"', '""')
        columns = [
            column["name"]
            for column in conn.execute(f'PRAGMA index_info("{index_name}")').fetchall()
        ]
        if columns == ["name"]:
            legacy_unique_name = True
            break
    if not legacy_unique_name:
        return

    logger.info("Removing legacy global UNIQUE(name) constraint from search_profiles")
    conn.execute("DROP INDEX IF EXISTS idx_search_profiles_user_name")
    conn.execute("ALTER TABLE search_profiles RENAME TO search_profiles_legacy_unique")
    conn.execute("""
        CREATE TABLE search_profiles (
            id                INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id           INTEGER NOT NULL DEFAULT 1,
            name              TEXT NOT NULL,
            keywords          TEXT NOT NULL,
            location          TEXT NOT NULL,
            radius_km         INTEGER DEFAULT 50,
            boards            TEXT NOT NULL,
            results_per_board INTEGER DEFAULT 50,
            remote            INTEGER DEFAULT 0,
            job_type          TEXT DEFAULT NULL,
            is_active         INTEGER DEFAULT 1,
            created_at        TEXT NOT NULL,
            last_run_at       TEXT DEFAULT NULL
        )
    """)
    conn.execute("""
        INSERT INTO search_profiles
            (id, user_id, name, keywords, location, radius_km, boards, results_per_board,
             remote, job_type, is_active, created_at, last_run_at)
        SELECT id, user_id, name, keywords, location, radius_km, boards, results_per_board,
               remote, job_type, is_active, created_at, last_run_at
        FROM search_profiles_legacy_unique
    """)
    conn.execute("DROP TABLE search_profiles_legacy_unique")

# Backward-compatible domain exports. New code should import from db.repositories.* directly.
from db.repositories.applications import (  # noqa: E402,F401
    get_due_follow_ups,
    get_pipeline,
    mark_applied,
    set_follow_up,
    update_status,
)
from db.repositories.cover_letters import (  # noqa: E402,F401
    archive_cover_letter,
    approve_cover_letter,
    get_cover_letter,
    get_cover_letter_by_id,
    insert_cover_letter,
    mark_cover_letter_exported,
    update_cover_letter_content,
)
from db.repositories.jobs import (  # noqa: E402,F401
    finish_scrape_run,
    get_board_health,
    get_company_notes,
    get_db_stats,
    get_job_by_id,
    get_job_timeline,
    get_job_with_override_reviewer,
    get_ops_dashboard,
    get_ranked_jobs,
    get_recent_jobs,
    get_scam_list,
    get_scam_stats,
    hash_exists,
    insert_job,
    insert_scrape_run,
    mark_job_viewed,
    override_scam_verdict,
    reset_scam_fields,
    update_relevance_score,
    upsert_company_notes,
    upsert_job_source,
    upsert_job_user_state,
)
from db.repositories.resume import (  # noqa: E402,F401
    activate_resume,
    archive_tailored_resume,
    delete_resume,
    generated_artifact_stats,
    get_active_resume,
    get_resume_by_id,
    get_tailored_resume,
    get_tailored_resume_by_id,
    get_user_profile,
    insert_resume,
    list_cover_letters_for_job,
    list_generated_artifacts,
    list_generated_artifacts_for_source,
    list_resumes,
    list_tailored_resumes_for_job,
    mark_generated_artifacts_deleted,
    mark_tailored_resume_exported,
    record_generated_artifact,
    save_tailored_resume,
    set_application_attachments,
    update_tailored_resume_changes,
    upsert_user_profile,
)
from db.repositories.settings import (  # noqa: E402,F401
    get_privacy_settings,
    get_user_setting,
    list_audit_events,
    record_audit_event,
    update_privacy_settings,
    update_user_setting,
)
from db.repositories.users import (  # noqa: E402,F401
    auth_session_is_active,
    consume_password_reset_token,
    count_active_users,
    count_login_methods,
    create_auth_session,
    create_password_reset_token,
    create_user,
    deactivate_user_account,
    export_user_account,
    get_identity,
    get_user_by_email,
    get_user_by_id,
    get_user_identities,
    link_identity,
    list_active_auth_sessions,
    list_users,
    revoke_auth_session,
    revoke_other_user_sessions,
    revoke_user_session_by_id,
    revoke_user_sessions,
    touch_user_login,
    unlink_identity,
    update_user_password,
    update_user_role,
)


def backup_database(destination: Path) -> Path:
    """Create a transactionally coherent SQLite snapshot at destination."""
    with database_access():
        destination.parent.mkdir(parents=True, exist_ok=True)
        with closing(get_connection()) as source, closing(
            sqlite3.connect(str(destination))
        ) as target:
            source.backup(target)
    return destination
