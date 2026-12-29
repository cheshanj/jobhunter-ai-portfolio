"""Tests for services/resume.py."""
import json
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import pytest

import services.resume as svc


@pytest.fixture()
def mock_conn(monkeypatch):
    conn = MagicMock()

    @contextmanager
    def _fake_ctx():
        yield conn

    monkeypatch.setattr(svc, "db_connection", _fake_ctx)
    return conn


_PROFILE = {
    "user_id": 1,
    "full_name": "Jane Doe",
    "phone_country_code": "+1",
    "country": "Canada",
    "skills": json.dumps([{"skill": "Python", "years": 5}]),
    "work_experience": json.dumps([{"title": "Dev", "bullets": ["Built APIs"]}]),
    "education": json.dumps([]),
    "certifications": json.dumps([]),
    "preferred_titles": json.dumps(["Engineer"]),
    "preferred_locations": json.dumps(["Vancouver"]),
    "onboarding_complete": 1,
}

_RESUME = {"id": 1, "raw_text": "Python developer with 5 years experience.", "is_active": 1}
_JOB = {
    "id": 10,
    "title": "Backend Engineer",
    "company": "Acme",
    "description": "Python FastAPI skills needed to build reliable backend APIs for operations teams.",
}


# ── _decode_profile ───────────────────────────────────────────────────────────

def test_decode_profile_parses_json_fields():
    decoded = svc._decode_profile(_PROFILE)
    assert isinstance(decoded["skills"], list)
    assert decoded["skills"][0]["skill"] == "Python"
    assert isinstance(decoded["work_experience"], list)


def test_decode_profile_handles_none_fields():
    raw = {**_PROFILE, "skills": None, "education": None}
    decoded = svc._decode_profile(raw)
    assert decoded["skills"] == []
    assert decoded["education"] == []


# ── get_profile ───────────────────────────────────────────────────────────────

def test_get_profile_returns_decoded(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "get_user_profile", lambda conn, user_id: _PROFILE)
    result = svc.get_profile()
    assert isinstance(result["skills"], list)


def test_get_profile_returns_none_when_missing(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "get_user_profile", lambda conn, user_id: None)
    assert svc.get_profile() is None


# ── update_profile ────────────────────────────────────────────────────────────

def test_update_profile_delegates(mock_conn, monkeypatch):
    captured = {}
    monkeypatch.setattr(svc, "get_user_profile", lambda conn, user_id: None)
    def _upsert(_conn, profile, _user_id):
        captured["profile"] = profile
        return 1
    monkeypatch.setattr(svc, "upsert_user_profile", _upsert)
    assert svc.update_profile({"full_name": "Jane Doe", "skills": [{"skill": "Python"}]}) == 1
    assert captured["profile"]["full_name"] == "Jane Doe"
    # Skills are stored in the canonical shape from candidate_profile/fields.py.
    assert captured["profile"]["skills"] == json.dumps([{"skill": "Python", "years": None, "level": None}])


def test_validate_profile_reports_completeness(mock_conn, monkeypatch):
    full_profile = {
        **_PROFILE,
        "email": "jane@example.com",
        "city": "Vancouver",
        "province": "BC",
        "country": "Canada",
        "current_title": "Developer",
        "summary": "Backend developer with reliable API, operations, documentation, reporting, integration, and support experience.",
        "work_experience": json.dumps([{
            "title": "Dev",
            "company": "Acme",
            "start": "2020-01",
            "end": "Present",
            "bullets": ["Built APIs", "Improved reporting", "Documented workflows"],
        }]),
        "skills": json.dumps([
            {"skill": "Python", "years": 5, "level": "advanced"},
            {"skill": "FastAPI", "years": 3, "level": "intermediate"},
            {"skill": "SQL", "years": 4, "level": "advanced"},
        ]),
        "education": json.dumps([{"degree": "Diploma", "institution": "BCIT"}]),
        "work_type": "hybrid",
    }
    monkeypatch.setattr(svc, "get_user_profile", lambda conn, user_id: full_profile)
    monkeypatch.setattr(svc, "get_active_resume", lambda conn, user_id: {"id": 1, "word_count": 300})

    result = svc.validate_profile()

    assert result["complete"] is True
    assert result["score"] >= 0.75
    assert result["missing_required"] == []


