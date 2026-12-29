"""
candidate_profile/onboarding.py — Interactive CLI Q&A for building the user profile.

Flow:
  1. Ask for resume path (PDF or DOCX) → parse → pre-fill fields
  2. Confirm / correct each section (contact, summary, experience, education, certs)
  3. Fill gaps: skill years/level, salary, preferred titles, work type, locations
  4. Upsert into user_profiles via db.database.upsert_user_profile
"""
import json
import logging
from pathlib import Path
from typing import Optional

from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, Prompt

from candidate_profile.fields import (
    certification_lines,
    normalize_certifications,
    normalize_skills,
)

console = Console()
logger = logging.getLogger(__name__)

WORK_TYPE_CHOICES = ("onsite", "remote", "hybrid")
LEVEL_CHOICES = ("beginner", "intermediate", "advanced", "expert")


# ── Prompt helpers ──────────────────────────────────────────────────────────────

def _ask(label: str, default: str = "") -> str:
    """Prompt for text; returns empty string if Enter pressed with no default."""
    return Prompt.ask(f"  [cyan]{label}[/cyan]", default=default, console=console)


def _ask_int(label: str, default: Optional[int] = None) -> Optional[int]:
    """Prompt for an integer; returns None if blank or invalid."""
    raw = _ask(label, default=str(default) if default is not None else "")
    if not raw.strip():
        return None
    try:
        return int(raw.strip())
    except ValueError:
        console.print("  [yellow]Not a valid number — skipped.[/yellow]")
        return None


def _ask_float(label: str, default: Optional[float] = None) -> Optional[float]:
    """Prompt for a float; returns None if blank or invalid."""
    default_str = f"{int(default):,}" if default is not None else ""
    raw = _ask(label, default=default_str)
    if not raw.strip():
        return None
    try:
        return float(raw.strip().replace(",", ""))
    except ValueError:
        console.print("  [yellow]Not a valid number — skipped.[/yellow]")
        return None


def _decode_json_field(value) -> list:
    """Decode a JSON string field or return as-is if already a list."""
    if isinstance(value, str):
        try:
            return json.loads(value) or []
        except (json.JSONDecodeError, TypeError):
            return []
    return value or []


def _section_header(title: str) -> None:
    console.print(f"\n[bold underline]{title}[/bold underline]")


# ── Onboarding steps ───────────────────────────────────────────────────────────

def _step_resume(existing: dict) -> dict:
    """Ask for resume file path and parse it. Returns parsed dict or {} on failure/skip."""
    _section_header("Step 1 of 8 — Resume File")
    console.print("  Provide a PDF or DOCX resume to pre-fill your profile.")
    console.print("  [dim]Leave blank to skip and enter everything manually.[/dim]\n")

    file_path = _ask("Resume file path", default=existing.get("resume_file_path") or "")
    if not file_path.strip():
        return {}

    path = Path(file_path.strip())
    if not path.exists():
        console.print(f"  [red]File not found: {path}[/red]")
        return {}

    console.print(f"  [dim]Parsing {path.name}...[/dim]")
    try:
        from candidate_profile.parser import parse_resume_for_profile
        parsed = parse_resume_for_profile(str(path))
        console.print(
            f"  [green]Parsed successfully.[/green]  "
            f"Skills: {len(parsed.get('skills', []))}  "
            f"Jobs: {len(parsed.get('work_experience', []))}  "
            f"Edu: {len(parsed.get('education', []))}"
        )
        return parsed
    except Exception as exc:
        console.print(f"  [red]Parse error: {exc}[/red]")
        console.print("  [yellow]Continuing with manual entry.[/yellow]")
        return {}


def _step_contact(parsed: dict, existing: dict) -> dict:
    """Collect / confirm contact info."""
    _section_header("Step 2 of 8 — Contact Info")

    def _merge(key: str) -> str:
        return parsed.get(key) or existing.get(key) or ""

    full_name    = _ask("Full name",           default=_merge("full_name"))
    email        = _ask("Email",               default=_merge("email"))
    phone        = _ask("Phone",               default=_merge("phone"))
    city         = _ask("City",                default=existing.get("city") or "")
    province     = _ask("Province (e.g. BC)",  default=existing.get("province") or "")
    linkedin_url = _ask("LinkedIn URL",        default=_merge("linkedin_url"))

    return {
        "full_name":    full_name    or None,
        "email":        email        or None,
        "phone":        phone        or None,
        "city":         city         or None,
        "province":     province     or None,
        "linkedin_url": linkedin_url or None,
    }


