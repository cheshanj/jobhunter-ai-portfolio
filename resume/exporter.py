"""Export resume tailoring drafts, approved rewrites, and Canadian resumes."""
import json
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from candidate_profile.fields import certification_lines, skill_name


DEFAULT_OUTPUT_DIR = Path("outputs/resume_drafts")


def _safe_name(value: str) -> str:
    """Return a filesystem-safe lowercase name part."""
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", value or "job").strip("_").lower()
    return cleaned[:60] or "job"


def _timestamp() -> str:
    """Return a UTC timestamp safe for filenames."""
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")


def _unique_path(path: Path) -> Path:
    """Return a non-existing path by appending a counter on collision."""
    if not path.exists():
        return path
    for counter in range(1, 1000):
        candidate = path.with_name(f"{path.stem}_{counter}{path.suffix}")
        if not candidate.exists():
            return candidate
    raise RuntimeError(f"Could not allocate unique export filename for {path.name}")


def _resume_export_path(output_dir: Path, job_id: int | str, suffix: str) -> Path:
    """Return the standard resume export path for a job and suffix."""
    output_dir.mkdir(parents=True, exist_ok=True)
    return _unique_path(output_dir / f"{_safe_name(str(job_id))}_{_timestamp()}{suffix}")


def _decode_json_list(value) -> list:
    """Decode a JSON list field from a stored profile."""
    if isinstance(value, list):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, list) else []
        except json.JSONDecodeError:
            return []
    return []


def _text(value) -> str:
    """Return compact plain text for export fields."""
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _ascii_text(value) -> str:
    """Return pure ASCII text with common resume punctuation normalized."""
    replacements = {
        "\u2013": "-",
        "\u2014": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2022": "-",
        "\u00a0": " ",
    }
    text = str(value or "")
    for old, new in replacements.items():
        text = text.replace(old, new)
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")


def _skill_name(skill) -> str:
    """Return a readable skill name from a profile skill entry."""
    return _text(skill_name(skill))


def _date_to_yyyy_mm(value) -> str:
    """Normalize common resume dates to YYYY-MM, Present, or blank."""
    raw = _text(value)
    if not raw:
        return ""
    if raw.lower() in {"present", "current", "now"}:
        return "Present"

    month_map = {
        "jan": "01", "january": "01",
        "feb": "02", "february": "02",
        "mar": "03", "march": "03",
        "apr": "04", "april": "04",
        "may": "05",
        "jun": "06", "june": "06",
        "jul": "07", "july": "07",
        "aug": "08", "august": "08",
        "sep": "09", "sept": "09", "september": "09",
        "oct": "10", "october": "10",
        "nov": "11", "november": "11",
        "dec": "12", "december": "12",
    }
    lowered = raw.lower().replace(",", " ").replace(".", " ")
    month_year = re.search(r"\b([a-z]+)\s+((?:19|20)\d{2})\b", lowered)
    if month_year and month_year.group(1) in month_map:
        return f"{month_year.group(2)}-{month_map[month_year.group(1)]}"

    numeric = re.search(r"\b(\d{1,2})[/-]((?:19|20)\d{2})\b", lowered)
    if numeric:
        month = max(1, min(12, int(numeric.group(1))))
        return f"{numeric.group(2)}-{month:02d}"

    year_month = re.search(r"\b((?:19|20)\d{2})[/-](\d{1,2})\b", lowered)
    if year_month:
        month = max(1, min(12, int(year_month.group(2))))
        return f"{year_month.group(1)}-{month:02d}"

    year = re.search(r"\b((?:19|20)\d{2})\b", lowered)
    if year:
        return f"{year.group(1)}-01"
    return raw


def _date_range(start, end) -> str:
    """Return a Canadian-standard YYYY-MM to YYYY-MM date range."""
    start_text = _date_to_yyyy_mm(start)
    end_text = _date_to_yyyy_mm(end) or "Present"
    if start_text and end_text:
        return f"{start_text} to {end_text}"
    return start_text or end_text


