"""
main.py — JobHunter AI CLI
"""
import json
import sys
import hashlib
import logging
from pathlib import Path
import subprocess
import shutil
from datetime import datetime, timezone

import click
from rich.console import Console
from rich.table import Table
from rich.markup import escape
from rich import box

from db.database import (
    init_db, get_connection, db_connection, get_db_stats, get_recent_jobs,
    insert_job, insert_resume, get_active_resume, get_job_by_id, get_user_profile,
    save_tailored_resume, mark_tailored_resume_exported, utc_now_iso,
    get_scam_list, get_scam_stats, get_ranked_jobs, count_active_users,
)
import services.jobs as jobs_service
from candidate_profile.fields import certification_lines, skill_name
from db.repositories.jobs import count_jobs
from scraper.runner import run_profile, SUPPORTED_BOARDS

console = Console()

CONFIG_PATH = Path(__file__).parent / "config" / "search_profiles.json"

_NO_RESUME_IMPORTED_MSG = "[yellow]No resume imported yet.[/yellow]"
_STATUS_OK = "[green]OK[/green]"
_STATUS_BLOCKED = "[red]BLOCKED[/red]"


class CliUserResolutionError(click.ClickException):
    """Raised when the CLI cannot safely decide which account to act as."""


def get_current_user_id(conn=None) -> int:
    """Return the account the CLI should act as.

    Single-user shim: defaults to user 1. To prevent CLI writes from silently
    landing in user 1's data once the DB is shared, this refuses to run when the
    DB holds more than one active account unless ``cli_user_id`` is explicitly
    configured (env ``CLI_USER_ID``) to name the target account.

    Pass ``conn`` when already inside a ``db_connection()`` context so the check
    reuses that connection instead of opening its own.
    """
    from config import settings
    from db.database import get_user_by_id, list_users

    configured = settings.cli_user_id

    def _resolve(active_conn) -> int:
        active_users = count_active_users(active_conn)
        # 0 = no users table yet (pre-auth DB): retain the compatibility shim.
        if active_users == 0:
            return configured
        explicitly_configured = "cli_user_id" in settings.model_fields_set
        if explicitly_configured:
            if get_user_by_id(active_conn, configured) is None:
                raise CliUserResolutionError(
                    f"CLI_USER_ID={configured} does not match an active account in this database."
                )
            return configured
        if active_users == 1:
            # Do not assume the sole account is user 1: account deletion/recreation can
            # leave a different identity as the only active account.
            active = [user for user in list_users(active_conn) if user.get("is_active", 1)]
            if len(active) == 1:
                return int(active[0]["id"])
            raise CliUserResolutionError("Could not resolve the sole active CLI account.")
        # Multi-user DB — require an explicit, existing target account.
        if not explicitly_configured:
            raise CliUserResolutionError(
                f"This database has {active_users} active accounts, but the CLI runs "
                "as a single user. Set CLI_USER_ID to the account you intend to act as "
                "(e.g. CLI_USER_ID=3) before running CLI commands that touch user data."
            )
        return configured

    if conn is not None:
        return _resolve(conn)
    try:
        with db_connection() as own_conn:
            return _resolve(own_conn)
    except CliUserResolutionError:
        raise
    except Exception:
        # DB not ready (pre-init) — fall back to the shim; init_db runs first anyway.
        return configured


def _print_readiness_table(checks: list, header: str = "Check") -> None:
    """Render a two-column OK/BLOCKED table to the console."""
    table = Table(box=box.SIMPLE_HEAD, show_header=True)
    table.add_column(header, style="cyan")
    table.add_column("Status", justify="center")
    for label, ok in checks:
        table.add_row(label, _STATUS_OK if ok else _STATUS_BLOCKED)
    console.print(table)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _console_safe(text: str) -> str:
    """Replace characters the active Windows console cannot render."""
    encoding = getattr(console.file, "encoding", None) or "utf-8"
    return text.encode(encoding, errors="replace").decode(encoding)


def _get_scam_flag_display(flag_value) -> str:
    """Convert scam_flag database value to display string."""
    if flag_value == 1:
        return "FLAG"
    elif flag_value == 0:
        return "OK"
    else:
        return "-"


def _load_profiles() -> list[dict]:
    if not CONFIG_PATH.exists():
        console.print("[red]config/search_profiles.json not found.[/red]")
        sys.exit(1)
    with open(CONFIG_PATH) as f:
        data = json.load(f)
    return data.get("profiles", [])


def _save_profiles(profiles: list[dict]) -> None:
    with open(CONFIG_PATH, "w") as f:
        json.dump({"profiles": profiles}, f, indent=2)


# ── CLI root ──────────────────────────────────────────────────────────────────

@click.group()
def cli():
    """JobHunter AI — scrape, detect scams, tailor resumes."""
    pass


# ── jobhunter init ────────────────────────────────────────────────────────────

@cli.command()
def init():
    """Initialize the database (run once on first setup)."""
    init_db()
    console.print("[green]OK Database initialized.[/green]")

@cli.group()
def deploy():
    """Check production deployment readiness."""
    pass


@deploy.command("readiness")
@click.option("--json-output", "as_json", is_flag=True, help="Print raw readiness JSON.")
@click.option("--strict", is_flag=True, help="Exit with code 1 when readiness blockers remain.")
def deploy_readiness(as_json: bool, strict: bool):
    """Show Google OAuth and hosting readiness without exposing secret values."""
    from services.settings import get_api_status

    status = get_api_status()
    if as_json:
        console.print_json(data=status)
    else:
        checks = [
            ("Strong auth secret", status["auth_secret_strong"]),
            ("AUTH_BASE_URL deployed origin", status["auth_base_url_set"]),
            ("No localhost in public mode", not status["auth_base_url_localhost_in_prod"]),
            ("Secure HTTPS cookie", status["auth_cookie_secure"]),
            ("Explicit CORS origins", status["cors_explicit"]),
            ("Private owner restriction", status["private_owner_restricted"] or not status["deployment_public_disabled"]),
            ("Google OAuth credentials", status["oauth_providers"]["google"]),
            ("SMTP password reset", status["smtp_configured"]),
            (
                "PostgreSQL runtime support",
                status["postgres_supported"] or status["deployment_public_disabled"],
            ),
        ]
        _print_readiness_table(checks)
        console.print(f"Google callback: {status['oauth_callback_urls']['google']}")
        if status["readiness"]:
            console.print("\n[bold red]Readiness blockers[/bold red]")
            for item in status["readiness"]:
                console.print(f"- {item}")
        else:
            mode = "private single-user" if status["deployment_public_disabled"] else "public multi-user"
            console.print(f"\n[green]Ready for {mode} deployment.[/green]")

    if strict and not status["ready_for_deployment"]:
        raise click.ClickException("Deployment readiness blockers remain.")


@deploy.command("google-oauth")
@click.option("--production", is_flag=True, help="Require a non-local production AUTH_BASE_URL.")
@click.option("--json-output", "as_json", is_flag=True, help="Print raw Google OAuth readiness JSON.")
@click.option("--strict", is_flag=True, help="Exit with code 1 when Google OAuth is not ready.")
def deploy_google_oauth(production: bool, as_json: bool, strict: bool):
    """Check Google OAuth readiness without requiring SMTP or other providers."""
    from services.settings import get_api_status

    status = get_api_status()
    checks = [
        ("Google OAuth credentials", status["oauth_providers"]["google"]),
        ("Strong auth secret", status["auth_secret_strong"]),
    ]
    if production:
        checks.extend([
            ("AUTH_BASE_URL deployed origin", status["auth_base_url_set"]),
            ("No localhost in production URL", not status["auth_base_url_localhost_in_prod"]),
        ])
    ready = all(ok for _, ok in checks)
    result = {
        "ready": ready,
        "mode": "production" if production else "local",
        "callback_url": status["oauth_callback_urls"]["google"],
        "checks": dict(checks),
    }

    if as_json:
        console.print_json(data=result)
    else:
        _print_readiness_table(checks, header="Google OAuth Check")
        console.print(f"Google callback: {result['callback_url']}")
        if ready:
            console.print("\n[green]Google OAuth is ready for this mode.[/green]")
        else:
            console.print("\n[red]Google OAuth is not ready for this mode.[/red]")

    if strict and not ready:
        raise click.ClickException("Google OAuth readiness blockers remain.")