def test_validate_profile_required_score_not_penalized_by_optional_only_sections(mock_conn, monkeypatch):
    partial_profile = {
        **_PROFILE,
        "email": "jane@example.com",
        "city": "Vancouver",
        "province": "BC",
        "country": "Canada",
        "postal_code": "V6B 1A1",
        "current_title": "Developer",
        "summary": "",
        "work_experience": json.dumps([]),
        "skills": json.dumps([]),
        "education": json.dumps([]),
        "certifications": json.dumps([]),
        "preferred_titles": json.dumps([]),
        "preferred_locations": json.dumps([]),
    }
    monkeypatch.setattr(svc, "get_user_profile", lambda conn, user_id: partial_profile)
    monkeypatch.setattr(svc, "get_active_resume", lambda conn, user_id: {"id": 1, "word_count": 300})

    result = svc.validate_profile()
    sections = {section["id"]: section for section in result["sections"]}

    assert sections["education"]["complete"] is True
    assert sections["education"]["score"] == 0.0
    assert sections["education"]["counts_toward_score"] is False
    assert sections["work"]["score"] == 0.0
    assert sections["contact"]["complete"] is True
    assert sections["contact"]["score"] >= 0.85
    assert "Add at least one work history entry." in result["missing_required"]


def test_validate_profile_scores_optional_section_after_details_are_added(mock_conn, monkeypatch):
    profile = {
        **_PROFILE,
        "education": json.dumps([{"degree": "Diploma", "institution": "BCIT"}]),
    }
    monkeypatch.setattr(svc, "get_user_profile", lambda conn, user_id: profile)
    monkeypatch.setattr(svc, "get_active_resume", lambda conn, user_id: None)

    result = svc.validate_profile()
    sections = {section["id"]: section for section in result["sections"]}

    assert sections["education"]["score"] == 1.0
    assert sections["education"]["counts_toward_score"] is True


def test_export_profile_excludes_raw_resume_text(mock_conn, monkeypatch):
    profile = {**_PROFILE, "resume_raw_text": "private resume text", "resume_file_path": "resume.pdf"}
    monkeypatch.setattr(svc, "get_user_profile", lambda conn, user_id: profile)
    monkeypatch.setattr(svc, "get_active_resume", lambda conn, user_id: {"id": 1, "word_count": 300})

    result = svc.export_profile()

    assert result["schema_version"] == 1
    assert "resume_raw_text" not in result["profile"]
    assert result["profile"]["full_name"] == "Jane Doe"


def test_diff_resumes_returns_added_and_removed_lines(mock_conn, monkeypatch):
    resumes = {
        1: {"id": 1, "file_name": "old.pdf", "raw_text": "Python\nScheduling\nPayroll", "word_count": 3},
        2: {"id": 2, "file_name": "new.pdf", "raw_text": "Python\nFastAPI\nPayroll", "word_count": 3},
    }
    monkeypatch.setattr(svc, "db_get_resume_by_id", lambda conn, rid, user_id: resumes.get(rid))

    result = svc.diff_resumes(1, 2)

    assert result["summary"]["added"] == 1
    assert result["summary"]["removed"] == 1
    assert any(line["kind"] == "added" and line["text"] == "FastAPI" for line in result["lines"])


# ── get_resume ────────────────────────────────────────────────────────────────

def test_get_resume_returns_active(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "get_active_resume", lambda conn: _RESUME)
    assert svc.get_resume()["id"] == 1


def test_get_resume_returns_none_when_missing(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "get_active_resume", lambda conn: None)
    assert svc.get_resume() is None