def _experience_sort_key(entry: dict) -> tuple[str, str]:
    """Return descending-sort friendly dates for an experience entry."""
    end = _date_to_yyyy_mm(entry.get("end"))
    start = _date_to_yyyy_mm(entry.get("start"))
    end_key = "9999-12" if end == "Present" else end
    return (end_key or "0000-00", start or "0000-00")


def normalize_resume_profile(profile: dict) -> dict:
    """Normalize a stored user profile into export-ready resume sections."""
    skills = [_skill_name(item) for item in _decode_json_list(profile.get("skills"))]
    experience = _decode_json_list(profile.get("work_experience"))
    education = _decode_json_list(profile.get("education"))
    certifications = _decode_json_list(profile.get("certifications"))

    normalized_experience = []
    for entry in experience:
        if not isinstance(entry, dict):
            continue
        bullets = [_text(item) for item in entry.get("bullets") or [] if _text(item)]
        normalized_experience.append({
            "title": _text(entry.get("title")),
            "company": _text(entry.get("company")),
            "location": _text(entry.get("location")),
            "dates": _date_range(entry.get("start"), entry.get("end")),
            "bullets": bullets,
            "_sort": _experience_sort_key(entry),
        })
    normalized_experience.sort(key=lambda item: item["_sort"], reverse=True)
    for entry in normalized_experience:
        entry.pop("_sort", None)

    normalized_education = []
    for entry in education:
        if isinstance(entry, dict):
            parts = [_text(entry.get("degree")), _text(entry.get("field"))]
            normalized_education.append({
                "credential": " - ".join(part for part in parts if part),
                "institution": _text(entry.get("institution")),
                "year": _date_to_yyyy_mm(entry.get("year")),
            })
        elif _text(entry):
            normalized_education.append({"credential": _text(entry), "institution": "", "year": ""})

    return {
        "name": _text(profile.get("full_name")) or "Resume",
        "city": _text(profile.get("city")),
        "province": _text(profile.get("province")),
        "phone": _text(profile.get("phone")),
        "email": _text(profile.get("email")),
        "linkedin": _text(profile.get("linkedin_url")),
        "summary": _text(profile.get("summary")),
        "skills": [skill for skill in skills if skill],
        "experience": normalized_experience,
        "education": normalized_education,
        "certifications": certification_lines(certifications),
    }


def _contact_line(resume: dict, separator: str = " | ") -> str:
    """Return the contact header line."""
    location = ", ".join(part for part in [resume["city"], resume["province"]] if part)
    return separator.join(
        part for part in [location, resume["phone"], resume["email"], resume["linkedin"]] if part
    )


def _add_bullets(doc, title: str, items: list[str]) -> None:
    """Add a heading and bullet list."""
    doc.add_heading(title, level=2)
    if not items:
        doc.add_paragraph("-")
        return
    for item in items:
        doc.add_paragraph(item, style="List Bullet")


def export_tailor_draft_docx(
    draft: dict,
    resume_text: str,
    job: dict,
    output_dir: Path,
) -> Path:
    """Write a draft-only tailoring report as DOCX."""
    try:
        from docx import Document
    except ImportError as exc:
        raise RuntimeError("python-docx is required for DOCX export.") from exc

    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = _timestamp()
    job_part = _safe_name(job.get("title") or f"job_{job.get('id')}")
    path = _unique_path(output_dir / f"resume_draft_job_{job.get('id')}_{job_part}_{stamp}.docx")

    doc = Document()
    doc.add_heading("Resume Tailoring Draft", level=1)
    doc.add_paragraph("Draft only. Review and approve all changes before using.")
    doc.add_paragraph(f"Job: {job.get('title') or '-'}")
    doc.add_paragraph(f"Company: {job.get('company') or '-'}")
    doc.add_paragraph(f"Coverage: {draft['coverage'] * 100:.1f}%")

    doc.add_heading("Suggested Summary", level=2)
    doc.add_paragraph(draft["summary"])
    _add_bullets(doc, "Resume Evidence", draft["evidence"])
    _add_bullets(doc, "Suggested Bullet Focus", draft["bullet_suggestions"])
    _add_bullets(doc, "Verify Before Using", draft["verify_before_using"])

    doc.add_heading("Missing Keywords", level=2)
    doc.add_paragraph(", ".join(draft["missing_keywords"]) or "-")
    doc.add_page_break()
    doc.add_heading("Original Imported Resume Text", level=1)
    doc.add_paragraph(resume_text)
    doc.save(path)
    return path