# ── jobhunter scrape ──────────────────────────────────────────────────────────

@cli.command()
@click.option("--profile", "-p",  default=None, help="Run a specific saved profile by name.")
@click.option("--all",     "-a",  is_flag=True,  help="Run all active saved profiles.")
@click.option("--keywords","-k",  default=None,  help="One-off: search keywords.")
@click.option("--location","-l",  default=None,  help="One-off: location (e.g. 'Vancouver, BC').")
@click.option("--boards",  "-b",  default="indeed,glassdoor", show_default=True,
              help="Comma-separated boards: indeed,linkedin,glassdoor,zip_recruiter,google")
@click.option("--results", "-n",  default=50, show_default=True, help="Results per board.")
@click.option("--radius-km", default=50, show_default=True, help="Search radius in kilometers.")
@click.option("--remote",         is_flag=True,  help="Remote jobs only.")
@click.option("--job-type","-t",  default=None,
              help="Job type: fulltime, parttime, contract, internship.")
def scrape(profile, all, keywords, location, boards, results, radius_km, remote, job_type):
    """Scrape jobs from one or more boards."""

    init_db()

    # ── One-off quick scrape ──
    if keywords and location:
        board_list = [b.strip() for b in boards.split(",")]
        invalid = [b for b in board_list if b not in SUPPORTED_BOARDS]
        if invalid:
            console.print(f"[red]Unknown board(s): {', '.join(invalid)}[/red]")
            console.print(f"Supported: {', '.join(SUPPORTED_BOARDS)}")
            sys.exit(1)
        p = {
            "name":              f"quick_{keywords[:20].replace(' ','_')}",
            "keywords":          keywords,
            "location":          location,
            "radius_km":         radius_km,
            "boards":            board_list,
            "results_per_board": results,
            "remote":            remote,
            "job_type":          job_type,
        }
        run_profile(p)
        return

    # ── Named profile ──
    profiles = _load_profiles()

    if profile:
        matches = [p for p in profiles if p["name"] == profile]
        if not matches:
            console.print(f"[red]Profile '{profile}' not found.[/red]")
            console.print(f"Available: {[p['name'] for p in profiles]}")
            sys.exit(1)
        stats = run_profile(matches[0])
        matches[0]["last_run_at"] = stats.get("finished_at")
        _save_profiles(profiles)
        return

    # ── All profiles ──
    if all:
        active = [p for p in profiles if p.get("is_active", True)]
        if not active:
            console.print("[yellow]No active profiles found.[/yellow]")
            return
        for p in active:
            stats = run_profile(p)
            p["last_run_at"] = stats.get("finished_at")
        _save_profiles(profiles)
        return

    # ── Nothing specified ──
    console.print("[yellow]Specify --profile NAME, --all, or --keywords + --location.[/yellow]")
    console.print("Example: python main.py scrape --keywords 'data analyst' --location 'Victoria, BC'")


# ── jobhunter profile ─────────────────────────────────────────────────────────

@cli.group()
def profile():
    """Manage saved search profiles."""
    pass


@profile.command("list")
def profile_list():
    """List all saved profiles."""
    profiles = _load_profiles()
    if not profiles:
        console.print("[yellow]No profiles saved yet.[/yellow]")
        return

    table = Table(box=box.SIMPLE_HEAD, show_header=True)
    table.add_column("Name",     style="cyan")
    table.add_column("Keywords", style="white")
    table.add_column("Location", style="white")
    table.add_column("Boards",   style="dim")
    table.add_column("Results/board", justify="right")
    table.add_column("Remote",   justify="center")
    table.add_column("Last run", style="dim")

    for p in profiles:
        table.add_row(
            p["name"],
            p["keywords"],
            p["location"],
            ", ".join(p.get("boards", [])),
            str(p.get("results_per_board", 50)),
            "yes" if p.get("remote") else "no",
            p.get("last_run_at", "never")[:10] if p.get("last_run_at") else "never",
        )
    console.print(table)


@profile.command("add")
@click.option("--name",    "-n", required=True, help="Profile name (unique).")
@click.option("--keywords","-k", required=True, help="Search keywords.")
@click.option("--location","-l", required=True, help="Location.")
@click.option("--boards",  "-b", default="indeed,glassdoor", show_default=True)
@click.option("--results", "-r", default=50, show_default=True)
@click.option("--radius-km", default=50, show_default=True)
@click.option("--remote",        is_flag=True)
@click.option("--job-type","-t", default=None)
def profile_add(name, keywords, location, boards, results, radius_km, remote, job_type):
    """Add a new search profile."""
    profiles = _load_profiles()

    if any(p["name"] == name for p in profiles):
        console.print(f"[red]Profile '{name}' already exists.[/red]")
        sys.exit(1)

    board_list = [b.strip() for b in boards.split(",")]
    invalid = [b for b in board_list if b not in SUPPORTED_BOARDS]
    if invalid:
        console.print(f"[red]Unknown board(s): {', '.join(invalid)}[/red]")
        console.print(f"Supported: {', '.join(SUPPORTED_BOARDS)}")
        sys.exit(1)

    new_profile = {
        "name":               name,
        "keywords":           keywords,
        "location":           location,
        "radius_km":          radius_km,
        "boards":             board_list,
        "results_per_board":  results,
        "remote":             remote,
        "job_type":           job_type,
        "is_active":          True,
        "created_at":         utc_now_iso(),
        "last_run_at":        None,
    }
    profiles.append(new_profile)
    _save_profiles(profiles)
    console.print(f"[green]OK Profile '{name}' added.[/green]")


@profile.command("remove")
@click.argument("name")
def profile_remove(name):
    """Remove a profile by name."""
    profiles = _load_profiles()
    new = [p for p in profiles if p["name"] != name]
    if len(new) == len(profiles):
        console.print(f"[red]Profile '{name}' not found.[/red]")
        sys.exit(1)
    _save_profiles(new)
    console.print(f"[green]OK Profile '{name}' removed.[/green]")


@profile.command("setup")
def profile_setup():
    """Run the full user profile onboarding wizard."""
    _run_profile_onboarding(update=False)


def _run_profile_onboarding(update: bool = False) -> None:
    """Run the interactive profile onboarding wizard."""
    from candidate_profile.onboarding import run_onboarding
    init_db()
    with db_connection() as conn:
        run_onboarding(conn, user_id=get_current_user_id(conn), update=update)


@profile.command("update")
def profile_update():
    """Re-run the onboarding wizard to update existing profile fields."""
    _run_profile_onboarding(update=True)


@cli.group()
def onboarding():
    """Run profile onboarding helpers."""
    pass


@onboarding.command("run")
def onboarding_run():
    """Run the full user profile onboarding wizard."""
    _run_profile_onboarding(update=False)


@onboarding.command("update")
def onboarding_update():
    """Re-run the onboarding wizard to update existing profile fields."""
    _run_profile_onboarding(update=True)




# ── Helpers for profile_user_show ─────────────────────────────────────────────

def _parse_json_or_list(val) -> list:
    """Parse JSON string or return list as-is."""
    import json as _json
    if isinstance(val, str):
        try:
            return _json.loads(val) or []
        except Exception:
            return []
    return val or []


def _format_salary(min_val, max_val) -> str:
    """Format salary range for display."""
    if min_val and max_val:
        return f"${min_val:,.0f} – ${max_val:,.0f}"
    elif min_val:
        return f"${min_val:,.0f}+"
    return "-"