def test_import_resume_initializes_profile_when_missing(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "insert_resume", lambda *args, **kwargs: 1)
    monkeypatch.setattr(svc, "get_active_resume", lambda conn, user_id: {"id": 9, "file_name": "resume.pdf"})
    profiles = [None, {**_PROFILE, "full_name": "Jane Parsed", "email": "jane@example.com"}]
    monkeypatch.setattr(svc, "get_user_profile", lambda conn, user_id: profiles.pop(0))
    captured = {}
    def _upsert(_conn, profile, _user_id):
        captured["profile"] = profile
        return 1
    monkeypatch.setattr(svc, "upsert_user_profile", _upsert)
    monkeypatch.setattr("candidate_profile.parser.parse_resume_for_profile", lambda path: {
        "raw_text": "Jane Doe jane@example.com Python",
        "full_name": "Jane Parsed",
        "email": "jane@example.com",
        "phone_country_code": "+1",
        "city": "Mission",
        "province": "British Columbia",
        "country": "Canada",
        "postal_code": "V2V 1A1",
        "skills": [{"skill": "Python", "years": None, "level": None}],
        "work_experience": [{"title": "Developer", "company": "Acme", "bullets": ["Built APIs"]}],
        "education": [],
        "certifications": ["PMP"],
    })

    result = svc.import_resume(b"%PDF-1.4 fake", "resume.pdf", user_id=1)

    assert result["resume"]["id"] == 9
    assert result["profile_updated"] is True
    assert result["profile"]["full_name"] == "Jane Parsed"
    assert captured["profile"]["full_name"] == "Jane Parsed"
    assert captured["profile"]["email"] == "jane@example.com"
    assert captured["profile"]["postal_code"] == "V2V 1A1"
    assert captured["profile"]["country"] == "Canada"
    assert json.loads(captured["profile"]["skills"])[0]["skill"] == "Python"
    assert captured["profile"]["resume_raw_text"].startswith("Jane Doe")
    assert captured["profile"]["resume_file_path"] == "resume.pdf"
    assert captured["profile"]["onboarding_complete"] == 1


def test_import_resume_returns_profile_suggestion_when_profile_exists(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "insert_resume", lambda *args, **kwargs: 1)
    monkeypatch.setattr(svc, "get_active_resume", lambda conn, user_id: {"id": 9, "file_name": "resume.pdf"})
    monkeypatch.setattr(svc, "get_user_profile", lambda conn, user_id: {
        **_PROFILE,
        "preferred_locations": json.dumps(["Victoria"]),
        "salary_min": 65000,
    })
    upsert = MagicMock()
    monkeypatch.setattr(svc, "upsert_user_profile", upsert)
    monkeypatch.setattr("candidate_profile.parser.parse_resume_for_profile", lambda path: {
        "raw_text": "Jane Doe jane@example.com Python",
        "full_name": "Jane Parsed",
        "email": "jane@example.com",
        "city": "Mission",
        "province": "British Columbia",
        "country": "Canada",
        "postal_code": "V2V 1A1",
        "skills": [{"skill": "Python", "years": None, "level": None}],
        "work_experience": [{"title": "Developer", "company": "Acme", "bullets": ["Built APIs"]}],
        "education": [],
        "certifications": ["PMP"],
    })

    result = svc.import_resume(b"%PDF-1.4 fake", "resume.pdf", user_id=1)

    assert result["resume"]["id"] == 9
    assert result["profile_updated"] is False
    assert result["profile"] is None
    upsert.assert_not_called()
    suggestion = result["profile_suggestions"]
    assert suggestion["full_name"] == "Jane Parsed"
    assert suggestion["email"] == "jane@example.com"
    assert suggestion["postal_code"] == "V2V 1A1"
    assert suggestion["preferred_locations"] == ["Victoria"]
    assert suggestion["salary_min"] == 65000
    assert "full_name" in result["profile_fields"]
    assert "skills" in result["profile_fields"]


def test_import_resume_rejects_content_extension_mismatch(mock_conn, monkeypatch):
    """A payload named .pdf whose bytes aren't a PDF is rejected before parsing."""
    called = {"parsed": False}

    def _should_not_run(path):
        called["parsed"] = True
        return {}

    monkeypatch.setattr("candidate_profile.parser.parse_resume_for_profile", _should_not_run)

    with pytest.raises(ValueError, match="does not match"):
        svc.import_resume(b"MZ\x90\x00 not a pdf", "resume.pdf", user_id=1)
    assert called["parsed"] is False


