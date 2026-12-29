"""
db/repositories/jobs.py — Job-domain data access layer.

All functions accept a sqlite3.Connection (or SQLAlchemy Session-compatible object)
for backward compatibility with existing callers via the db/database.py shim.
"""
from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

_PROVINCE_FILTER = "province = ?"
_ALLOWED_JOB_SORT = {
    "scraped_at": "scraped_at",
    "posted_at": "posted_at",
    "relevance_score": "relevance_score",
    "scam_score": "scam_score",
    "company": "company",
    "salary": "salary_sort",
}
_LOCATION_TOKEN_RE = re.compile(r"[A-Za-z0-9]+")


def _location_tokens(value: str | None) -> list[str]:
    if not value:
        return []
    tokens = [token.lower() for token in _LOCATION_TOKEN_RE.findall(value)]
    return [token for token in tokens if token not in {"current", "location", "within", "km"}]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def insert_job(conn: sqlite3.Connection, job: dict) -> bool:
    """Insert a job row. Returns True if inserted, False if duplicate."""
    job = {**job, "trust_source": job.get("trust_source") or "commercial"}
    sql = """
        INSERT OR IGNORE INTO raw_jobs (
            title, company, location, city, province, country,
            job_type, is_remote, salary_min, salary_max,
            salary_currency, salary_interval,
            description, description_len,
            source_board, trust_source, url, job_id_external,
            posted_at, scraped_at, hash,
            search_keywords, search_location
        ) VALUES (
            :title, :company, :location, :city, :province, :country,
            :job_type, :is_remote, :salary_min, :salary_max,
            :salary_currency, :salary_interval,
            :description, :description_len,
            :source_board, :trust_source, :url, :job_id_external,
            :posted_at, :scraped_at, :hash,
            :search_keywords, :search_location
        )
    """
    cursor = conn.execute(sql, job)
    return cursor.rowcount > 0