def _display_profile_header(p: dict):
    """Display basic profile information."""
    console.print(f"\n[bold cyan]User Profile[/bold cyan]  [dim](ID {p['id']})[/dim]\n")
    console.print(f"[dim]Name    [/dim] {p.get('full_name') or '-'}")
    console.print(f"[dim]Email   [/dim] {p.get('email') or '-'}")
    console.print(f"[dim]Phone   [/dim] {p.get('phone') or '-'}")
    console.print(f"[dim]Location[/dim] {p.get('city') or '-'}, {p.get('province') or '-'}")
    console.print(f"[dim]LinkedIn[/dim] {p.get('linkedin_url') or '-'}")
    console.print(f"[dim]Title   [/dim] {p.get('current_title') or '-'}")
    console.print(f"[dim]Exp     [/dim] {p.get('years_experience') or '-'} years")
    console.print(f"[dim]WorkType[/dim] {p.get('work_type') or '-'}")
    console.print(f"[dim]Salary  [/dim] {_format_salary(p.get('salary_min'), p.get('salary_max'))}")


def _display_skills_table(skills: list):
    """Display skills table."""
    from rich.table import Table
    from rich import box as _box
    
    t = Table(box=_box.SIMPLE, show_header=True, header_style="bold")
    t.add_column("Skill")
    t.add_column("Years", justify="right")
    t.add_column("Level")
    for s in skills:
        t.add_row(skill_name(s), str(s.get("years") or "-") if isinstance(s, dict) else "-",
                  (s.get("level") or "-") if isinstance(s, dict) else "-")
    console.print("[bold]Skills[/bold]")
    console.print(t)


def _display_work_experience(experience: list):
    """Display work experience."""
    console.print("[bold]Work Experience[/bold]")
    for job in experience:
        console.print(
            f"  [cyan]{job.get('title') or '?'}[/cyan] @ {job.get('company') or '?'}"
            f"  [dim]{job.get('start') or '?'} → {job.get('end') or 'Present'}[/dim]"
        )
        for b in (job.get("bullets") or [])[:3]:
            console.print(f"    • {b[:100]}")
    console.print()


def _display_education(education: list):
    """Display education."""
    console.print("[bold]Education[/bold]")
    for e in education:
        console.print(
            f"  {e.get('degree') or '?'} — {e.get('institution') or '?'} ({e.get('year') or '?'})"
        )
    console.print()


def _display_certifications(profile: dict):
    """Display certifications, one formatted line per credential."""
    lines = certification_lines(_parse_json_or_list(profile.get("certifications")))
    if lines:
        console.print("[bold]Certifications[/bold]")
        for line in lines:
            console.print(f"  • {line}")
        console.print()


def _display_profile_section(profile: dict, key: str, label: str):
    """Display a list-based profile section of plain strings (preferences)."""
    items = [str(item) for item in _parse_json_or_list(profile.get(key)) if str(item or "").strip()]
    if items:
        console.print(f"[bold]{label}[/bold]\n  {', '.join(items)}\n")


@profile.command("show")
def profile_user_show():
    """Display the current user profile."""
    init_db()
    with db_connection() as conn:
        p = get_user_profile(conn, get_current_user_id(conn))

    if not p:
        console.print("[yellow]No user profile yet. Run: python main.py profile setup[/yellow]")
        return

    _display_profile_header(p)

    if p.get("summary"):
        console.print(f"\n[bold]Summary[/bold]\n{p['summary']}\n")

    skills = _parse_json_or_list(p.get("skills"))
    if skills:
        _display_skills_table(skills)

    experience = _parse_json_or_list(p.get("work_experience"))
    if experience:
        _display_work_experience(experience)

    education = _parse_json_or_list(p.get("education"))
    if education:
        _display_education(education)

    _display_certifications(p)
    _display_profile_section(p, "preferred_titles", "Preferred Titles")
    _display_profile_section(p, "preferred_locations", "Preferred Locations")

    status = "[green]Complete[/green]" if p.get("onboarding_complete") else "[yellow]Incomplete[/yellow]"
    console.print(f"[dim]Onboarding:[/dim] {status}")
    console.print(f"[dim]Updated:   [/dim] {(p.get('updated_at') or '')[:19]}\n")


# ── jobhunter jobs ────────────────────────────────────────────────────────────

@cli.group()
def jobs():
    """View and query scraped jobs."""
    pass


@jobs.command("list")
@click.option("--limit", "-n",  default=20, show_default=True)
@click.option("--board", "-b",  default=None, help="Filter by board.")
@click.option("--province", default=None, help="Filter by province, e.g. BC.")
@click.option("--keywords", "-k", default=None, help="Filter by search keywords used when scraping.")
@click.option("--relevant", "relevance_filter", flag_value="relevant", default=None,
              help="Show only relevant jobs.")
@click.option("--irrelevant", "relevance_filter", flag_value="irrelevant",
              help="Show only irrelevant / off-topic jobs.")
def jobs_list(limit, board, province, keywords, relevance_filter):
    """Show the most recently scraped jobs."""
    with db_connection() as conn:
        rows, _ = get_recent_jobs(conn, get_current_user_id(conn), limit=limit, board=board, province=province,
                                  relevance_filter=relevance_filter, keywords=keywords)

    if not rows:
        console.print("[yellow]No jobs in database yet. Run: python main.py scrape[/yellow]")
        return

    table = Table(box=box.SIMPLE_HEAD, show_header=True)
    table.add_column("#",        justify="right", style="dim", width=4)
    table.add_column("Title",    style="cyan",    max_width=35)
    table.add_column("Company",  style="white",   max_width=22)
    table.add_column("Location", style="white",   max_width=20)
    table.add_column("Board",    style="dim",     width=12)
    table.add_column("Salary",   style="green",   max_width=16)
    table.add_column("Scraped",  style="dim",     width=10)

    for i, r in enumerate(rows, 1):
        salary = ""
        if r.get("salary_min") and r.get("salary_max"):
            salary = f"${r['salary_min']:,.0f}-${r['salary_max']:,.0f}"
        elif r.get("salary_min"):
            salary = f"${r['salary_min']:,.0f}+"

        scraped = (r.get("scraped_at") or "")[:10]

        table.add_row(
            str(i),
            r.get("title", ""),
            r.get("company") or "-",
            r.get("location") or "-",
            r.get("source_board", ""),
            salary or "-",
            scraped,
        )

    console.print(table)


@jobs.command("show")
@click.argument("job_id", type=int)
def jobs_show(job_id):
    """Show full details for one job."""
    with db_connection() as conn:
        row = get_job_by_id(conn, job_id)

    if not row:
        console.print(f"[red]Job ID {job_id} not found.[/red]")
        return

    r = row
    console.print(f"\n[bold cyan]Job {r['id']}: {r.get('title') or '-'}[/bold cyan]\n")
    fields = [
        ("Company", r.get("company") or "-"),
        ("Location", r.get("location") or "-"),
        ("Board", r.get("source_board") or "-"),
        ("URL", r.get("url") or "-"),
        ("Posted", r.get("posted_at") or "-"),
        ("Scraped", r.get("scraped_at") or "-"),
        ("Score", "-" if r.get("scam_score") is None else f"{r['scam_score']:.2f}"),
        ("Flag", _get_scam_flag_display(r.get("scam_flag"))),
        ("Layer", r.get("scam_layer") or "-"),
        ("Reason", r.get("scam_reason") or "-"),
    ]
    for label, value in fields:
        console.print(f"[dim]{label:8}[/dim] {value}")

    console.print("\n[bold]Description[/bold]\n")
    console.print(r.get("description") or "-")
    console.print()


@jobs.command("stats")
def jobs_stats():
    """Show database statistics."""
    with db_connection() as conn:
        stats = get_db_stats(conn)

    console.print("\n[bold cyan]JobHunter AI — Database Stats[/bold cyan]\n")
    console.print(f"  Total jobs   : [bold]{stats['total_jobs']:,}[/bold]")
    console.print(f"  Scam flagged : [bold red]{stats['scam_flagged']:,}[/bold red]")
    console.print(f"  Total runs   : {stats['total_runs']}")
    console.print(f"  Latest scrape: {(stats['latest_scrape'] or 'never')[:19]}\n")

    if stats["boards"]:
        table = Table(box=box.SIMPLE, show_header=True)
        table.add_column("Board",      style="cyan")
        table.add_column("Jobs", justify="right")
        for row in stats["boards"]:
            table.add_row(row["source_board"], str(row["n"]))
        console.print(table)


