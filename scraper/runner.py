"""
scraper/runner.py — orchestrate scraping across job boards
"""
import logging
import time
from contextlib import contextmanager

from .normalizer import normalize_job
from db.database import (
    database_access, get_connection, insert_job, upsert_job_source,
    insert_scrape_run, finish_scrape_run, utc_now_iso,
)
from relevance.scorer import score_relevance
from config import settings as _settings

logger = logging.getLogger(__name__)

# ── Board config ──────────────────────────────────────────────────────────────

# Maps our config names → JobSpy site_name strings
SUPPORTED_BOARDS = {
    "indeed":       "indeed",
    "linkedin":     "linkedin",
    "glassdoor":    "glassdoor",
    "zip_recruiter":"zip_recruiter",
    "google":       "google",
    "craigslist":   "craigslist",
    "jobbank":      "jobbank",
    "workbc":       "workbc",
}

# Seconds to wait between boards (be polite)
INTER_BOARD_DELAY = _settings.scraper_inter_board_delay
COUNTRY_SCOPED_BOARDS = {"indeed", "glassdoor"}
GLASSDOOR_MAX_LOCATION_ATTEMPTS = _settings.glassdoor_max_location_attempts


def _location_fallbacks(location: str) -> list[str]:
    """Return broader location fallbacks for boards with strict parsers."""
    normalized = (location or "").strip()
    fallbacks = [normalized] if normalized else [""]
    if ", BC" in normalized:
        fallbacks.append(normalized.replace(", BC", ", British Columbia"))
    if "," in normalized:
        fallbacks.append(normalized.split(",", 1)[0].strip())
    fallbacks.extend(["British Columbia", "Canada"])
    return list(dict.fromkeys(item for item in fallbacks if item))


def _board_locations(board: str, location: str) -> list[str]:
    """Return board-specific location attempts."""
    if board == "glassdoor":
        return _location_fallbacks(location)[:GLASSDOOR_MAX_LOCATION_ATTEMPTS]
    return [location]


@contextmanager
def _quiet_glassdoor_logs(board: str):
    """Suppress noisy JobSpy Glassdoor parser errors during best-effort retries."""
    if board != "glassdoor":
        yield
        return

    previous_disable_level = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        yield
    finally:
        logging.disable(previous_disable_level)


def _jobspy_kwargs(
    board: str,
    keywords: str,
    location: str,
    results_wanted: int,
    radius_km: int,
    job_type: str | None,
    is_remote: bool,
    country_indeed: str,
) -> dict:
    """Build JobSpy arguments while respecting board-specific country support."""
    kwargs = {
        "site_name": board,
        "search_term": keywords,
        "location": location,
        "distance": max(1, round(radius_km * 0.621371)),
        "results_wanted": results_wanted,
        "job_type": job_type or None,
        "is_remote": is_remote,
    }
    if board in COUNTRY_SCOPED_BOARDS:
        kwargs["country_indeed"] = country_indeed
    return kwargs


# ── Single board scrape ───────────────────────────────────────────────────────

def _scrape_board(
    board: str,
    keywords: str,
    location: str,
    results_wanted: int,
    radius_km: int,
    job_type: str | None,
    is_remote: bool,
    country_indeed: str = "Canada",
) -> list[dict]:
    """
    Call JobSpy for one board. Returns list of raw dicts.
    Returns empty list on any error (we log and continue).
    """
    try:
        if board == "craigslist":
            from .craigslist_adapter import scrape_craigslist

            return scrape_craigslist(
                keywords=keywords,
                location=location,
                results_wanted=results_wanted,
            )
        if board == "jobbank":
            from .workbc import scrape_jobbank

            return scrape_jobbank(
                keywords=keywords,
                location=location,
                results_wanted=results_wanted,
                radius_km=radius_km,
            )
        if board == "workbc":
            from .workbc import scrape_workbc

            return scrape_workbc(
                keywords=keywords,
                location=location,
                results_wanted=results_wanted,
                radius_km=radius_km,
            )

        from jobspy import scrape_jobs

        with _quiet_glassdoor_logs(board):
            df = scrape_jobs(**_jobspy_kwargs(
                board=board,
                keywords=keywords,
                location=location,
                results_wanted=results_wanted,
                radius_km=radius_km,
                job_type=job_type,
                is_remote=is_remote,
                country_indeed=country_indeed,
            ))
        if df is None or df.empty:
            return []
        return df.to_dict(orient="records")
    except Exception as exc:
        logger.warning("%s scrape failed: %s", board, exc)
        return []