def test_import_resume_rejects_oversize(mock_conn, monkeypatch):
    """An upload above the configured byte cap is rejected before parsing."""
    from config import settings

    limit = settings.resume_max_upload_bytes
    oversized = b"%PDF-" + b"\x00" * (limit + 1)

    monkeypatch.setattr(
        "candidate_profile.parser.parse_resume_for_profile",
        lambda path: pytest.fail("parser must not run on oversized upload"),
    )

    with pytest.raises(ValueError, match="too large"):
        svc.import_resume(oversized, "resume.pdf", user_id=1)


def test_delete_resume_delegates(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "db_delete_resume", lambda conn, resume_id, user_id: {"deleted": True, "next_active_id": None})
    assert svc.delete_resume(7, user_id=2) == {"deleted": True, "next_active_id": None}


# ── get_gaps ──────────────────────────────────────────────────────────────────

def test_get_gaps_raises_when_job_missing(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "get_job_by_id", lambda conn, job_id: None)
    monkeypatch.setattr(svc, "get_active_resume", lambda conn: _RESUME)
    with pytest.raises(ValueError, match="not found"):
        svc.get_gaps(999)


def test_get_gaps_raises_when_no_resume(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "get_job_by_id", lambda conn, job_id: _JOB)
    monkeypatch.setattr(svc, "get_active_resume", lambda conn: None)
    with pytest.raises(RuntimeError, match="No active resume"):
        svc.get_gaps(10)


def test_get_gaps_returns_analysis(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "get_job_by_id", lambda conn, job_id: _JOB)
    monkeypatch.setattr(svc, "get_active_resume", lambda conn: _RESUME)
    monkeypatch.setattr(svc, "analyze_gap", lambda resume_text, job_text: {"coverage": 0.5, "matched": []})
    result = svc.get_gaps(10)
    assert "coverage" in result


# ── get_tailor_draft ──────────────────────────────────────────────────────────

def test_get_tailor_draft_raises_when_job_missing(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "get_job_by_id", lambda conn, job_id: None)
    monkeypatch.setattr(svc, "get_active_resume", lambda conn: _RESUME)
    with pytest.raises(ValueError):
        svc.get_tailor_draft(999)


def test_get_tailor_draft_raises_when_no_resume(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "get_job_by_id", lambda conn, job_id: _JOB)
    monkeypatch.setattr(svc, "get_active_resume", lambda conn: None)
    with pytest.raises(RuntimeError, match="No active resume"):
        svc.get_tailor_draft(10)


def test_get_tailor_draft_returns_draft(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "get_job_by_id", lambda conn, job_id: _JOB)
    monkeypatch.setattr(svc, "get_active_resume", lambda conn: _RESUME)
    monkeypatch.setattr(svc, "build_tailor_draft", lambda **kw: {"coverage": 0.6, "summary": "X"})
    result = svc.get_tailor_draft(10)
    assert result["coverage"] == 0.6


# ── export_draft ──────────────────────────────────────────────────────────────

def test_export_draft_raises_when_job_missing(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "get_job_by_id", lambda conn, job_id: None)
    monkeypatch.setattr(svc, "get_active_resume", lambda conn: _RESUME)
    with pytest.raises(ValueError, match="not found"):
        svc.export_draft(999)


def test_export_draft_raises_when_no_resume(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "get_job_by_id", lambda conn, job_id: _JOB)
    monkeypatch.setattr(svc, "get_active_resume", lambda conn: None)
    with pytest.raises(RuntimeError, match="No active resume"):
        svc.export_draft(10)


def test_export_draft_returns_path(mock_conn, monkeypatch):
    from pathlib import Path
    fake_path = Path("outputs/resume_drafts/draft.docx")
    monkeypatch.setattr(svc, "get_job_by_id", lambda conn, job_id: _JOB)
    monkeypatch.setattr(svc, "get_active_resume", lambda conn: _RESUME)
    monkeypatch.setattr(svc, "build_tailor_draft", lambda **kw: {
        "coverage": 0.6, "summary": "X", "evidence": [], "bullet_suggestions": [],
        "verify_before_using": [], "missing_keywords": [],
    })
    import resume.exporter as exp_mod
    monkeypatch.setattr(exp_mod, "export_tailor_draft_docx", lambda *a, **kw: fake_path)
    result = svc.export_draft(10)
    assert result == fake_path