def upsert_job_source(conn: sqlite3.Connection, job_hash: str, source: dict) -> bool:
    """Record a board's appearance of a job in job_sources.

    Returns True if this is a new (job, board) combination.
    """
    row = conn.execute("SELECT id FROM raw_jobs WHERE hash = ?", (job_hash,)).fetchone()
    if row is None:
        return False
    result = conn.execute(
        """INSERT OR IGNORE INTO job_sources
           (job_id, source_board, url, job_id_external, trust_source,
            salary_min, salary_max, salary_currency, salary_interval, scraped_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            row[0],
            source["source_board"],
            source.get("url"),
            source.get("job_id_external"),
            source.get("trust_source", "commercial"),
            source.get("salary_min"),
            source.get("salary_max"),
            source.get("salary_currency", "CAD"),
            source.get("salary_interval"),
            source["scraped_at"],
        ),
    )
    return result.rowcount > 0


def insert_scrape_run(
    conn: sqlite3.Connection,
    profile_name: str,
    started_at: str,
    user_id: int | None = None,
) -> int:
    """Start a new scrape run log entry. Returns run_id."""
    cursor = conn.execute(
        "INSERT INTO scrape_runs (profile_name, started_at, status, user_id) VALUES (?, ?, 'running', ?)",
        (profile_name, started_at, user_id),
    )
    conn.commit()
    return cursor.lastrowid


def finish_scrape_run(conn: sqlite3.Connection, run_id: int, stats: dict) -> None:
    """Update scrape run with final stats."""
    conn.execute(
        """UPDATE scrape_runs SET
               finished_at      = :finished_at,
               jobs_found       = :jobs_found,
               jobs_new         = :jobs_new,
               jobs_duplicate   = :jobs_duplicate,
               jobs_cross_board = :jobs_cross_board,
               jobs_failed      = :jobs_failed,
               status           = :status,
               error_msg        = :error_msg
           WHERE id = :run_id""",
        {**stats, "jobs_cross_board": stats.get("jobs_cross_board", 0), "run_id": run_id},
    )
    conn.commit()


def get_db_stats(conn: sqlite3.Connection, user_id: int = 1) -> dict:
    """Return summary stats about the database."""
    stats: dict = {}
    stats["total_jobs"] = conn.execute("SELECT COUNT(*) FROM raw_jobs").fetchone()[0]
    stats["boards"] = conn.execute(
        "SELECT source_board, COUNT(*) as n FROM raw_jobs GROUP BY source_board ORDER BY n DESC"
    ).fetchall()
    stats["latest_scrape"] = conn.execute("SELECT MAX(scraped_at) FROM raw_jobs").fetchone()[0]
    stats["total_runs"] = conn.execute("SELECT COUNT(*) FROM scrape_runs").fetchone()[0]
    stats["scam_flagged"] = conn.execute(
        "SELECT COUNT(*) FROM raw_jobs WHERE scam_flag = 1"
    ).fetchone()[0]
    stats["new_jobs_today"] = conn.execute(
        "SELECT COUNT(*) FROM raw_jobs WHERE DATE(scraped_at) = DATE('now')"
    ).fetchone()[0]
    stats["saved_jobs"] = conn.execute(
        "SELECT COUNT(*) FROM job_user_state WHERE user_id = ? AND is_bookmarked = 1",
        (user_id,),
    ).fetchone()[0]
    return stats


def get_recent_jobs(
    conn: sqlite3.Connection,
    user_id: int,
    limit: int = 20,
    offset: int = 0,
    board: str = None,
    province: str = None,
    location_query: str | None = None,
    radius_km: int | None = None,
    location_lat: float | None = None,
    location_lng: float | None = None,
    relevance_filter: str = None,
    keywords: str = None,
    company: str = None,
    date_from: str = None,
    date_to: str = None,
    salary_min: float | None = None,
    salary_max: float | None = None,
    job_type: str | None = None,
    trust_source: str | None = None,
    posting_age: str | None = None,
    salary_interval: str | None = None,
    remote_state: str = "all",
    applied_state: str = "all",
    review_queue: str | None = None,
    saved_only: bool = False,
    hidden_only: bool = False,
    viewed_state: str = "all",
    include_flagged: bool = True,
    sort: str = "scraped_at",
    sort_dir: str = "desc",
) -> tuple[list, int]:
    """Fetch jobs with optional filters. Returns (rows, total_count)."""
    sort_col = _ALLOWED_JOB_SORT.get(sort, "scraped_at")
    direction = "ASC" if str(sort_dir).lower() == "asc" else "DESC"
    where = ["raw_jobs.is_active = 1"]
    params: list = [user_id, user_id]
    if hidden_only:
        where.append("COALESCE(jus.is_hidden, 0) = 1")
    else:
        where.append("COALESCE(jus.is_hidden, 0) = 0")
    if board:
        where.append("raw_jobs.source_board = ?")
        params.append(board)
    if province:
        where.append(f"raw_jobs.{_PROVINCE_FILTER}")
        params.append(province.upper())
    for token in _location_tokens(location_query):
        where.append("""(
            LOWER(COALESCE(raw_jobs.city, '')) LIKE ?
            OR LOWER(COALESCE(raw_jobs.province, '')) LIKE ?
            OR LOWER(COALESCE(raw_jobs.country, '')) LIKE ?
            OR LOWER(COALESCE(raw_jobs.location, '')) LIKE ?
            OR LOWER(COALESCE(raw_jobs.search_location, '')) LIKE ?
        )""")
        like = f"%{token}%"
        params.extend([like, like, like, like, like])
    if relevance_filter == "relevant":
        where.append("raw_jobs.relevance_flag = 1")
    elif relevance_filter == "irrelevant":
        where.append("raw_jobs.relevance_flag = 0")
    if keywords:
        where.append("""(
            raw_jobs.search_keywords LIKE ?
            OR raw_jobs.title LIKE ?
            OR raw_jobs.description LIKE ?
        )""")
        like = f"%{keywords}%"
        params.extend([like, like, like])
    if company:
        where.append("raw_jobs.company LIKE ?")
        params.append(f"%{company}%")
    if date_from:
        where.append("DATE(COALESCE(raw_jobs.posted_at, raw_jobs.scraped_at)) >= DATE(?)")
        params.append(date_from)
    if date_to:
        where.append("DATE(COALESCE(raw_jobs.posted_at, raw_jobs.scraped_at)) <= DATE(?)")
        params.append(date_to)
    if salary_min is not None:
        where.append("COALESCE(raw_jobs.salary_max, raw_jobs.salary_min, 0) >= ?")
        params.append(salary_min)
    if salary_max is not None:
        where.append("COALESCE(raw_jobs.salary_min, raw_jobs.salary_max, 0) <= ?")
        params.append(salary_max)
    if job_type:
        where.append("LOWER(COALESCE(raw_jobs.job_type, '')) = LOWER(?)")
        params.append(job_type)
    if trust_source:
        where.append("LOWER(COALESCE(raw_jobs.trust_source, 'commercial')) = LOWER(?)")
        params.append(trust_source)
    if salary_interval:
        where.append("LOWER(COALESCE(raw_jobs.salary_interval, '')) = LOWER(?)")
        params.append(salary_interval)
    if posting_age == "today":
        where.append("DATE(COALESCE(raw_jobs.posted_at, raw_jobs.scraped_at)) >= DATE('now')")
    elif posting_age == "week":
        where.append("DATE(COALESCE(raw_jobs.posted_at, raw_jobs.scraped_at)) >= DATE('now', '-7 days')")
    elif posting_age == "month":
        where.append("DATE(COALESCE(raw_jobs.posted_at, raw_jobs.scraped_at)) >= DATE('now', '-30 days')")
    if remote_state == "remote":
        where.append("COALESCE(raw_jobs.is_remote, 0) = 1")
    elif remote_state == "onsite":
        where.append("COALESCE(raw_jobs.is_remote, 0) = 0")
    elif remote_state == "hybrid":
        where.append("""(
            LOWER(COALESCE(raw_jobs.title, '')) LIKE '%hybrid%'
            OR LOWER(COALESCE(raw_jobs.location, '')) LIKE '%hybrid%'
            OR LOWER(COALESCE(raw_jobs.description, '')) LIKE '%hybrid%'
        )""")
    if applied_state == "applied":
        where.append("aj.job_id IS NOT NULL")
    elif applied_state == "not_applied":
        where.append("aj.job_id IS NULL")
    if saved_only:
        where.append("COALESCE(jus.is_bookmarked, 0) = 1")
    if viewed_state == "viewed":
        where.append("jus.viewed_at IS NOT NULL")
    elif viewed_state == "unviewed":
        where.append("jus.viewed_at IS NULL")
    if not include_flagged:
        where.append("COALESCE(raw_jobs.scam_flag, 0) = 0")
    if review_queue == "new":
        where.append("jus.viewed_at IS NULL")
        where.append("aj.job_id IS NULL")
    elif review_queue == "good_fit":
        where.append("raw_jobs.relevance_flag = 1")
        where.append("COALESCE(raw_jobs.scam_flag, 0) = 0")
    elif review_queue == "needs_scam_review":
        where.append("(raw_jobs.scam_score IS NULL OR (raw_jobs.scam_score >= 0.3 AND raw_jobs.scam_score < 0.6))")
    elif review_queue == "ready_to_apply":
        where.append("COALESCE(jus.is_bookmarked, 0) = 1")
        where.append("raw_jobs.relevance_flag = 1")
        where.append("COALESCE(raw_jobs.scam_flag, 0) = 0")
        where.append("aj.job_id IS NULL")
    where_sql = f"WHERE {' AND '.join(where)}" if where else ""
    join_sql = """
        LEFT JOIN job_user_state jus ON jus.job_id = raw_jobs.id AND jus.user_id = ?
        LEFT JOIN applied_jobs aj ON aj.job_id = raw_jobs.id AND aj.user_id = ?
    """
    order_expr = (
        "COALESCE(raw_jobs.salary_max, raw_jobs.salary_min, 0)"
        if sort_col == "salary_sort"
        else f"raw_jobs.{sort_col}"
    )
    total = conn.execute(
        f"SELECT COUNT(*) FROM raw_jobs {join_sql} {where_sql}", params
    ).fetchone()[0]
    rows = conn.execute(
        f"""SELECT raw_jobs.*,
                   COALESCE(jus.is_bookmarked, 0) AS is_bookmarked,
                   COALESCE(jus.is_hidden, 0) AS is_hidden,
                   jus.viewed_at AS viewed_at,
                   CASE WHEN aj.job_id IS NOT NULL THEN 1 ELSE 0 END AS applied
            FROM raw_jobs {join_sql} {where_sql}
            ORDER BY {order_expr} {direction}, raw_jobs.id DESC LIMIT ? OFFSET ?""",
        (*params, limit, offset),
    ).fetchall()
    return [dict(r) for r in rows], total


def get_job_by_id(
    conn: sqlite3.Connection, job_id: int, user_id: int | None = None
) -> dict | None:
    """Return one job by ID including per-board sources, or None if not found."""
    if user_id is None:
        row = conn.execute("SELECT * FROM raw_jobs WHERE id = ?", (job_id,)).fetchone()
    else:
        row = conn.execute(
            """SELECT raw_jobs.*,
                      COALESCE(jus.is_bookmarked, 0) AS is_bookmarked,
                      COALESCE(jus.is_hidden, 0) AS is_hidden,
                      jus.viewed_at AS viewed_at,
                      jus.notes AS notes,
                      CASE WHEN aj.job_id IS NOT NULL THEN 1 ELSE 0 END AS applied
               FROM raw_jobs
               LEFT JOIN job_user_state jus ON jus.job_id = raw_jobs.id AND jus.user_id = ?
               LEFT JOIN applied_jobs aj ON aj.job_id = raw_jobs.id AND aj.user_id = ?
               WHERE raw_jobs.id = ?""",
            (user_id, user_id, job_id),
        ).fetchone()
    if row is None:
        return None
    result = dict(row)
    sources = conn.execute(
        """SELECT source_board, url, salary_min, salary_max, salary_currency,
                  salary_interval, trust_source, job_id_external, scraped_at
           FROM job_sources WHERE job_id = ? ORDER BY scraped_at""",
        (job_id,),
    ).fetchall()
    result["sources"] = [dict(s) for s in sources]
    return result


def upsert_job_user_state(
    conn: sqlite3.Connection,
    user_id: int,
    job_id: int,
    *,
    is_bookmarked: int | None = None,
    is_hidden: int | None = None,
    viewed_at: str | None = None,
    notes: str | None = None,
) -> bool:
    """Create or update per-user job state."""
    if get_job_by_id(conn, job_id) is None:
        return False
    now = _now()
    conn.execute(
        """INSERT OR IGNORE INTO job_user_state
           (user_id, job_id, is_bookmarked, is_hidden, viewed_at, updated_at)
           VALUES (?, ?, 0, 0, NULL, ?)""",
        (user_id, job_id, now),
    )
    updates = ["updated_at = ?"]
    p: list = [now]
    if is_bookmarked is not None:
        updates.append("is_bookmarked = ?")
        p.append(int(is_bookmarked))
    if is_hidden is not None:
        updates.append("is_hidden = ?")
        p.append(int(is_hidden))
    if viewed_at is not None:
        updates.append("viewed_at = COALESCE(viewed_at, ?)")
        p.append(viewed_at)
    if notes is not None:
        updates.append("notes = ?")
        p.append(notes)
    p.extend([user_id, job_id])
    conn.execute(
        f"UPDATE job_user_state SET {', '.join(updates)} WHERE user_id = ? AND job_id = ?",
        p,
    )
    conn.commit()
    return True


def mark_job_viewed(conn: sqlite3.Connection, user_id: int, job_id: int) -> bool:
    """Mark a job as viewed in the web feed."""
    return upsert_job_user_state(conn, user_id, job_id, viewed_at=_now())


# Tables that reference raw_jobs.id and must be cleared before a job row is
# deleted. job_sources already cascades, but is listed so counts stay accurate.
_JOB_CHILD_TABLES = (
    "job_sources",
    "job_user_state",
    "ml_training_events",
)


def count_jobs(conn: sqlite3.Connection) -> int:
    """Return the total number of jobs in the shared catalogue."""
    return int(conn.execute("SELECT COUNT(*) FROM raw_jobs").fetchone()[0])


def _protected_job_ids(conn: sqlite3.Connection) -> set[int]:
    """
    Return job ids that must survive a purge.

    A job is protected once the user has acted on it in a way that carries
    history: applied/tracked, tailored a resume, or generated a cover letter.
    """
    protected: set[int] = set()
    for table in ("applied_jobs", "tailored_resumes", "cover_letters"):
        try:
            rows = conn.execute(f"SELECT DISTINCT job_id FROM {table}").fetchall()
        except sqlite3.OperationalError:  # table not present on older databases
            continue
        protected.update(int(row[0]) for row in rows if row[0] is not None)
    return protected


def purge_jobs(
    conn: sqlite3.Connection,
    older_than: str | None = None,
    keep_tracked: bool = True,
) -> dict:
    """
    Delete jobs from the shared catalogue and return counts.

    `older_than` is an ISO 8601 timestamp; when given, only jobs scraped before
    it are removed. When `keep_tracked` is True, jobs with application,
    tailoring, or cover-letter history are preserved.
    """
    if older_than:
        rows = conn.execute(
            "SELECT id FROM raw_jobs WHERE scraped_at IS NOT NULL AND scraped_at < ?",
            (older_than,),
        ).fetchall()
    else:
        rows = conn.execute("SELECT id FROM raw_jobs").fetchall()

    candidates = [int(row[0]) for row in rows]
    protected = _protected_job_ids(conn) if keep_tracked else set()
    target_ids = [job_id for job_id in candidates if job_id not in protected]
    skipped = len(candidates) - len(target_ids)

    deleted = 0
    if target_ids:
        # Chunked so the parameter list stays well inside SQLite's variable limit.
        for start in range(0, len(target_ids), 500):
            chunk = target_ids[start:start + 500]
            placeholders = ",".join("?" for _ in chunk)
            for table in _JOB_CHILD_TABLES:
                try:
                    conn.execute(f"DELETE FROM {table} WHERE job_id IN ({placeholders})", chunk)
                except sqlite3.OperationalError:
                    continue
            cursor = conn.execute(
                f"DELETE FROM raw_jobs WHERE id IN ({placeholders})", chunk
            )
            deleted += cursor.rowcount or 0
        conn.commit()

    return {
        "deleted": deleted,
        "skipped_tracked": skipped,
        "remaining": count_jobs(conn),
    }


def hash_exists(conn: sqlite3.Connection, hash_val: str) -> bool:
    """Check if a job hash already exists (fast duplicate check)."""
    row = conn.execute(
        "SELECT 1 FROM raw_jobs WHERE hash = ? LIMIT 1", (hash_val,)
    ).fetchone()
    return row is not None


def get_scam_list(
    conn: sqlite3.Connection,
    flagged: bool = False,
    limit: int = 20,
    min_score: float | None = None,
    province: str | None = None,
    reason: str | None = None,
) -> list:
    """Fetch scored jobs ordered by scam score descending."""
    where = ["scam_score IS NOT NULL", "scam_layer != 'error'"]
    params: list = []
    if flagged:
        where.append("scam_flag = 1")
    if min_score is not None:
        where.append("scam_score >= ?")
        params.append(min_score)
    if province:
        where.append(_PROVINCE_FILTER)
        params.append(province.upper())
    if reason:
        where.append("LOWER(COALESCE(scam_reason, '')) LIKE ?")
        params.append(f"%{reason.lower()}%")
    rows = conn.execute(
        f"""SELECT raw_jobs.id, raw_jobs.title, raw_jobs.company, raw_jobs.location, raw_jobs.source_board,
                  raw_jobs.scam_score, raw_jobs.scam_flag, raw_jobs.scam_layer, raw_jobs.scam_reason,
                  raw_jobs.override_at, raw_jobs.override_user_id,
                  raw_jobs.prior_scam_score, raw_jobs.prior_scam_flag, raw_jobs.prior_scam_layer,
                  COALESCE(users.display_name, users.email) AS override_reviewer
           FROM raw_jobs
           LEFT JOIN users ON users.id = raw_jobs.override_user_id
           WHERE {' AND '.join(where)}
           ORDER BY raw_jobs.scam_score DESC LIMIT ?""",
        (*params, limit),
    ).fetchall()
    return [dict(r) for r in rows]


def get_unscored_jobs(conn: sqlite3.Connection, limit: int = 200) -> list:
    """Fetch jobs that have not received a scam score yet."""
    rows = conn.execute(
        """SELECT raw_jobs.id, raw_jobs.title, raw_jobs.company, raw_jobs.location, raw_jobs.source_board,
                  raw_jobs.scam_score, raw_jobs.scam_flag, raw_jobs.scam_layer, raw_jobs.scam_reason,
                  raw_jobs.override_at, raw_jobs.override_user_id,
                  raw_jobs.prior_scam_score, raw_jobs.prior_scam_flag, raw_jobs.prior_scam_layer,
                  COALESCE(users.display_name, users.email) AS override_reviewer
           FROM raw_jobs
           LEFT JOIN users ON users.id = raw_jobs.override_user_id
           WHERE raw_jobs.scam_score IS NULL
           ORDER BY raw_jobs.scraped_at DESC, raw_jobs.id DESC
           LIMIT ?""",
        (limit,),
    ).fetchall()
    return [dict(r) for r in rows]


def get_scam_stats(conn: sqlite3.Connection) -> dict:
    """Return scam detection summary statistics."""
    total = conn.execute("SELECT COUNT(*) FROM raw_jobs").fetchone()[0]
    scored = conn.execute(
        "SELECT COUNT(*) FROM raw_jobs WHERE scam_score IS NOT NULL AND scam_layer != 'error'"
    ).fetchone()[0]
    flagged = conn.execute("SELECT COUNT(*) FROM raw_jobs WHERE scam_flag = 1").fetchone()[0]
    by_layer = conn.execute(
        "SELECT scam_layer, COUNT(*) as n FROM raw_jobs "
        "WHERE scam_layer IS NOT NULL AND scam_layer != 'error' GROUP BY scam_layer"
    ).fetchall()
    return {
        "total": total,
        "scored": scored,
        "flagged": flagged,
        "by_layer": [dict(r) for r in by_layer],
    }


def get_ranked_jobs(
    conn: sqlite3.Connection,
    user_id: int,
    candidate_limit: int = 200,
    province: str | None = None,
    board: str | None = None,
    include_flagged: bool = False,
    include_applied: bool = False,
) -> list:
    """Fetch candidate jobs for resume ranking."""
    where = ["is_active = 1"]
    params: list = []
    if not include_applied:
        where.append(
            "NOT EXISTS (SELECT 1 FROM applied_jobs aj WHERE aj.job_id = raw_jobs.id AND aj.user_id = ?)"
        )
        params.append(user_id)
    if not include_flagged:
        where.append("COALESCE(scam_flag, 0) = 0")
    if province:
        where.append(_PROVINCE_FILTER)
        params.append(province)
    if board:
        where.append("source_board = ?")
        params.append(board)
    params.append(candidate_limit)
    rows = conn.execute(
        f"SELECT * FROM raw_jobs WHERE {' AND '.join(where)} ORDER BY scraped_at DESC LIMIT ?",
        params,
    ).fetchall()
    return [dict(r) for r in rows]


def get_company_notes(conn: sqlite3.Connection, user_id: int, company_name: str) -> str | None:
    """Return notes for a company, or None if not set."""
    row = conn.execute(
        "SELECT notes FROM company_notes WHERE user_id = ? AND company_name = ?",
        (user_id, company_name.lower().strip()),
    ).fetchone()
    return row[0] if row else None


def upsert_company_notes(
    conn: sqlite3.Connection, user_id: int, company_name: str, notes: str
) -> None:
    """Save per-user notes for a company (upsert by lowercased name)."""
    now = _now()
    conn.execute(
        """INSERT INTO company_notes (user_id, company_name, notes, updated_at)
           VALUES (?, ?, ?, ?)
           ON CONFLICT(user_id, company_name) DO UPDATE SET
               notes = excluded.notes,
               updated_at = excluded.updated_at""",
        (user_id, company_name.lower().strip(), notes, now),
    )
    conn.commit()


def get_job_timeline(conn: sqlite3.Connection, user_id: int, job_id: int) -> list[dict]:
    """Return chronological event timeline for a job/user pair."""
    job = conn.execute(
        "SELECT posted_at, scraped_at FROM raw_jobs WHERE id = ?", (job_id,)
    ).fetchone()
    if job is None:
        return []

    events: list[dict] = []
    if job["posted_at"]:
        events.append({"event": "posted", "label": "Job posted", "at": job["posted_at"]})
    events.append({"event": "scraped", "label": "Discovered", "at": job["scraped_at"]})

    jus = conn.execute(
        "SELECT viewed_at FROM job_user_state WHERE user_id = ? AND job_id = ?",
        (user_id, job_id),
    ).fetchone()
    if jus and jus["viewed_at"]:
        events.append({"event": "viewed", "label": "Viewed", "at": jus["viewed_at"]})

    for row in conn.execute(
        "SELECT created_at FROM tailored_resumes WHERE user_id = ? AND job_id = ? ORDER BY created_at",
        (user_id, job_id),
    ).fetchall():
        events.append({"event": "tailored", "label": "Resume tailored", "at": row["created_at"]})

    applied = conn.execute(
        "SELECT applied_at, updated_at, status, follow_up_at FROM applied_jobs WHERE user_id = ? AND job_id = ?",
        (user_id, job_id),
    ).fetchone()
    if applied:
        events.append({"event": "applied", "label": "Applied", "at": applied["applied_at"]})
        if applied["follow_up_at"]:
            events.append({
                "event": "follow_up",
                "label": f"Follow-up scheduled: {applied['follow_up_at']}",
                "at": applied["follow_up_at"],
            })
        if applied["status"] != "applied":
            events.append({
                "event": "status",
                "label": f"Status: {applied['status']}",
                "at": applied["updated_at"],
            })

    events.sort(key=lambda e: e["at"] or "")
    return events


def get_board_health(conn: sqlite3.Connection) -> dict:
    """Return per-board job statistics and recent failed scrape runs."""
    board_rows = conn.execute(
        """SELECT source_board,
                  COUNT(*) AS total,
                  ROUND(
                      1.0 * SUM(CASE WHEN description IS NULL OR TRIM(description) = '' THEN 1 ELSE 0 END)
                      / COUNT(*), 2
                  ) AS null_desc_pct,
                  MAX(scraped_at) AS last_scraped
           FROM raw_jobs
           GROUP BY source_board
           ORDER BY total DESC"""
    ).fetchall()
    failed_rows = conn.execute(
        """SELECT profile_name, error_msg, finished_at
           FROM scrape_runs
           WHERE status = 'failed'
           ORDER BY finished_at DESC
           LIMIT 5"""
    ).fetchall()
    trend_rows = conn.execute(
        """SELECT profile_name, status, jobs_found, jobs_failed, finished_at, error_msg
           FROM scrape_runs
           WHERE finished_at IS NOT NULL
           ORDER BY finished_at DESC
           LIMIT 12"""
    ).fetchall()

    boards = []
    for r in board_rows:
        null_pct = float(r["null_desc_pct"] or 0)
        warnings = []
        if null_pct > 0.6:
            warnings.append(f"{int(null_pct * 100)}% of jobs have no description — scraper may be broken")
        boards.append({
            "source_board": r["source_board"],
            "total": r["total"],
            "null_desc_pct": null_pct,
            "last_scraped": r["last_scraped"],
            "warnings": warnings,
        })
    return {
        "boards": boards,
        "failed_runs": [dict(r) for r in failed_rows],
        "trends": [dict(r) for r in trend_rows],
    }


def get_job_with_override_reviewer(conn: sqlite3.Connection, job_id: int) -> dict | None:
    """Return a job row joined with the override reviewer's display name."""
    row = conn.execute(
        """SELECT raw_jobs.*, COALESCE(users.display_name, users.email) AS override_reviewer
           FROM raw_jobs
           LEFT JOIN users ON users.id = raw_jobs.override_user_id
           WHERE raw_jobs.id = ?""",
        (job_id,),
    ).fetchone()
    return dict(row) if row else None


def override_scam_verdict(
    conn: sqlite3.Connection,
    job_id: int,
    flag: bool,
    reason: str,
    reviewer_user_id: int | None,
    now: str,
) -> tuple[bool, dict | None]:
    """Capture prior verdict and apply a manual override. Returns (success, prior)."""
    prior_row = conn.execute(
        "SELECT scam_score, scam_flag, scam_layer FROM raw_jobs WHERE id = ?",
        (job_id,),
    ).fetchone()
    if prior_row is None:
        return False, None
    # Support both sqlite3.Row (dict-like) and plain tuple connections
    if hasattr(prior_row, "keys"):
        prior = dict(prior_row)
    else:
        prior = {"scam_score": prior_row[0], "scam_flag": prior_row[1], "scam_layer": prior_row[2]}
    cur = conn.execute(
        """UPDATE raw_jobs
           SET scam_flag        = ?,
               scam_reason      = ?,
               scam_layer       = 'override',
               scam_score       = COALESCE(scam_score, ?),
               override_at      = ?,
               override_reason  = ?,
               prior_scam_score = ?,
               prior_scam_flag  = ?,
               prior_scam_layer = ?,
               override_user_id = ?
           WHERE id = ?""",
        (
            1 if flag else 0,
            reason,
            1.0 if flag else 0.0,
            now,
            reason,
            prior["scam_score"],
            prior["scam_flag"],
            prior["scam_layer"],
            reviewer_user_id,
            job_id,
        ),
    )
    conn.commit()
    return cur.rowcount > 0, prior


def reset_scam_fields(conn: sqlite3.Connection, job_id: int) -> bool:
    """Clear scam scoring fields so the job re-enters the pipeline on next run."""
    cur = conn.execute(
        """UPDATE raw_jobs
           SET scam_score  = NULL,
               scam_flag   = 0,
               scam_reason = NULL,
               scam_layer  = NULL
           WHERE id = ?""",
        (job_id,),
    )
    conn.commit()
    return cur.rowcount > 0


def update_relevance_score(
    conn: sqlite3.Connection,
    job_id: int,
    score: float,
    flag: int,
    reason: str | None,
) -> None:
    """Persist a freshly computed relevance score for a job."""
    conn.execute(
        "UPDATE raw_jobs SET relevance_score = ?, relevance_flag = ?, relevance_reason = ? WHERE id = ?",
        (score, flag, reason, job_id),
    )
    conn.commit()


def get_ops_dashboard(conn: sqlite3.Connection) -> dict:
    """Return admin/ops dashboard data from local SQLite tables."""
    db_stats = get_db_stats(conn)
    scrape_runs = conn.execute(
        """SELECT id, profile_name, started_at, finished_at, jobs_found, jobs_new,
                  jobs_duplicate, jobs_cross_board, jobs_failed, status, error_msg, user_id
           FROM scrape_runs
           ORDER BY COALESCE(finished_at, started_at) DESC
           LIMIT 50"""
    ).fetchall()
    failed_runs = conn.execute(
        """SELECT id, profile_name, started_at, finished_at, jobs_found, jobs_failed, status, error_msg, user_id
           FROM scrape_runs
           WHERE status = 'failed' OR jobs_failed > 0 OR error_msg IS NOT NULL
           ORDER BY COALESCE(finished_at, started_at) DESC
           LIMIT 25"""
    ).fetchall()
    result_trends = conn.execute(
        """SELECT COALESCE(NULLIF(profile_name, ''), 'unknown') AS source,
                  COUNT(*) AS runs,
                  COALESCE(SUM(jobs_found), 0) AS jobs_found,
                  COALESCE(SUM(jobs_new), 0) AS jobs_new,
                  COALESCE(SUM(jobs_failed), 0) AS jobs_failed,
                  MAX(finished_at) AS last_finished_at
           FROM scrape_runs
           GROUP BY COALESCE(NULLIF(profile_name, ''), 'unknown')
           ORDER BY last_finished_at DESC
           LIMIT 20"""
    ).fetchall()
    llm_failures = conn.execute(
        """SELECT id, title, company, source_board, scam_reason, scam_layer, scraped_at
           FROM raw_jobs
           WHERE scam_layer = 'error' OR scam_score = -1
           ORDER BY scraped_at DESC
           LIMIT 25"""
    ).fetchall()
    error_events = conn.execute(
        """SELECT id, user_id, event_type, entity_type, entity_id, summary, metadata, created_at
           FROM audit_events
           WHERE event_type LIKE '%error%'
              OR event_type LIKE '%failed%'
              OR event_type LIKE '%rate%'
              OR summary LIKE '%error%'
              OR summary LIKE '%failed%'
              OR summary LIKE '%rate%'
           ORDER BY created_at DESC
           LIMIT 25"""
    ).fetchall()
    source_counts = conn.execute(
        """SELECT source_board, COUNT(*) AS total, MAX(scraped_at) AS last_scraped
           FROM raw_jobs
           GROUP BY source_board
           ORDER BY total DESC"""
    ).fetchall()
    return {
        "db_stats": {
            **db_stats,
            "boards": [dict(row) for row in db_stats.get("boards", [])],
        },
        "scrape_runs": [dict(row) for row in scrape_runs],
        "failed_runs": [dict(row) for row in failed_runs],
        "result_trends": [dict(row) for row in result_trends],
        "llm_failures": [dict(row) for row in llm_failures],
        "error_events": [dict(row) for row in error_events],
        "source_counts": [dict(row) for row in source_counts],
    }