@jobs.command("clean")
@click.option("--older-than-days", type=int, default=None,
              help="Only delete jobs scraped more than N days ago.")
@click.option("--all", "delete_all", is_flag=True,
              help="Delete every job, regardless of age.")
@click.option("--include-tracked", is_flag=True,
              help="Also delete jobs with application, tailoring, or cover-letter history.")
@click.option("--yes", "-y", is_flag=True, help="Skip the confirmation prompt.")
def jobs_clean(older_than_days, delete_all, include_tracked, yes):
    """Delete stale jobs from the shared catalogue."""
    from rich.prompt import Confirm

    if delete_all and older_than_days is not None:
        raise click.UsageError("Use either --all or --older-than-days, not both.")
    if not delete_all and older_than_days is None:
        raise click.UsageError("Pass --older-than-days N or --all.")

    init_db()
    with db_connection() as conn:
        user_id = get_current_user_id(conn)
        total = count_jobs(conn)

    scope = "all jobs" if delete_all else f"jobs older than {older_than_days} day(s)"
    tracked_note = "" if include_tracked else " Applied/tailored jobs are kept."
    console.print(f"\n[yellow]About to delete {scope} from {total:,} total.[/yellow]{tracked_note}")
    if not yes and not Confirm.ask("  Continue?", default=False, console=console):
        console.print("[dim]Cancelled.[/dim]")
        return

    result = jobs_service.purge_jobs(
        older_than_days=None if delete_all else older_than_days,
        keep_tracked=not include_tracked,
        user_id=user_id,
    )
    console.print(
        f"\n[green]Deleted {result['deleted']:,} job(s).[/green] "
        f"Kept {result['skipped_tracked']:,} tracked, {result['remaining']:,} remaining.\n"
    )


@jobs.command("boards")
def jobs_boards():
    """List all supported job boards."""
    console.print("\n[bold]Supported boards:[/bold]")
    for key in SUPPORTED_BOARDS:
        console.print(f"  - {key}")
    console.print()


# ── jobhunter resume ──────────────────────────────────────────────────────────

@cli.group()
def resume():
    """Import resume and compare it to jobs."""
    pass


_RESUME_ALLOWED_EXTS = {".pdf", ".docx", ".txt", ".md"}
_CLAMSCAN_TIMEOUT_SEC = 120


def _scan_stored_copy(target: Path) -> None:
    """Scan the stored copy with ClamAV. Delete + exit on infection; warn on scanner errors.

    clamscan exit codes: 0 = clean, 1 = infected, 2 = scan error. Scanning the stored
    copy (not the caller-supplied original) closes the scan/copy TOCTOU window.
    """
    try:
        result = subprocess.run(
            ["clamscan", "--no-summary", str(target)],
            capture_output=True,
            text=True,
            timeout=_CLAMSCAN_TIMEOUT_SEC,
        )
    except FileNotFoundError:
        console.print(
            "[yellow]Virus scan SKIPPED: clamscan not found. "
            "Install ClamAV and ensure 'clamscan' is on PATH to enable scanning.[/yellow]"
        )
        return
    except subprocess.TimeoutExpired:
        console.print(
            f"[yellow]Virus scan SKIPPED: clamscan exceeded {_CLAMSCAN_TIMEOUT_SEC}s. "
            "Retry, or scan the file manually.[/yellow]"
        )
        return

    if result.returncode == 1:
        console.print("[red]Virus detected:[/red] resume rejected and deleted.")
        detail = (result.stdout or "").strip().splitlines()
        if detail:
            console.print(f"[red]{escape(detail[0])}[/red]")
        try:
            target.unlink()
        except OSError:
            pass
        sys.exit(1)
    if result.returncode != 0:
        # Scan error (e.g. rc=2): do not falsely claim infection, but do not hard-fail.
        console.print(
            f"[yellow]Virus scan SKIPPED: clamscan could not complete "
            f"(code {result.returncode}).[/yellow]"
        )
        return
    console.print("[dim]Virus scan: clean.[/dim]")


def resume_import(path):
    """Import a PDF, DOCX, TXT, or MD resume as the active profile, with security checks."""
    from resume.parser import parse_resume

    init_db()

    # ---- Validate source path ----
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        console.print(f"[red]File not found:[/red] {escape(str(path))}")
        sys.exit(1)
    if p.suffix.lower() not in _RESUME_ALLOWED_EXTS:
        console.print(
            f"[red]Unsupported file type {escape(p.suffix) or '(none)'}.[/red] "
            f"Allowed: {', '.join(sorted(_RESUME_ALLOWED_EXTS))}"
        )
        sys.exit(1)

    # ---- Content safety: size cap + magic-byte sniff (shared with the web path) ----
    from resume.upload_guard import validate_path, UploadValidationError
    from config import settings

    try:
        validate_path(p, p.suffix.lower(), max_bytes=settings.resume_max_upload_bytes)
    except UploadValidationError as exc:
        console.print(f"[red]Rejected:[/red] {escape(str(exc))}")
        sys.exit(1)

    # ---- Store a copy per-user (timestamped name avoids collisions/overwrite) ----
    # copyfile (not copy2) so the stored copy gets a fresh mtime for retention accounting.
    user_id = get_current_user_id()
    uploads_root = Path(__file__).parent / "uploads"
    uploads_dir = uploads_root / str(user_id)
    uploads_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    dest = uploads_dir / f"{stamp}_{p.name}"
    try:
        shutil.copyfile(p, dest)
    except OSError as exc:
        console.print(f"[red]Could not store resume copy:[/red] {escape(str(exc))}")
        sys.exit(1)

    import_complete = False
    try:
        # ---- Virus scan (on the stored copy) ----
        _scan_stored_copy(dest)

        # ---- Parse and store ----
        try:
            parsed = parse_resume(str(dest))
        except Exception as exc:
            console.print(f"[red]Resume import failed:[/red] {escape(str(exc))}")
            sys.exit(1)

        # Preserve the user's original filename/path for display; the copy lives under `dest`.
        parsed["file_name"] = p.name
        parsed["source_path"] = str(p)
        parsed["stored_path"] = str(dest)
        parsed["imported_at"] = utc_now_iso()
        with db_connection() as conn:
            resume_id = insert_resume(conn, parsed, user_id)
        import_complete = True
    finally:
        # A stored copy has no lifecycle owner until its DB insert succeeds. Remove
        # it on scan rejection, parser failure, DB failure, or interruption.
        if not import_complete:
            try:
                dest.unlink(missing_ok=True)
            except OSError as exc:
                logging.getLogger(__name__).warning(
                    "Could not remove failed resume upload %s: %s", dest, exc
                )

    # Apply only this account's configured privacy retention after the insert.
    # Cleanup is best-effort and must not turn a completed import into a failure.
    try:
        from services.settings import apply_retention_cleanup

        apply_retention_cleanup(user_id)
    except Exception as exc:
        logging.getLogger(__name__).warning(
            "Could not apply upload retention for user %s: %s", user_id, exc
        )

    console.print(
        f"[green]OK Resume imported.[/green] ID {resume_id} | {parsed['word_count']} words"
    )
    console.print(
        f"[dim]Stored copy: {escape(str(dest))} "
        "(retention follows this account's Privacy settings)[/dim]"
    )


@resume.command("import")
@click.argument("path")
def resume_import_cmd(path):
    """Import a PDF, DOCX, TXT, or MD resume as the active profile."""
    resume_import(path)


@resume.command("upload")
@click.argument("path")
def resume_upload(path):
    """Import a resume (alias for 'resume import')."""
    resume_import(path)