# ── tailor_with_llm ───────────────────────────────────────────────────────────

def test_tailor_with_llm_raises_when_no_api_key(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "llm_available", lambda: False)
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        svc.tailor_with_llm(10)


def test_tailor_with_llm_raises_when_job_missing(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "llm_available", lambda: True)
    monkeypatch.setattr(svc, "get_job_by_id", lambda conn, job_id: None)
    monkeypatch.setattr(svc, "get_active_resume", lambda conn: _RESUME)
    monkeypatch.setattr(svc, "get_user_profile", lambda conn, user_id: _PROFILE)
    with pytest.raises(ValueError):
        svc.tailor_with_llm(999)


# ── export ────────────────────────────────────────────────────────────────────

def test_export_raises_on_invalid_format(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "get_job_by_id", lambda conn, job_id: _JOB)
    monkeypatch.setattr(svc, "get_tailored_resume", lambda conn, job_id, user_id: {"has_unapproved": 0})
    monkeypatch.setattr(svc, "get_user_profile", lambda conn, user_id: _PROFILE)
    with pytest.raises(ValueError, match="Invalid format"):
        svc.export(10, fmt="odt")


def test_export_raises_when_unapproved(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "get_job_by_id", lambda conn, job_id: _JOB)
    monkeypatch.setattr(svc, "get_tailored_resume", lambda conn, job_id, user_id: {"has_unapproved": 1})
    monkeypatch.setattr(svc, "get_user_profile", lambda conn, user_id: _PROFILE)
    with pytest.raises(RuntimeError, match="unapproved"):
        svc.export(10)


def test_export_raises_when_no_tailored(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "get_job_by_id", lambda conn, job_id: _JOB)
    monkeypatch.setattr(svc, "get_tailored_resume", lambda conn, job_id, user_id: None)
    monkeypatch.setattr(svc, "get_user_profile", lambda conn, user_id: _PROFILE)
    with pytest.raises(RuntimeError, match="No tailored resume"):
        svc.export(10)