def export_approved_docx(
    approved_changes: list[dict],
    gap_flags: list[dict],
    job: dict,
    output_dir: Path,
) -> Path:
    """
    Export a DOCX showing only the approved/edited bullet rewrites.

    approved_changes: items from run_approval_flow with status accepted or edited.
    gap_flags:        items with change_type gap_flagged (shown as a warning section).
    """
    try:
        from docx import Document
    except ImportError as exc:
        raise RuntimeError("python-docx is required for DOCX export.") from exc

    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = _timestamp()
    job_part = _safe_name(job.get("title") or f"job_{job.get('id')}")
    path = _unique_path(output_dir / f"resume_approved_job_{job.get('id')}_{job_part}_{stamp}.docx")

    doc = Document()
    doc.add_heading("Resume Tailoring — Approved Changes", level=1)
    doc.add_paragraph(
        f"Job: {job.get('title') or '-'}  |  Company: {job.get('company') or '-'}"
    )
    doc.add_paragraph(
        "All bullets below have been reviewed and approved. "
        "Use these as replacements in your resume."
    )

    if approved_changes:
        doc.add_heading("Approved Bullet Rewrites", level=2)
        for item in approved_changes:
            status = item.get("status", "")
            label = "(edited by you)" if status == "edited" else ""
            p = doc.add_paragraph(style="List Bullet")
            run = p.add_run(item["rewritten"])
            if status == "edited":
                run.italic = True
            if label:
                p.add_run(f"  {label}")

            # Show original for reference
            orig_para = doc.add_paragraph()
            orig_run = orig_para.add_run(f"  ← {item['original']}")
            orig_run.font.color.rgb = None  # let Word theme handle it
            from docx.shared import Pt
            orig_run.font.size = Pt(9)

    if gap_flags:
        doc.add_heading("Gaps to Address (not in current profile)", level=2)
        doc.add_paragraph(
            "The following job requirements were NOT found in your profile. "
            "Do NOT add them unless you genuinely have this experience."
        )
        for item in gap_flags:
            p = doc.add_paragraph(style="List Bullet")
            p.add_run(item["original"])
            reason = doc.add_paragraph()
            reason.add_run(f"  Gap reason: {item.get('reasoning', '')}")
            from docx.shared import Pt
            reason.runs[0].font.size = Pt(9)

    doc.save(path)
    return path