@resume.command("show")
@click.option("--full", "show_full", is_flag=True, help="Show full extracted text.")
def resume_show(show_full):
    """Show the active imported resume."""
    init_db()
    with db_connection() as conn:
        active = get_active_resume(conn, get_current_user_id(conn))
    if not active:
        console.print("[yellow]No resume imported yet.[/yellow]")
        return

    console.print(f"\n[bold cyan]Resume {active['id']}: {active['file_name']}[/bold cyan]\n")
    console.print(f"[dim]Source  [/dim] {active['source_path']}")
    console.print(f"[dim]Type    [/dim] {active['file_type']}")
    console.print(f"[dim]Words   [/dim] {active['word_count']}")
    console.print(f"[dim]Imported[/dim] {active['imported_at']}")
    text = active["raw_text"] if show_full else active["raw_text"][:1200]
    console.print("\n[bold]Text[/bold]\n")
    console.print(_console_safe(text + ("" if show_full or len(active["raw_text"]) <= 1200 else " ...")))


@resume.command("gaps")
@click.option("--job-id", required=True, type=int)
def resume_gaps(job_id):
    """Show keyword gaps between active resume and one job."""
    from resume.matcher import analyze_gap

    init_db()
    with db_connection() as conn:
        active = get_active_resume(conn, get_current_user_id(conn))
        job = get_job_by_id(conn, job_id)

    if not active:
        console.print(_NO_RESUME_IMPORTED_MSG)
        return
    if not job:
        console.print(f"[red]Job ID {job_id} not found.[/red]")
        return

    job_text = " ".join(filter(None, [job["title"], job["description"]]))
    result = analyze_gap(active["raw_text"], job_text)
    console.print(f"\n[bold cyan]Resume Gap Report: Job {job_id}[/bold cyan]\n")
    console.print(f"[dim]Job     [/dim] {job['title']} | {job['company'] or '-'}")
    console.print(f"[dim]Coverage[/dim] {result['coverage'] * 100:.1f}%")
    console.print(f"\n[bold green]Matched Duties[/bold green]\n{', '.join(result['matched_phrases']) or '-'}")
    console.print(f"\n[bold yellow]Missing / Check Duties[/bold yellow]\n{', '.join(result['missing_phrases']) or '-'}")
    console.print(f"\n[bold green]Matched[/bold green]\n{', '.join(result['matched']) or '-'}")
    console.print(f"\n[bold yellow]Missing / Check[/bold yellow]\n{', '.join(result['missing']) or '-'}\n")


@resume.command("rank")
@click.option("--limit", "-n", default=20, show_default=True, type=int)
@click.option("--candidate-limit", default=200, show_default=True, type=int, help="Recent clean jobs to compare.")
@click.option("--province", default=None, help="Filter jobs by province code, e.g. BC.")
@click.option("--board", default=None, help="Filter by source board.")
@click.option("--include-flagged", is_flag=True, help="Include scam-flagged jobs.")
@click.option("--include-applied", is_flag=True, help="Include jobs already marked applied.")
def resume_rank(limit, candidate_limit, province, board, include_flagged, include_applied):
    """Rank clean jobs against the active resume."""
    from resume.ranker import rank_jobs

    init_db()
    with db_connection() as conn:
        active = get_active_resume(conn, get_current_user_id(conn))

        if not active:
            console.print(_NO_RESUME_IMPORTED_MSG)
            return

        rows = get_ranked_jobs(
            conn,
            user_id=get_current_user_id(conn),
            candidate_limit=candidate_limit,
            province=province,
            board=board,
            include_flagged=include_flagged,
            include_applied=include_applied,
        )

    if not rows:
        console.print("[yellow]No candidate jobs found.[/yellow]")
        return

    ranked = rank_jobs(active["raw_text"], rows, limit=limit)
    console.print("\n[bold cyan]Resume Job Ranking[/bold cyan]\n")
    console.print("[bold]ID    Action  Fit    Job[/bold]")
    for item in ranked:
        action = item["decision"]
        action_text = {
            "apply": "[green]apply[/green]",
            "tailor": "[yellow]tailor[/yellow]",
            "skip": "[dim]skip[/dim]",
        }.get(action, action)
        matched = ", ".join(item["matched"][:3]) or "-"
        missing = ", ".join(item["missing"][:2]) or "-"
        console.print(
            f"{item['job_id']:>4}  {action_text:<13} {item['fit_score'] * 100:>5.1f}%  "
            f"{item['title'][:42]} | {item['company'][:24] or '-'}"
        )
        console.print(
            f"      [dim]match:[/dim] {matched}  [dim]check:[/dim] {missing}"
        )

    console.print("\n[dim]Use: python main.py resume gaps --job-id ID[/dim]")
    console.print("[dim]Use: python main.py resume tailor --job-id ID[/dim]")


# ── Helpers for resume_tailor ─────────────────────────────────────────────────

def _extract_profile_bullets(profile_row) -> tuple[list[str], str]:
    """Extract bullets and resume text from user profile."""
    import json as _json
    
    if not profile_row:
        return [], ""
    
    bullets = []
    resume_text = profile_row.get("resume_raw_text") or ""
    try:
        work_exp = _json.loads(profile_row.get("work_experience") or "[]")
        for entry in work_exp:
            bullets.extend(entry.get("bullets") or [])
    except Exception:
        pass
    
    return bullets, resume_text


def _run_tailor_gap_check(job_id: int, resume_text: str, job_text: str) -> dict:
    """Run gap analysis and display report. Returns gap dict or empty dict on cancel."""
    from resume.matcher import analyze_gap
    from resume.gap_report import display_gap_report, save_gap_report
    from rich.prompt import Confirm
    
    gap = analyze_gap(resume_text, job_text) if resume_text else {}
    if gap:
        display_gap_report(gap)
        gap_path = save_gap_report(gap, job_id)
        console.print(f"[dim]Gap report saved: {gap_path}[/dim]\n")
        
        if not Confirm.ask("Continue with tailoring?", default=True):
            console.print("[dim]Tailoring cancelled.[/dim]")
            return {}  # Return empty dict to signal cancellation
    
    return gap


def _run_tailor_llm(bullets: list[str], job_title: str, job_text: str) -> list[dict] | None:
    """Call Claude to generate bullet rewrites. Returns changes or None on error."""
    from resume.tailor import tailor_bullets, is_available
    
    if not is_available():
        console.print(
            "\n[red]ANTHROPIC_API_KEY not set.[/red] "
            "Add it to your .env file to use LLM tailoring."
        )
        return None
    
    console.print("\n[dim]Calling the configured Claude Sonnet model to generate rewrites...[/dim]")
    try:
        changes = tailor_bullets(bullets, job_title, job_text)
    except RuntimeError as exc:
        console.print(f"\n[red]Error:[/red] {exc}")
        return None
    except Exception as exc:
        console.print(f"\n[red]LLM call failed:[/red] {exc}")
        return None
    
    if not changes:
        console.print("[yellow]No changes suggested by LLM.[/yellow]")
        return None
    
    return changes


def _finalize_tailor_export(job_id: int, job: dict, annotated: list[dict], 
                            tailored_id: int, output_dir: str):
    """Handle approval, export, and tracking for tailored resume."""
    from resume.approval import has_unapproved_critical, approved_only
    from resume.exporter import export_approved_docx
    from db.tracking import mark_applied
    from rich.prompt import Confirm
    
    unapproved = has_unapproved_critical(annotated)
    
    if unapproved:
        console.print(
            "\n[bold red]Export blocked.[/bold red] "
            "Some changes were skipped without review. "
            "Re-run 'resume tailor' to review all bullets before exporting."
        )
        console.print(f"[dim]Changes saved to DB (tailored_resumes ID {tailored_id}).[/dim]")
        return
    
    approved = approved_only(annotated)
    gap_flags = [c for c in annotated if c.get("status") == "flagged"]
    
    if not approved and not gap_flags:
        console.print("\n[yellow]All bullets rejected — nothing to export.[/yellow]")
        return
    
    out_path = export_approved_docx(approved, gap_flags, job, Path(output_dir))
    
    with db_connection() as conn:
        mark_tailored_resume_exported(conn, tailored_id, str(out_path))
    
    console.print(f"\n[green]Exported.[/green] {out_path}")
    console.print(
        f"[dim]{len(approved)} approved bullets  |  "
        f"{len(gap_flags)} gaps flagged  |  "
        f"tailored_resumes ID {tailored_id}[/dim]\n"
    )
    
    if Confirm.ask("Mark this job as applied?", default=False):
        with db_connection() as conn:
            mark_applied(conn, job_id, get_current_user_id(conn), notes="Marked applied after tailored resume export.")
        console.print("[green]Job marked as applied.[/green]")