def test_export_supports_web_formats_and_records_artifact(mock_conn, monkeypatch, tmp_path):
    tailored = {"id": 44, "job_id": 10, "has_unapproved": 0}
    recorded = []
    marked = []
    monkeypatch.setattr(svc, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(svc, "get_job_by_id", lambda conn, job_id: _JOB)
    monkeypatch.setattr(svc, "get_tailored_resume", lambda conn, job_id, user_id: tailored)
    monkeypatch.setattr(svc, "get_user_profile", lambda conn, user_id: _PROFILE)
    monkeypatch.setattr(svc, "mark_tailored_resume_exported", lambda conn, tailored_id, path: marked.append((tailored_id, path)))
    monkeypatch.setattr(svc, "record_generated_artifact", lambda conn, **kwargs: recorded.append(kwargs) or 1)

    import resume.exporter as exp

    def fake_export(suffix):
        def _inner(profile, job_id, output_dir):
            path = output_dir / f"resume_{job_id}{suffix}"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("resume", encoding="utf-8")
            return path
        return _inner

    monkeypatch.setattr(exp, "export_resume_pdf", fake_export(".pdf"))
    monkeypatch.setattr(exp, "export_resume_tex", fake_export(".tex"))
    monkeypatch.setattr(exp, "export_resume_ats_txt", fake_export("_ats.txt"))

    expected = {
        "pdf": ("application/pdf", ".pdf"),
        "tex": ("application/x-tex", ".tex"),
        "ats": ("text/plain", ".txt"),
    }
    for fmt, (mime, suffix) in expected.items():
        path = svc.export(10, fmt=fmt, user_id=7)
        assert path.name.endswith(suffix)
        assert recorded[-1]["mime_type"] == mime
        assert recorded[-1]["artifact_type"] == "resume_export"
        assert recorded[-1]["source_table"] == "tailored_resumes"
        assert recorded[-1]["source_id"] == 44
        assert marked[-1][0] == 44


def test_export_applies_approved_tailored_bullets(mock_conn, monkeypatch, tmp_path):
    tailored = {
        "id": 44,
        "job_id": 10,
        "has_unapproved": 0,
        "changes_made": json.dumps([
            {
                "original": "Built APIs",
                "rewritten": "Built reliable backend APIs for operations teams",
                "change_type": "reframed",
                "status": "accepted",
            },
            {
                "original": "Unsupported supervision gap",
                "rewritten": "Supervised staff",
                "change_type": "gap_flagged",
                "status": "flagged",
            },
        ]),
    }
    exported_profiles = []
    monkeypatch.setattr(svc, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(svc, "get_job_by_id", lambda conn, job_id: _JOB)
    monkeypatch.setattr(svc, "get_tailored_resume", lambda conn, job_id, user_id: tailored)
    monkeypatch.setattr(svc, "get_user_profile", lambda conn, user_id: _PROFILE)
    monkeypatch.setattr(svc, "mark_tailored_resume_exported", lambda conn, tailored_id, path: None)
    monkeypatch.setattr(svc, "record_generated_artifact", lambda conn, **kwargs: 1)

    import resume.exporter as exp

    def fake_export(profile, job_id, output_dir):
        exported_profiles.append(profile)
        path = output_dir / f"resume_{job_id}.docx"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("resume", encoding="utf-8")
        return path

    monkeypatch.setattr(exp, "export_resume_docx", fake_export)

    svc.export(10, fmt="docx", user_id=7)

    bullets = exported_profiles[0]["work_experience"][0]["bullets"]
    assert bullets == ["Built reliable backend APIs for operations teams"]
    assert "Supervised staff" not in bullets


def test_export_all_creates_zip_and_records_artifact(mock_conn, monkeypatch, tmp_path):
    tailored = {"id": 45, "job_id": 10, "has_unapproved": 0}
    recorded = []
    monkeypatch.setattr(svc, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(svc, "get_job_by_id", lambda conn, job_id: _JOB)
    monkeypatch.setattr(svc, "get_tailored_resume", lambda conn, job_id, user_id: tailored)
    monkeypatch.setattr(svc, "get_user_profile", lambda conn, user_id: _PROFILE)
    monkeypatch.setattr(svc, "mark_tailored_resume_exported", lambda conn, tailored_id, path: None)
    monkeypatch.setattr(svc, "record_generated_artifact", lambda conn, **kwargs: recorded.append(kwargs) or 1)

    import resume.exporter as exp

    def fake_export_all(profile, job_id, output_dir):
        output_dir.mkdir(parents=True, exist_ok=True)
        paths = []
        for name in ("resume.docx", "resume.pdf", "resume.tex", "resume_ats.txt"):
            path = output_dir / name
            path.write_text(name, encoding="utf-8")
            paths.append(path)
        return paths

    monkeypatch.setattr(exp, "export_resume_all", fake_export_all)
    monkeypatch.setattr(exp, "_timestamp", lambda: "20260602_010203_000000")

    path = svc.export(10, fmt="all", user_id=7)

    assert path.suffix == ".zip"
    assert path.exists()
    assert recorded[-1]["mime_type"] == "application/zip"
    assert recorded[-1]["file_path"] == path


def test_archive_tailored_version_can_cleanup_outputs(mock_conn, monkeypatch):
    cleaned = []
    monkeypatch.setattr(svc, "db_archive_tailored_resume", lambda conn, tailored_id, user_id: True)
    monkeypatch.setattr(svc, "cleanup_source_artifacts", lambda user_id, source_table, source_id: cleaned.append((user_id, source_table, source_id)) or 2)

    assert svc.archive_tailored_version(44, user_id=7, cleanup_outputs=True) is True

    assert cleaned == [(7, "tailored_resumes", 44)]


def test_archive_tailored_version_defaults_to_keep_outputs(mock_conn, monkeypatch):
    cleaned = []
    monkeypatch.setattr(svc, "db_archive_tailored_resume", lambda conn, tailored_id, user_id: True)
    monkeypatch.setattr(svc, "cleanup_source_artifacts", lambda *args: cleaned.append(args) or 1)

    assert svc.archive_tailored_version(44, user_id=7) is True

    assert cleaned == []