def _scrape_board_with_fallbacks(
    board: str,
    keywords: str,
    location: str,
    results_wanted: int,
    radius_km: int,
    job_type: str | None,
    is_remote: bool,
) -> tuple[list[dict], str]:
    """Scrape a board, retrying broader locations where useful."""
    locations = _board_locations(board, location)
    for attempt_location in locations:
        rows = _scrape_board(
            board=board,
            keywords=keywords,
            location=attempt_location,
            results_wanted=results_wanted,
            radius_km=radius_km,
            job_type=job_type,
            is_remote=is_remote,
        )
        if rows:
            return rows, attempt_location
    return [], locations[-1] if locations else location


def _print_profile_summary(name: str, keywords: str, location: str, radius_km: int, boards: list, results_per_board: int, verbose: bool) -> None:
    """Print a concise profile summary when verbose is enabled."""
    if not verbose:
        return
    print(f"\n[scraper] Profile: '{name}'")
    print(f"          Keywords: {keywords}")
    print(f"          Location: {location}")
    print(f"          Radius:   {radius_km} km")
    print(f"          Boards:   {', '.join(boards)}")
    print(f"          Results:  {results_per_board}/board\n")


def _scrape_one_board(
    conn,
    board_key: str,
    keywords: str,
    location: str,
    results_per_board: int,
    radius_km: int,
    job_type,
    is_remote: bool,
    stats: dict,
    verbose: bool,
) -> bool:
    """Scrape a single board, persist results, and score relevance.

    Returns True if a board was scraped (caller should sleep before next board),
    False if the board was skipped.
    """
    board = SUPPORTED_BOARDS.get(board_key)
    if not board:
        logger.warning("Unknown board '%s' - skipping", board_key)
        if verbose:
            print(f"  [!] Unknown board '{board_key}' - skipping")
        return False

    if verbose:
        print(f"  Scraping {board_key}...", end=" ", flush=True)

    raw_rows, used_location = _scrape_board_with_fallbacks(
        board=board,
        keywords=keywords,
        location=location,
        results_wanted=results_per_board,
        radius_km=radius_km,
        job_type=job_type,
        is_remote=is_remote,
    )
    if verbose and used_location != location:
        print(f"(used {used_location})", end=" ")

    board_new, board_dup, board_cross, new_job_ids = _process_raw_rows(
        conn, raw_rows, board_key, keywords, location, stats
    )
    # Commit the inserts before relevance scoring: scoring calls the LLM per job,
    # and holding this write transaction across those round trips locks the
    # database against the API for the whole scrape.
    conn.commit()
    _score_relevance_for_jobs(conn, new_job_ids, keywords)

    if verbose:
        cross_str = f" | cross {board_cross:>3}" if board_cross else ""
        print(f"found {len(raw_rows):>3} | new {board_new:>3} | dup {board_dup:>3}{cross_str}")

    return True


def _score_relevance_for_jobs(conn, new_job_ids: list, keywords: str) -> None:
    """
    Score and persist relevance for a batch of newly inserted jobs.

    Scoring can call the LLM, so each result is committed on its own. That keeps
    the SQLite write lock held for a single UPDATE instead of for the whole
    batch, which would block every concurrent API write during a scrape.
    """
    for job_id, normalized in new_job_ids:
        try:
            result = score_relevance(normalized, keywords)
        except Exception as exc:
            logger.warning("Relevance scoring failed for job %s: %s", job_id, exc)
            continue
        try:
            conn.execute(
                "UPDATE raw_jobs SET relevance_score=?, relevance_flag=?, relevance_reason=? WHERE id=?",
                (result["score"], 1 if result["relevant"] else 0, result["reason"], job_id),
            )
            conn.commit()
        except Exception as exc:
            logger.warning("Saving relevance for job %s failed: %s", job_id, exc)