@resume.command("tailor")
@click.option("--job-id", required=True, type=int)
@click.option("--output-dir", default="outputs/resume_approved", show_default=True,
              help="Directory for exported approved-changes DOCX.")
def resume_tailor(job_id, output_dir):
    """
    Full tailoring flow: gap analysis -> LLM rewrites -> approval -> export.

    Bullets are sourced from your user profile (run 'profile setup' first).
    Nothing is applied without your explicit per-bullet approval.
    """
    from resume.approval import run_approval_flow

    init_db()

    with db_connection() as conn:
        job_row = get_job_by_id(conn, job_id)
        profile_row = get_user_profile(conn, get_current_user_id(conn))
        active_resume = get_active_resume(conn, get_current_user_id(conn))

    if not job_row:
        console.print(f"[red]Job ID {job_id} not found.[/red]")
        return

    job = job_row
    job_text = " ".join(filter(None, [job.get("title"), job.get("description")]))

    # Extract bullets from profile or fallback to resume
    bullets, resume_text = _extract_profile_bullets(profile_row)
    if not bullets and active_resume:
        resume_text = active_resume.get("raw_text") or ""
        console.print(
            "[yellow]No user profile with bullets found — "
            "falling back to imported resume text.[/yellow]\n"
            "[dim]Run 'python main.py profile setup' for better results.[/dim]\n"
        )

    console.print(f"\n[bold cyan]Resume Tailor: Job {job_id}[/bold cyan]\n")
    console.print(f"[dim]Job      [/dim] {job.get('title') or '-'} | {job.get('company') or '-'}")

    # Gap analysis
    gap = _run_tailor_gap_check(job_id, resume_text, job_text)
    if not gap:  # Empty dict means user cancelled
        return

    if not bullets:
        console.print(
            "\n[red]No resume bullets found.[/red] "
            "Run 'python main.py profile setup' to add your work experience."
        )
        return

    console.print(f"\n[dim]{len(bullets)} bullets found in profile.[/dim]")

    # LLM rewrite
    changes = _run_tailor_llm(bullets, job.get("title") or "", job_text)
    if not changes:
        return

    # Approval flow
    console.print(
        f"\n[bold]Reviewing {len(changes)} bullet rewrites.[/bold] "
        f"[dim]Unchanged bullets are accepted automatically.[/dim]\n"
    )

    annotated = run_approval_flow(changes)

    # Persist to DB and export
    with db_connection() as conn:
        tailored_id = save_tailored_resume(conn, job_id, annotated, False, gap_report=gap or None, user_id=get_current_user_id(conn))

    _finalize_tailor_export(job_id, job, annotated, tailored_id, output_dir)


@resume.command("export")
@click.option("--job-id", required=True, type=int)
@click.option(
    "--format",
    "file_format",
    default="pdf",
    show_default=True,
    type=click.Choice(["pdf", "docx", "tex", "ats", "all"]),
)
@click.option("--output-dir", default="outputs/resume_drafts", show_default=True)
def resume_export(job_id, file_format, output_dir):
    """Export the structured profile resume for one target job."""
    from resume.exporter import (
        export_resume_all,
        export_resume_ats_txt,
        export_resume_docx,
        export_resume_pdf,
        export_resume_tex,
    )

    init_db()
    with db_connection() as conn:
        profile = get_user_profile(conn)
        job = get_job_by_id(conn, job_id)

    if not profile:
        console.print("[yellow]No user profile yet. Run: python main.py profile setup[/yellow]")
        return
    if not job:
        console.print(f"[red]Job ID {job_id} not found.[/red]")
        return

    exporters = {
        "pdf": export_resume_pdf,
        "docx": export_resume_docx,
        "tex": export_resume_tex,
        "ats": export_resume_ats_txt,
    }
    if file_format == "all":
        paths = export_resume_all(profile, job_id, Path(output_dir))
    else:
        paths = [exporters[file_format](profile, job_id, Path(output_dir))]

    console.print(f"[green]Resume exported for Job {job_id}.[/green]")
    for path in paths:
        console.print(f"  {path}")


@resume.command("export-draft")
@click.option("--job-id", required=True, type=int)
@click.option("--format", "file_format", default="docx", show_default=True, type=click.Choice(["docx"]))
@click.option("--output-dir", default="outputs/resume_drafts", show_default=True)
def resume_export_draft(job_id, file_format, output_dir):
    """Export a draft-only tailoring report without changing the source resume."""
    from resume.exporter import export_tailor_draft_docx
    from resume.tailor import build_tailor_draft

    init_db()
    with db_connection() as conn:
        active = get_active_resume(conn, get_current_user_id(conn))
        job_dict = get_job_by_id(conn, job_id)

    if not active:
        console.print(_NO_RESUME_IMPORTED_MSG)
        return
    if not job_dict:
        console.print(f"[red]Job ID {job_id} not found.[/red]")
        return
    job_text = " ".join(filter(None, [job_dict["title"], job_dict["description"]]))
    draft = build_tailor_draft(
        active["raw_text"],
        job_dict["title"] or "",
        job_dict["company"],
        job_text,
    )
    out_path = None
    if file_format == "docx":
        out_path = export_tailor_draft_docx(
            draft,
            active["raw_text"],
            job_dict,
            Path(output_dir),
        )
    if out_path:
        console.print(f"[green]Draft exported.[/green] {out_path}")


# ── jobhunter track ───────────────────────────────────────────────────────────

@cli.group()
def track():
    """Track applied jobs and follow-ups."""
    pass


@track.command("apply")
@click.option("--job-id", required=True, type=int)
@click.option("--notes", default=None)
def track_apply(job_id, notes):
    """Mark a job as applied."""
    from db.tracking import mark_applied

    init_db()
    with db_connection() as conn:
        job = get_job_by_id(conn, job_id)
        if not job:
            console.print(f"[red]Job ID {job_id} not found.[/red]")
            return
        result = mark_applied(conn, job_id, get_current_user_id(conn), notes=notes)
    console.print(f"[green]Applied.[/green] Job {job_id} | {result['applied_at'][:10]}")


@track.command("status")
@click.option("--job-id", required=True, type=int)
@click.option("--status", "new_status", required=True,
              type=click.Choice(["applied", "interviewing", "offered", "rejected", "withdrawn"]))
@click.option("--notes", default=None)
def track_status(job_id, new_status, notes):
    """Update a tracked job status."""
    from db.tracking import update_status

    init_db()
    with db_connection() as conn:
        job = get_job_by_id(conn, job_id)
        if not job:
            console.print(f"[red]Job ID {job_id} not found.[/red]")
            return
        update_status(conn, job_id, get_current_user_id(conn), new_status, notes=notes)
    console.print(f"[green]Status updated.[/green] Job {job_id} -> {new_status}")


@track.command("follow-up")
@click.option("--job-id", required=True, type=int)
@click.option("--date", "follow_up_date", required=True, help="Follow-up date, YYYY-MM-DD.")
def track_follow_up(job_id, follow_up_date):
    """Set a follow-up date for a tracked job."""
    from db.tracking import set_follow_up

    init_db()
    with db_connection() as conn:
        job = get_job_by_id(conn, job_id)
        if not job:
            console.print(f"[red]Job ID {job_id} not found.[/red]")
            return
        set_follow_up(conn, job_id, get_current_user_id(conn), follow_up_date)
    console.print(f"[green]Follow-up set.[/green] Job {job_id} | {follow_up_date}")


def _status_text(status: str) -> str:
    """Return Rich-styled status text."""
    colors = {
        "applied": "white",
        "interviewing": "cyan",
        "offered": "green",
        "rejected": "red",
        "withdrawn": "dim",
    }
    style = colors.get(status, "white")
    return f"[{style}]{status}[/{style}]" if style != "dim" else f"[dim]{status}[/dim]"


