import json
import re

from docx import Document

from resume.exporter import (
    export_resume_all,
    export_resume_ats_txt,
    export_resume_docx,
    export_resume_pdf,
    export_resume_tex,
    export_tailor_draft_docx,
    normalize_resume_profile,
)


def sample_profile():
    return {
        "full_name": "Jane Candidate",
        "city": "Vancouver",
        "province": "BC",
        "phone": "604-555-0199",
        "email": "jane@example.com",
        "linkedin_url": "linkedin.com/in/jane-candidate",
        "summary": "Administrative professional with scheduling and payroll experience.",
        "skills": json.dumps([
            {"skill": "Scheduling", "years": 4, "level": "Advanced"},
            {"skill": "Payroll", "years": 2, "level": "Intermediate"},
        ]),
        "work_experience": json.dumps([
            {
                "title": "Office Assistant",
                "company": "North Clinic",
                "location": "Burnaby, BC",
                "start": "Jan 2020",
                "end": "Feb 2022",
                "bullets": ["Handled phones and appointment calendars."],
            },
            {
                "title": "Office Supervisor",
                "company": "West Health",
                "location": "Vancouver, BC",
                "start": "2022-03",
                "end": "Present",
                "bullets": ["Supervise administrative staff.", "Maintain payroll records."],
            },
        ]),
        "education": json.dumps([
            {"degree": "Diploma", "field": "Office Administration", "institution": "BCIT", "year": "2019"}
        ]),
        "certifications": json.dumps(["First Aid", "WHMIS"]),
    }


def test_export_tailor_draft_docx_creates_separate_file(tmp_path):
    draft = {
        "coverage": 0.5,
        "summary": "Administrative professional targeting an Office Supervisor.",
        "evidence": ["Supervise and train new administrative staff."],
        "bullet_suggestions": ["Reframe an existing bullet to emphasize: train employees."],
        "verify_before_using": ["coordinate work schedules"],
        "missing_keywords": ["coordinate", "schedules"],
    }
    path = export_tailor_draft_docx(
        draft,
        "Original resume text",
        {"id": 148, "title": "Office Supervisor", "company": "Western Community College"},
        tmp_path,
    )

    assert path.exists()
    assert path.suffix == ".docx"
    text = "\n".join(paragraph.text for paragraph in Document(path).paragraphs)
    assert "Draft only" in text
    assert "coordinate work schedules" in text
    assert "Original resume text" in text


def test_normalize_resume_profile_orders_experience_and_dates():
    resume = normalize_resume_profile(sample_profile())

    assert resume["name"] == "Jane Candidate"
    assert resume["skills"] == ["Scheduling", "Payroll"]
    assert resume["experience"][0]["title"] == "Office Supervisor"
    assert resume["experience"][0]["dates"] == "2022-03 to Present"
    assert resume["experience"][1]["dates"] == "2020-01 to 2022-02"
    assert resume["education"][0]["year"] == "2019-01"


def test_export_resume_pdf_creates_canadian_resume_file(tmp_path):
    path = export_resume_pdf(sample_profile(), 42, tmp_path)

    assert path.exists()
    assert path.suffix == ".pdf"
    assert re.match(r"42_\d{8}_\d{6}_\d{6}\.pdf", path.name)
    assert path.stat().st_size > 0


def test_export_resume_docx_creates_canadian_resume_file(tmp_path):
    path = export_resume_docx(sample_profile(), 42, tmp_path)

    assert path.exists()
    assert re.match(r"42_\d{8}_\d{6}_\d{6}\.docx", path.name)
    text = "\n".join(paragraph.text for paragraph in Document(path).paragraphs)
    assert "Jane Candidate" in text
    assert "Work Experience" in text
    assert "- Supervise administrative staff." in text


def test_export_resume_ats_txt_is_ascii_with_headers_and_dates(tmp_path):
    profile = sample_profile()
    profile["summary"] = "Administrative professional - payroll and scheduling."
    path = export_resume_ats_txt(profile, 42, tmp_path)

    text = path.read_text(encoding="ascii")
    assert path.name.endswith("_ats.txt")
    assert "SUMMARY\n=======" in text
    assert "SKILLS\n======" in text
    assert "WORK EXPERIENCE\n===============" in text
    assert "2022-03 to Present | Office Supervisor" in text
    assert "- Supervise administrative staff." in text
    assert all(ord(char) < 128 for char in text)


def test_export_resume_tex_uses_moderncv_sections_and_escapes(tmp_path):
    profile = sample_profile()
    profile["full_name"] = "Jane A&B Candidate"
    profile["work_experience"] = json.dumps([
        {
            "title": "Office Supervisor",
            "company": "West & Health",
            "location": "Vancouver, BC",
            "start": "2022-03",
            "end": "Present",
            "bullets": ["Maintain payroll records & appointment calendars."],
        }
    ])
    path = export_resume_tex(profile, 42, tmp_path)

    text = path.read_text(encoding="utf-8")
    assert path.suffix == ".tex"
    assert r"\documentclass[11pt,letterpaper]{moderncv}" in text
    assert r"\section{Summary}" in text
    assert r"\section{Skills}" in text
    assert r"\section{Experience}" in text
    assert r"\section{Education}" in text
    assert r"\cventry{2022-03 to Present}{Office Supervisor}{West \& Health}{Vancouver, BC}{}{\begin{itemize}" in text
    assert r"\item Maintain payroll records \& appointment calendars." in text
    assert "photo" not in text.lower()


def test_export_resume_all_creates_all_four_formats(tmp_path):
    paths = export_resume_all(sample_profile(), 42, tmp_path)

    assert len(paths) == 4
    assert {path.suffix for path in paths} == {".docx", ".pdf", ".tex", ".txt"}
    assert all(path.exists() for path in paths)


def test_export_resume_docx_avoids_filename_collision(monkeypatch, tmp_path):
    monkeypatch.setattr("resume.exporter._timestamp", lambda: "20260526_010203_000000")
    first = export_resume_docx(sample_profile(), 42, tmp_path)
    second = export_resume_docx(sample_profile(), 42, tmp_path)

    assert first.exists()
    assert second.exists()
    assert first != second
    assert second.stem.endswith("_1")

def test_pdf_round_trip_preserves_text_and_literal_markup(tmp_path):
    from candidate_profile.parser import _extract_text
    from resume.parser import parse_resume

    profile = sample_profile()
    profile["summary"] = "Montréal & Québec | #text(123) <literal> 50% $5"
    path = export_resume_pdf(profile, 17, tmp_path)
    for text in (_extract_text(str(path)), parse_resume(str(path))["raw_text"]):
        for value in ("Jane Candidate", "Montréal", "#text(123)", "jane@example.com",
                      "North Clinic", "Work Experience", "Education", "Payroll"):
            assert value in text


def test_pdf_readers_handle_multiple_pages_and_reject_unusable_documents(tmp_path):
    import pytest
    from pypdf import PdfWriter
    import typst
    from candidate_profile.parser import _extract_text
    from resume.parser import parse_resume

    path = tmp_path / "example.pdf"
    path.write_bytes(typst.compile(b"First section #pagebreak() Final section"))
    assert "Final section" in parse_resume(str(path))["raw_text"]
    assert "First section" in _extract_text(str(path))
    for case in ("broken", "blank", "encrypted"):
        if case == "broken":
            path.write_bytes(b"invalid")
        else:
            writer = PdfWriter()
            writer.add_blank_page(width=612, height=792)
            if case == "encrypted":
                writer.encrypt("fixture-only")
            writer.write(path)
        for reader in (_extract_text, parse_resume):
            with pytest.raises(ValueError):
                reader(str(path))