def _step_role_and_summary(parsed: dict, existing: dict) -> dict:
    """Collect current title, years experience, and professional summary."""
    _section_header("Step 3 of 8 — Current Role")

    inferred_title = None
    if parsed.get("work_experience"):
        inferred_title = parsed["work_experience"][0].get("title")

    current_title = _ask(
        "Current job title",
        default=inferred_title or existing.get("current_title") or "",
    )
    years_experience = _ask_int(
        "Total years of experience",
        default=existing.get("years_experience"),
    )

    _section_header("Step 4 of 8 — Professional Summary")
    parsed_summary  = parsed.get("summary") or ""
    existing_summary = existing.get("summary") or ""

    if parsed_summary:
        console.print("\n  [dim]Parsed from resume:[/dim]")
        console.print(Panel(parsed_summary[:600], expand=False))
        use_parsed = Confirm.ask("  Use this as your summary?", default=True, console=console)
        summary = parsed_summary if use_parsed else _ask("Your summary", default=existing_summary)
    else:
        summary = _ask("Your professional summary", default=existing_summary)

    return {
        "current_title":    current_title or None,
        "years_experience": years_experience,
        "summary":          summary or None,
    }


def _step_skills(parsed: dict, existing: dict) -> list:
    """Confirm skills list, let user add extras, then collect years + level per skill."""
    _section_header("Step 5 of 8 — Skills")

    existing_skills = normalize_skills(_decode_json_field(existing.get("skills")))
    existing_map    = {s["skill"].lower(): s for s in existing_skills}

    # Merge parsed + existing, deduplicated; existing values (years/level) take priority
    seen: set = set()
    merged = []
    for s in normalize_skills(parsed.get("skills") or []):
        key = s["skill"].lower()
        if key not in seen:
            seen.add(key)
            merged.append(existing_map.get(key, s))
    for s in existing_skills:
        key = s["skill"].lower()
        if key not in seen:
            seen.add(key)
            merged.append(s)

    if merged:
        console.print(f"\n  [dim]Found {len(merged)} skills:[/dim]")
        for i, s in enumerate(merged, 1):
            suffix = ""
            if s.get("years") or s.get("level"):
                suffix = f"  [{s.get('years', '?')}yr, {s.get('level', '?')}]"
            console.print(f"    {i:2}. {s['skill']}{suffix}")

    console.print("\n  [dim]Add extra skills (comma-separated) or press Enter to skip.[/dim]")
    extra_raw = _ask("Extra skills", default="")
    if extra_raw.strip():
        for part in extra_raw.split(","):
            name = part.strip()
            if name and name.lower() not in seen:
                seen.add(name.lower())
                merged.append({"skill": name, "years": None, "level": None})

    console.print(f"\n  [dim]Enter years + level for each skill. Press Enter to skip any field.[/dim]")
    enriched = []
    for s in merged:
        console.print(f"\n  [bold]{s['skill']}[/bold]")
        years = _ask_int("    Years of experience", default=s.get("years"))
        level_raw = _ask(
            "    Level (beginner/intermediate/advanced/expert)",
            default=s.get("level") or "",
        ).lower().strip()
        level = level_raw if level_raw in LEVEL_CHOICES else (s.get("level") or None)
        enriched.append({"skill": s["skill"], "years": years, "level": level})

    return enriched


def _manual_experience_entry() -> dict:
    """Interactively collect a single work experience entry."""
    title    = _ask("Job title",                   default="")
    company  = _ask("Company",                     default="")
    start    = _ask("Start date (e.g. Jan 2020)",  default="")
    end      = _ask("End date (or Present)",        default="Present")
    location = _ask("Location",                    default="")
    console.print("  Enter bullet points one at a time. Empty line to stop.")
    bullets = []
    idx = 1
    while True:
        b = _ask(f"  Bullet {idx}", default="")
        if not b.strip():
            break
        bullets.append(b.strip())
        idx += 1
    return {
        "title": title, "company": company,
        "start": start, "end": end,
        "location": location, "bullets": bullets,
    }


def _step_experience(parsed: dict, existing: dict) -> list:
    """Confirm and optionally edit work experience blocks."""
    _section_header("Step 6 of 8 — Work Experience")

    existing_exp = _decode_json_field(existing.get("work_experience"))
    blocks = list(parsed.get("work_experience") or existing_exp or [])

    if not blocks:
        console.print("  [yellow]No work experience found.[/yellow]")
        if Confirm.ask("  Add an entry manually?", default=True, console=console):
            blocks.append(_manual_experience_entry())
    else:
        keep = []
        for i, block in enumerate(blocks):
            console.print(
                f"\n  [bold]Job {i + 1}:[/bold] "
                f"{block.get('title') or '?'} @ {block.get('company') or '?'}  "
                f"({block.get('start') or '?'} → {block.get('end') or 'Present'})"
            )
            for b in (block.get("bullets") or [])[:4]:
                console.print(f"    • {b[:100]}")
            if Confirm.ask("  Keep this entry?", default=True, console=console):
                keep.append(block)
        blocks = keep

    if blocks and Confirm.ask("\n  Edit any bullet points?", default=False, console=console):
        for block in blocks:
            console.print(f"\n  [bold]{block.get('title')} @ {block.get('company')}[/bold]")
            new_bullets = []
            for j, b in enumerate(block.get("bullets") or []):
                edited = _ask(f"  Bullet {j + 1}", default=b)
                if edited.strip():
                    new_bullets.append(edited.strip())
            block["bullets"] = new_bullets

    return blocks