def _print_pipeline(rows: list[dict], empty_message: str) -> None:
    """Print application rows as a Rich table."""
    if not rows:
        console.print(f"[yellow]{empty_message}[/yellow]")
        return
    table = Table(box=box.SIMPLE_HEAD, show_header=True)
    table.add_column("Job title")
    table.add_column("Company")
    table.add_column("Applied date")
    table.add_column("Status")
    table.add_column("Follow-up due")
    for row in rows:
        table.add_row(
            row.get("title") or "-",
            row.get("company") or "-",
            (row.get("applied_at") or "")[:10],
            _status_text(row.get("status") or "applied"),
            row.get("follow_up_at") or "-",
        )
    console.print(table)


@track.command("pipeline")
def track_pipeline():
    """Show the full application pipeline."""
    from db.tracking import get_pipeline

    init_db()
    with db_connection() as conn:
        rows = get_pipeline(conn, get_current_user_id(conn))
    _print_pipeline(rows, "No applied jobs tracked yet.")


@track.command("follow-ups")
def track_follow_ups():
    """Show jobs due for follow-up today."""
    from db.tracking import get_due_follow_ups

    init_db()
    with db_connection() as conn:
        rows = get_due_follow_ups(conn, get_current_user_id(conn))
    _print_pipeline(rows, "No follow-ups due today.")


# ── jobhunter scam ────────────────────────────────────────────────────────────

@cli.group()
def scam():
    """Scam detection — score and review flagged jobs."""
    pass


@scam.command("score")
@click.option("--all",  "-a", "score_all", is_flag=True, help="Score all unscored jobs.")
@click.option("--id",   "-i", "job_id",    default=None, type=int, help="Score one job by ID.")
@click.option("--quiet","-q", is_flag=True, help="Suppress per-job output.")
@click.option("--force-llm", is_flag=True, help="Force Claude LLM re-score for one --id only.")
def scam_score(score_all, job_id, quiet, force_llm):
    """Score jobs for scam likelihood."""
    from scam.pipeline import score_all_unscored, score_one
    init_db()
    with db_connection() as conn:
        if job_id:
            result = score_one(conn, job_id, verbose=not quiet, force_llm=force_llm)
            if result is None:
                console.print(f"[red]Job ID {job_id} not found or scoring failed.[/red]")
            return

        if force_llm:
            console.print("[red]--force-llm requires --id. Bulk forced LLM scoring is disabled for cost/rate safety.[/red]")
            return

        if score_all:
            console.print("\n[bold cyan]Scoring all unscored jobs...[/bold cyan]\n")
            stats = score_all_unscored(conn, verbose=not quiet)
            console.print(f"\n[bold]Done[/bold] - {stats['total']} scored | "
                          f"[red]{stats['flagged']} flagged[/red] | "
                          f"[green]{stats['clean']} clean[/green] | "
                          f"{stats['failed']} failed\n")
            return

    console.print("[yellow]Use --all to score everything, or --id N for one job.[/yellow]")


@scam.command("list")
@click.option("--flagged", "-f", is_flag=True, help="Show only flagged jobs.")
@click.option("--limit",   "-n", default=20, show_default=True)
@click.option("--min-score", default=None, type=float, help="Show jobs with score at or above this value.")
@click.option("--province", default=None, help="Filter by province, e.g. BC.")
@click.option("--reason", default=None, help="Filter by text in scam reason, e.g. email.")
def scam_list(flagged, limit, min_score, province, reason):
    """List jobs with their scam scores."""
    with db_connection() as conn:
        rows = get_scam_list(
            conn,
            flagged=flagged,
            limit=limit,
            min_score=min_score,
            province=province,
            reason=reason,
        )

    if not rows:
        console.print("[yellow]No scored jobs. Run: python main.py scam score --all[/yellow]")
        return

    table = Table(box=box.SIMPLE_HEAD, show_header=True)
    table.add_column("ID",      justify="right", style="dim",  width=5)
    table.add_column("Title",   style="white",   max_width=32)
    table.add_column("Company", style="white",   max_width=18)
    table.add_column("Location",style="white",   max_width=18)
    table.add_column("Score",   justify="right", width=7)
    table.add_column("Flag",    justify="center",width=6)
    table.add_column("Layer",   style="dim",     width=6)
    table.add_column("Reason",  style="dim",     max_width=40)

    for r in rows:
        score     = r["scam_score"] or 0
        is_flagged= r["scam_flag"] == 1
        score_str = f"[red]{score:.2f}[/red]" if is_flagged else f"[green]{score:.2f}[/green]"
        flag_str  = "[red]FLAG[/red]" if is_flagged else "[green]OK[/green]"
        reason    = (r["scam_reason"] or "")[:60]
        table.add_row(
            str(r["id"]),
            r["title"] or "-",
            r["company"] or "-",
            r["location"] or "-",
            score_str,
            flag_str,
            r["scam_layer"] or "-",
            reason,
        )

    console.print(table)


@scam.command("seed-test")
@click.option("--score/--no-score", default=True, show_default=True, help="Score inserted synthetic jobs immediately.")
def scam_seed_test(score):
    """Insert obvious synthetic scam jobs for pipeline validation."""
    init_db()
    now = utc_now_iso()
    seed_rows = [
        {
            "title": "Remote Payroll Assistant",
            "company": None,
            "location": None,
            "description": (
                "No experience needed. Send your SIN, passport, and banking information "
                "to start payroll setup today."
            ),
        },
        {
            "title": "Work From Home Task Agent",
            "company": "Fast Income Careers",
            "location": "Canada",
            "description": (
                "Make $2500 per week from home. Contact recruiter@gmail.com and pay a "
                "training fee before receiving assignments."
            ),
        },
        {
            "title": "Junior Data Entry Clerk",
            "company": None,
            "location": "Remote",
            "description": (
                "Immediate start, no interview. Deposit the cheque, buy equipment from our "
                "vendor, and send remaining funds by e-transfer."
            ),
        },
    ]

    inserted = 0
    job_ids = []
    with db_connection() as conn:
        for index, row in enumerate(seed_rows, 1):
            raw_hash = f"{(row['title'] or '').lower()}|{(row['company'] or '').lower()}|{(row['location'] or '').lower()}"
            job_hash = hashlib.sha256(raw_hash.encode()).hexdigest()
            job = {
                "title": row["title"],
                "company": row["company"],
                "location": row["location"],
                "city": None,
                "province": None,
                "country": "Canada",
                "job_type": None,
                "is_remote": 1,
                "salary_min": None,
                "salary_max": None,
                "salary_currency": "CAD",
                "salary_interval": "yearly",
                "description": row["description"],
                "description_len": len(row["description"].split()),
                "source_board": "synthetic",
                "url": "",
                "job_id_external": f"synthetic-scam-{index}",
                "posted_at": now,
                "scraped_at": now,
                "hash": job_hash,
                "search_keywords": "synthetic scam validation",
                "search_location": "Canada",
            }
            if insert_job(conn, job):
                inserted += 1
            db_row = conn.execute("SELECT id FROM raw_jobs WHERE hash = ?", (job_hash,)).fetchone()
            if db_row:
                job_ids.append(db_row["id"])

        conn.commit()

        scored = 0
        if score:
            from scam.pipeline import score_one

            for job_id in job_ids:
                if score_one(conn, job_id, verbose=False):
                    scored += 1

    console.print(f"[green]Synthetic jobs ready.[/green] Inserted {inserted}, scored {scored}.")


@scam.command("stats")
def scam_stats():
    """Show scam detection summary."""
    with db_connection() as conn:
        s = get_scam_stats(conn)

    from scam.ml_scorer  import is_available as ml_ok
    from scam.llm_scorer import is_available as llm_ok

    total   = s["total"]
    scored  = s["scored"]
    flagged = s["flagged"]
    console.print("\n[bold cyan]Scam Detection Stats[/bold cyan]\n")
    console.print(f"  Total jobs : {total:,}")
    console.print(f"  Scored     : {scored:,}")
    console.print(f"  Unscored   : {total - scored:,}")
    console.print(f"  Flagged    : [red]{flagged:,}[/red]")
    if scored > 0:
        console.print(f"  Flag rate  : {flagged/scored*100:.1f}%")
    console.print(f"\n  ML model   : {'[green]ready[/green]' if ml_ok() else '[yellow]not trained yet[/yellow]'}")
    console.print(f"  LLM Claude : {'[green]API key set[/green]' if llm_ok() else '[yellow]no API key[/yellow]'}")
    if s["by_layer"]:
        console.print("\n  [dim]Detections by layer:[/dim]")
        for row in s["by_layer"]:
            console.print(f"    {row['scam_layer']:6} -> {row['n']} jobs")
    console.print()


    if s["by_layer"]:
        console.print("\n  [dim]Detections by layer:[/dim]")
        for row in s["by_layer"]:
            console.print(f"    {row['scam_layer']:6} -> {row['n']} jobs")
    console.print()