def _process_raw_rows(conn, raw_rows: list, board_key: str, keywords: str, location: str, stats: dict) -> tuple[int, int, int, list]:
    """Process raw rows returned from a board scrape.

    Returns (board_new, board_dup, board_cross, new_job_ids).
    board_cross counts jobs with a known hash that appeared on a new board.
    """
    board_new = 0
    board_dup = 0
    board_cross = 0
    new_job_ids = []

    for row in raw_rows:
        stats["jobs_found"] += 1
        try:
            normalized = normalize_job(row, board_key, keywords, location)
            inserted = insert_job(conn, normalized)
            source_fields = {
                "source_board": normalized["source_board"],
                "url": normalized.get("url"),
                "job_id_external": normalized.get("job_id_external"),
                "trust_source": normalized.get("trust_source", "commercial"),
                "salary_min": normalized.get("salary_min"),
                "salary_max": normalized.get("salary_max"),
                "salary_currency": normalized.get("salary_currency", "CAD"),
                "salary_interval": normalized.get("salary_interval"),
                "scraped_at": normalized["scraped_at"],
            }
            new_source = upsert_job_source(conn, normalized["hash"], source_fields)
            job_id_row = conn.execute(
                "SELECT id, search_keywords FROM raw_jobs WHERE hash = ?",
                (normalized["hash"],)
            ).fetchone()
            if inserted:
                board_new += 1
                stats["jobs_new"] += 1
                if job_id_row:
                    new_job_ids.append((job_id_row[0], normalized))
            elif new_source:
                board_cross += 1
                stats["jobs_cross_board"] += 1
                if job_id_row and (job_id_row[1] or "").strip() == keywords.strip():
                    new_job_ids.append((job_id_row[0], normalized))
            else:
                board_dup += 1
                stats["jobs_duplicate"] += 1
                if job_id_row and (job_id_row[1] or "").strip() == keywords.strip():
                    new_job_ids.append((job_id_row[0], normalized))
        except Exception as exc:
            stats["jobs_failed"] += 1
            logger.warning("Row failed during %s scrape: %s", board_key, exc)

    return board_new, board_dup, board_cross, new_job_ids


# ── Profile runner ────────────────────────────────────────────────────────────

def run_profile(profile: dict, verbose: bool = True, user_id: int | None = None) -> dict:
    """
    Run a full scrape for one search profile.
    Returns stats dict: {jobs_found, jobs_new, jobs_duplicate, jobs_cross_board, jobs_failed}
    """
    name              = profile["name"]
    keywords          = profile["keywords"]
    location          = profile["location"]
    results_per_board = profile.get("results_per_board", 50)
    radius_km         = int(profile.get("radius_km", 50))
    boards            = profile.get("boards", ["indeed"])
    job_type          = profile.get("job_type")
    is_remote         = bool(profile.get("remote", False))

    started_at = utc_now_iso()

    access_guard = database_access()
    access_guard.__enter__()
    conn = None
    try:
        conn = get_connection()
        run_id = insert_scrape_run(conn, name, started_at, user_id=user_id)
    except Exception:
        if conn is not None:
            conn.close()
        access_guard.__exit__(None, None, None)
        raise

    stats = {
        "jobs_found":     0,
        "jobs_new":       0,
        "jobs_duplicate": 0,
        "jobs_cross_board": 0,
        "jobs_failed":    0,
        "status":         "done",
        "error_msg":      None,
        "finished_at":    None,
    }

    try:
        _print_profile_summary(name, keywords, location, radius_km, boards, results_per_board, verbose)

        for i, board_key in enumerate(boards):
            scraped = _scrape_one_board(
                conn, board_key, keywords, location,
                results_per_board, radius_km, job_type, is_remote,
                stats, verbose,
            )
            if scraped and i < len(boards) - 1:
                time.sleep(INTER_BOARD_DELAY)

    except Exception as exc:
        stats["status"] = "failed"
        stats["error_msg"] = str(exc)
        logger.exception("Scrape run failed for profile '%s'", name)
        raise
    finally:
        stats["finished_at"] = utc_now_iso()
        finish_scrape_run(conn, run_id, stats)
        conn.close()
        access_guard.__exit__(None, None, None)

    if verbose:
        cross = stats["jobs_cross_board"]
        cross_str = f", {cross} cross-board" if cross else ""
        print(f"\n[scraper] Done - {stats['jobs_new']} new jobs, "
              f"{stats['jobs_duplicate']} duplicates{cross_str}, "
              f"{stats['jobs_failed']} failed\n")

    return stats