def _step_education_and_certs(parsed: dict, existing: dict) -> tuple:
    """Confirm education entries and certifications."""
    _section_header("Step 7 of 8 — Education & Certifications")

    existing_edu = _decode_json_field(existing.get("education"))
    education    = list(parsed.get("education") or existing_edu or [])

    if education:
        console.print("  [dim]Education found:[/dim]")
        for e in education:
            console.print(
                f"    • {e.get('degree') or '?'}"
                f" — {e.get('institution') or '?'}"
                f" ({e.get('year') or '?'})"
            )
        if not Confirm.ask("  Looks correct?", default=True, console=console):
            education = []

    existing_certs = normalize_certifications(_decode_json_field(existing.get("certifications")))
    certs = normalize_certifications(parsed.get("certifications") or existing_certs or [])
    if certs:
        console.print("\n  [dim]Certifications:[/dim]")
        for line in certification_lines(certs):
            console.print(f"    • {line}")
        if not Confirm.ask("  Correct?", default=True, console=console):
            certs = []

    extra_raw = _ask("\n  Add certifications (comma-separated, or Enter to skip)", default="")
    if extra_raw.strip():
        certs += normalize_certifications([c.strip() for c in extra_raw.split(",") if c.strip()])

    return education, certs


def _step_preferences(existing: dict) -> dict:
    """Collect job search preferences (titles, salary, work type, locations)."""
    _section_header("Step 8 of 8 — Job Search Preferences")

    existing_titles = _decode_json_field(existing.get("preferred_titles"))
    titles_raw = _ask(
        "Preferred job titles (comma-separated)",
        default=", ".join(existing_titles),
    )
    preferred_titles = (
        [t.strip() for t in titles_raw.split(",") if t.strip()]
        if titles_raw.strip() else existing_titles
    )

    console.print("\n  [dim]Salary expectations (CAD/year). Leave blank to skip.[/dim]")
    salary_min = _ask_float("Minimum salary", default=existing.get("salary_min"))
    salary_max = _ask_float("Maximum salary", default=existing.get("salary_max"))

    work_type_raw = _ask(
        "Work type (onsite / remote / hybrid)",
        default=existing.get("work_type") or "hybrid",
    ).lower().strip()
    work_type = work_type_raw if work_type_raw in WORK_TYPE_CHOICES else "hybrid"

    existing_locs = _decode_json_field(existing.get("preferred_locations"))
    locs_raw = _ask(
        "Preferred locations (comma-separated, e.g. 'Vancouver, BC')",
        default=", ".join(existing_locs),
    )
    preferred_locations = (
        [loc.strip() for loc in locs_raw.split(",") if loc.strip()]
        if locs_raw.strip() else existing_locs
    )

    return {
        "preferred_titles":    json.dumps(preferred_titles),
        "salary_min":          salary_min,
        "salary_max":          salary_max,
        "work_type":           work_type,
        "preferred_locations": json.dumps(preferred_locations),
    }


# ── Public entry point ─────────────────────────────────────────────────────────

def run_onboarding(conn, user_id: int = 1, update: bool = False) -> dict:
    """
    Run the interactive profile onboarding Q&A.

    If update=True, loads the existing profile and uses its values as defaults
    so the user can press Enter to keep anything unchanged.
    Returns the final profile dict after saving it to the DB.
    """
    from db.database import get_user_profile, upsert_user_profile

    console.print(Panel(
        "[bold cyan]JobHunter AI — Profile Setup[/bold cyan]\n\n"
        "This wizard builds your master profile — the single source of truth\n"
        "for all resume tailoring. Nothing gets added to a resume that isn’t stored here.",
        expand=False,
    ))

    existing: dict = {}
    if update:
        row = get_user_profile(conn, user_id)
        if row:
            existing = dict(row)
            console.print(
                "[dim]Existing profile loaded. Press Enter on any field to keep the current value.[/dim]\n"
            )
        else:
            console.print("[yellow]No existing profile found — starting fresh.[/yellow]\n")

    parsed                    = _step_resume(existing)
    contact                   = _step_contact(parsed, existing)
    role                      = _step_role_and_summary(parsed, existing)
    skills                    = _step_skills(parsed, existing)
    experience                = _step_experience(parsed, existing)
    education, certifications = _step_education_and_certs(parsed, existing)
    preferences               = _step_preferences(existing)

    profile = {
        **contact,
        **role,
        **preferences,
        "skills":              json.dumps(skills),
        "work_experience":     json.dumps(experience),
        "education":           json.dumps(education),
        "certifications":      json.dumps(certifications),
        "resume_raw_text":     parsed.get("raw_text") or existing.get("resume_raw_text"),
        "resume_file_path":    parsed.get("resume_file_path") or existing.get("resume_file_path"),
        "onboarding_complete": 1,
    }

    console.print("\n[bold green]Profile complete — saving...[/bold green]")
    profile_id = upsert_user_profile(conn, profile, user_id)
    console.print(f"[green]OK Profile saved (ID {profile_id}).[/green]\n")
    return profile