# ── Helpers for scam_explain ──────────────────────────────────────────────────

def _explain_rule_layer(job: dict, hard_flag_threshold: float) -> tuple[dict, bool]:
    """Explain Layer 1: Rule Filter. Returns (rule_result, is_flagged)."""
    from scam.rule_filter import score_job as rule_score
    
    console.print("[bold]─── Layer 1: Rule Filter ───[/bold]")
    rule_result = rule_score(job)

    if rule_result["reasons"]:
        for reason in rule_result["reasons"]:
            console.print(f"  [yellow]↑[/yellow] {reason}")
        console.print(f"  Rule score  : [bold]{rule_result['score']:.3f}[/bold]  "
                      f"(hard-flag threshold = {hard_flag_threshold})")
    else:
        console.print(f"  No rules triggered.  Score: [green]{rule_result['score']:.3f}[/green]")

    flagged = rule_result["flag"]
    if flagged:
        console.print(f"  [bold red]→ FLAGGED by rules (score ≥ {hard_flag_threshold}) — ML + LLM skipped.[/bold red]\n")
    else:
        console.print("  [green]→ Below hard-flag threshold — proceeding to ML.[/green]\n")
    
    return rule_result, flagged


def _explain_ml_layer(job: dict, rule_result: dict) -> tuple[dict | None, bool]:
    """Explain Layer 2: ML Model. Returns (ml_result, is_flagged)."""
    from scam.ml_scorer import score_job as ml_score, is_available as ml_ok
    
    console.print("[bold]─── Layer 2: ML Model (ONNX) ───[/bold]")
    ml_result = None

    if not ml_ok():
        console.print("  [yellow]ML model not trained yet — artifacts not found in models/.[/yellow]")
        console.print("  [dim]Train with: notebooks/train_scam_model.py (see COLAB_SCAM_TRAINING.md)[/dim]\n")
        return None, False
    
    ml_result = ml_score(job)
    if ml_result is None:
        console.print("  [yellow]ML model available but scoring returned None (check logs).[/yellow]\n")
        return None, False
    
    console.print(f"  ML score    : [bold]{ml_result['score']:.3f}[/bold]  (flag threshold = 0.700)")
    
    if ml_result["flag"]:
        console.print("  [bold red]→ FLAGGED by ML (score ≥ 0.7) — LLM skipped.[/bold red]\n")
        blended = round(rule_result["score"] * 0.4 + ml_result["score"] * 0.6, 3)
        console.print(f"  [dim]Blended rule+ML score (for reference): {blended:.3f}[/dim]\n")
        return ml_result, True
    
    blended = round(rule_result["score"] * 0.4 + ml_result["score"] * 0.6, 3)
    console.print(f"  Blended score (rule×0.4 + ml×0.6): {blended:.3f}")
    console.print("  [green]→ ML did not flag — checking if LLM needed.[/green]\n")
    
    return ml_result, False


def _explain_llm_layer(job: dict, rule_result: dict, ml_result: dict | None, 
                      suspicious_threshold: float, hard_flag_threshold: float) -> bool:
    """Explain Layer 3: LLM Re-scorer. Returns True if execution should stop."""
    from scam.llm_scorer import score_job as llm_score, is_available as llm_ok
    from scam.rule_filter import needs_llm
    
    console.print("[bold]─── Layer 3: LLM Re-scorer (Claude Haiku) ───[/bold]")

    borderline = needs_llm(rule_result, ml_result)
    if not borderline:
        rule_s = rule_result["score"]
        ml_s = ml_result["score"] if ml_result else "N/A"
        console.print("  Not borderline — LLM not needed.")
        console.print(f"  [dim](Rule score {rule_s:.3f} must be in [{suspicious_threshold}–{hard_flag_threshold}) "
                      f"AND ML score {ml_s} must be in [0.4–0.7) to trigger LLM)[/dim]\n")
        return False
    
    if not llm_ok():
        console.print("  [yellow]ANTHROPIC_API_KEY not set — LLM skipped.[/yellow]\n")
        return False
    
    console.print("  Borderline case — calling Claude Haiku...")
    llm_result = llm_score(job)
    if llm_result is None:
        console.print("  [red]LLM scoring failed (check logs).[/red]\n")
        return False
    
    console.print(f"  LLM score   : [bold]{llm_result['score']:.3f}[/bold]")
    console.print(f"  LLM flag    : {'[red]YES[/red]' if llm_result.get('flag') else '[green]no[/green]'}")
    console.print(f"  LLM reason  : {llm_result.get('reason') or '-'}")
    if llm_result.get("signals"):
        for sig in llm_result["signals"]:
            console.print(f"    [dim]• {sig}[/dim]")
    console.print(f"  Confidence  : {llm_result.get('confidence') or '-'}")
    verdict = "[red]FLAGGED[/red]" if llm_result.get("flag") else "[green]CLEAN[/green]"
    console.print(f"\n  [bold]→ LLM verdict: {verdict}[/bold]\n")
    
    return True


def _explain_final_verdict(rule_result: dict, ml_result: dict | None):
    """Display final merged verdict."""
    from scam.pipeline import _merge_result
    
    final = _merge_result(rule_result, ml_result, None)
    verdict = "[red]FLAGGED[/red]" if final["scam_flag"] else "[green]CLEAN[/green]"
    console.print(f"[bold]─── Final verdict: {verdict}[/bold]")
    console.print(f"  Final score : {final['scam_score']:.3f}")
    console.print(f"  Final layer : {final['scam_layer']}")
    if final["scam_reason"]:
        console.print(f"  Final reason: {final['scam_reason']}")
    console.print()


@scam.command("explain")
@click.argument("job_id", type=int)
def scam_explain(job_id: int):
    """
    Show the full rule/ML/LLM decision path for one job.

    Re-runs all three scam detection layers in dry-run mode (no DB writes)
    and prints a detailed breakdown of each layer's contribution.
    """
    from scam.rule_filter import HARD_FLAG_THRESHOLD, SUSPICIOUS_THRESHOLD

    init_db()
    with db_connection() as conn:
        job = get_job_by_id(conn, job_id)

    if not job:
        console.print(f"[red]Job ID {job_id} not found.[/red]")
        return

    console.print(f"\n[bold cyan]Scam Decision Path — Job {job_id}[/bold cyan]")
    console.print(f"[dim]Title  [/dim] {job.get('title') or '-'}")
    console.print(f"[dim]Company[/dim] {job.get('company') or '-'}")
    console.print(f"[dim]Board  [/dim] {job.get('source_board') or '-'}")
    console.print(f"[dim]Stored result: score={job.get('scam_score')}, "
                  f"layer={job.get('scam_layer')}, flag={'YES' if job.get('scam_flag') else 'no'}[/dim]\n")

    # Layer 1: Rules
    rule_result, rule_flagged = _explain_rule_layer(job, HARD_FLAG_THRESHOLD)
    if rule_flagged:
        return

    # Layer 2: ML
    ml_result, ml_flagged = _explain_ml_layer(job, rule_result)
    if ml_flagged:
        return

    # Layer 3: LLM
    llm_stopped = _explain_llm_layer(job, rule_result, ml_result, SUSPICIOUS_THRESHOLD, HARD_FLAG_THRESHOLD)
    if llm_stopped:
        return

    # Final verdict
    _explain_final_verdict(rule_result, ml_result)


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    cli()