def export_resume_docx(
    profile: dict,
    job_id: int | str,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> Path:
    """Export a Canadian-style single-column resume as DOCX."""
    try:
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH
    except ImportError as exc:
        raise RuntimeError("python-docx is required for DOCX export.") from exc

    resume = normalize_resume_profile(profile)
    path = _resume_export_path(Path(output_dir), job_id, ".docx")
    doc = Document()
    section = doc.sections[0]
    section.top_margin = section.bottom_margin = section.left_margin = section.right_margin = 914400

    name = doc.add_paragraph()
    name.alignment = WD_ALIGN_PARAGRAPH.CENTER
    name_run = name.add_run(resume["name"])
    name_run.bold = True
    name_run.font.name = "Helvetica"
    name_run.font.size = None

    contact = doc.add_paragraph(_contact_line(resume))
    contact.alignment = WD_ALIGN_PARAGRAPH.CENTER

    if resume["summary"]:
        doc.add_heading("Summary", level=2)
        doc.add_paragraph(resume["summary"])

    if resume["skills"]:
        doc.add_heading("Skills", level=2)
        doc.add_paragraph(", ".join(resume["skills"]))

    if resume["experience"]:
        doc.add_heading("Work Experience", level=2)
        for entry in resume["experience"]:
            heading = " | ".join(
                part for part in [entry["title"], entry["company"], entry["location"], entry["dates"]] if part
            )
            doc.add_paragraph(heading)
            for bullet in entry["bullets"]:
                doc.add_paragraph(f"- {bullet}")

    if resume["education"]:
        doc.add_heading("Education", level=2)
        for entry in resume["education"]:
            doc.add_paragraph(
                " | ".join(part for part in [entry["credential"], entry["institution"], entry["year"]] if part)
            )

    if resume["certifications"]:
        doc.add_heading("Certifications", level=2)
        doc.add_paragraph(", ".join(resume["certifications"]))

    doc.save(path)
    return path


def export_resume_pdf(
    profile: dict,
    job_id: int | str,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> Path:
    """Export a Canadian-style ATS-safe resume as a PDF."""
    import typst

    resume = normalize_resume_profile(profile)
    path = _resume_export_path(Path(output_dir), job_id, ".pdf")
    resume["contact"] = _contact_line(resume)
    # Never interpolate candidate data into Typst source.
    template = Path(__file__).with_name("resume.typ").read_bytes()
    pdf = typst.compile(template, sys_inputs={"profile": json.dumps(resume, ensure_ascii=False)})
    path.write_bytes(pdf)
    return path


def _append_ats_section(lines: list[str], header: str, content: list[str]) -> None:
    """Append an ATS text section with an all-caps header and underline."""
    cleaned = [_ascii_text(item).strip() for item in content if _ascii_text(item).strip()]
    if not cleaned:
        return
    if lines and lines[-1] != "":
        lines.append("")
    lines.extend([header.upper(), "=" * len(header), *cleaned])


def export_resume_ats_txt(
    profile: dict,
    job_id: int | str,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> Path:
    """Export a pure ASCII ATS plain text resume."""
    resume = normalize_resume_profile(profile)
    path = _resume_export_path(Path(output_dir), job_id, "_ats.txt")

    lines = [_ascii_text(resume["name"]).upper()]
    contact = _ascii_text(_contact_line(resume))
    if contact:
        lines.append(contact)

    _append_ats_section(lines, "Summary", [resume["summary"]])
    _append_ats_section(lines, "Skills", [", ".join(resume["skills"])])

    experience_lines = []
    for entry in resume["experience"]:
        heading = " | ".join(
            part for part in [entry["dates"], entry["title"], entry["company"], entry["location"]] if part
        )
        if heading:
            experience_lines.append(heading)
        experience_lines.extend(f"- {bullet}" for bullet in entry["bullets"])
    _append_ats_section(lines, "Work Experience", experience_lines)

    education_lines = []
    for entry in resume["education"]:
        education_lines.append(
            " | ".join(part for part in [entry["credential"], entry["institution"], entry["year"]] if part)
        )
    _append_ats_section(lines, "Education", education_lines)
    _append_ats_section(lines, "Certifications", resume["certifications"])

    text = _ascii_text("\n".join(lines).strip() + "\n")
    path.write_text(text, encoding="ascii")
    return path


def _latex_escape(value) -> str:
    """Escape text for safe use in LaTeX content."""
    text = _text(value)
    replacements = {
        "\\": r"\textbackslash{}",
        "&": r"\&",
        "%": r"\%",
        "$": r"\$",
        "#": r"\#",
        "_": r"\_",
        "{": r"\{",
        "}": r"\}",
        "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
    }
    return "".join(replacements.get(char, char) for char in text)


def _latex_name_parts(name: str) -> tuple[str, str]:
    """Split a full name for moderncv's first/last name fields."""
    parts = _text(name).split()
    if not parts:
        return "Resume", ""
    if len(parts) == 1:
        return parts[0], ""
    return " ".join(parts[:-1]), parts[-1]


def _linkedin_handle(value: str) -> str:
    """Return a LinkedIn handle suitable for moderncv social metadata."""
    cleaned = _text(value).rstrip("/")
    match = re.search(r"linkedin\.com/in/([^/?#]+)", cleaned, re.IGNORECASE)
    return match.group(1) if match else cleaned


def export_resume_tex(
    profile: dict,
    job_id: int | str,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> Path:
    """Export a Canadian-style moderncv LaTeX resume for Overleaf."""
    resume = normalize_resume_profile(profile)
    path = _resume_export_path(Path(output_dir), job_id, ".tex")
    first_name, last_name = _latex_name_parts(resume["name"])
    location = ", ".join(part for part in [resume["city"], resume["province"]] if part)

    lines = [
        r"\documentclass[11pt,letterpaper]{moderncv}",
        r"\moderncvstyle{classic}",
        r"\moderncvcolor{black}",
        r"\usepackage[utf8]{inputenc}",
        r"\usepackage[T1]{fontenc}",
        r"\usepackage[margin=1in]{geometry}",
        r"\usepackage{hyperref}",
        r"\nopagenumbers{}",
        "",
        rf"\name{{{_latex_escape(first_name)}}}{{{_latex_escape(last_name)}}}",
    ]
    if location:
        lines.append(rf"\address{{{_latex_escape(location)}}}{{}}{{}}")
    if resume["phone"]:
        lines.append(rf"\phone[mobile]{{{_latex_escape(resume['phone'])}}}")
    if resume["email"]:
        lines.append(rf"\email{{{_latex_escape(resume['email'])}}}")
    if resume["linkedin"]:
        lines.append(rf"\social[linkedin]{{{_latex_escape(_linkedin_handle(resume['linkedin']))}}}")

    lines.extend(["", r"\begin{document}", r"\makecvtitle"])

    if resume["summary"]:
        lines.extend(["", r"\section{Summary}", rf"\cvitem{{}}{{{_latex_escape(resume['summary'])}}}"])

    if resume["skills"]:
        lines.extend(["", r"\section{Skills}", rf"\cvitem{{}}{{{_latex_escape(', '.join(resume['skills']))}}}"])

    if resume["experience"]:
        lines.extend(["", r"\section{Experience}"])
        for entry in resume["experience"]:
            lines.append(
                rf"\cventry{{{_latex_escape(entry['dates'])}}}"
                rf"{{{_latex_escape(entry['title'])}}}"
                rf"{{{_latex_escape(entry['company'])}}}"
                rf"{{{_latex_escape(entry['location'])}}}"
                r"{}{\begin{itemize}"
            )
            for bullet in entry["bullets"]:
                lines.append(rf"\item {_latex_escape(bullet)}")
            lines.append(r"\end{itemize}}")

    if resume["education"]:
        lines.extend(["", r"\section{Education}"])
        for entry in resume["education"]:
            lines.append(
                rf"\cventry{{{_latex_escape(entry['year'])}}}"
                rf"{{{_latex_escape(entry['credential'])}}}"
                rf"{{{_latex_escape(entry['institution'])}}}"
                r"{}{}{}"
            )

    if resume["certifications"]:
        lines.extend(["", r"\section{Certifications}"])
        for entry in resume["certifications"]:
            lines.append(rf"\cvitem{{}}{{{_latex_escape(entry)}}}")

    lines.extend(["", r"\end{document}", ""])
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def export_resume_all(
    profile: dict,
    job_id: int | str,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> list[Path]:
    """Export DOCX, PDF, LaTeX, and ATS text resume files."""
    return [
        export_resume_docx(profile, job_id, output_dir),
        export_resume_pdf(profile, job_id, output_dir),
        export_resume_tex(profile, job_id, output_dir),
        export_resume_ats_txt(profile, job_id, output_dir),
    ]
