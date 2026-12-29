"""Smoke tests for /api/resume routes."""
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)

_PROFILE = {
    "user_id": 1, "full_name": "Jane Doe", "email": "jane@example.com",
    "phone": None, "city": "Vancouver", "province": "BC", "linkedin_url": None,
    "current_title": "Engineer", "years_experience": 5, "summary": "Python dev.",
    "skills": [{"skill": "Python", "years": 5}],
    "work_experience": [], "education": [], "certifications": [],
    "preferred_titles": ["Engineer"], "preferred_locations": ["Vancouver"],
    "salary_min": None, "salary_max": None, "work_type": "hybrid",
    "onboarding_complete": 1,
}

_RESUME = {"id": 1, "file_name": "resume.pdf", "file_type": "pdf", "word_count": 320, "imported_at": "2026-01-01", "is_active": 1}
_VALIDATION = {
    "score": 0.82,
    "complete": True,
    "sections": [{"id": "skills", "label": "Skills", "score": 1.0, "complete": True, "missing": [], "warnings": []}],
    "missing_required": [],
    "warnings": [],
    "next_actions": [],
}

_GAP = {
    "coverage": 0.65, "match_score": 0.65,
    "matched": ["python", "fastapi"], "missing": ["kubernetes"],
    "matched_phrases": [], "missing_phrases": [], "suggestions": [],
}

_DRAFT = {
    "coverage": 0.65, "summary": "Engineer targeting a backend role.",
    "strengths": ["python"], "evidence": [], "bullet_suggestions": [],
    "verify_before_using": [], "missing_keywords": [],
}


def test_get_profile_ok():
    with patch("services.resume.get_profile", return_value=_PROFILE):
        resp = client.get("/api/resume/profile")
    assert resp.status_code == 200
    assert resp.json()["full_name"] == "Jane Doe"


def test_get_profile_not_found():
    with patch("services.resume.get_profile", return_value=None):
        resp = client.get("/api/resume/profile")
    assert resp.status_code == 404
    assert "python main.py profile setup" in resp.json()["error"]["message"]


def test_validate_profile_ok():
    with patch("services.resume.validate_profile", return_value=_VALIDATION):
        resp = client.get("/api/resume/profile/validation")
    assert resp.status_code == 200
    assert resp.json()["complete"] is True


def test_export_profile_ok():
    with patch("services.resume.export_profile", return_value={
        "schema_version": 1,
        "exported_at": "2026-06-01T00:00:00+00:00",
        "profile": _PROFILE,
        "validation": _VALIDATION,
    }):
        resp = client.get("/api/resume/profile/export")
    assert resp.status_code == 200
    assert resp.json()["profile"]["full_name"] == "Jane Doe"


def test_import_profile_ok():
    with patch("services.resume.import_profile", return_value=_PROFILE) as importer:
        resp = client.post("/api/resume/profile/import", json={"profile": _PROFILE})
    assert resp.status_code == 200
    assert resp.json()["full_name"] == "Jane Doe"
    importer.assert_called_once()


def test_get_active_resume_ok():
    with patch("services.resume.get_resume", return_value=_RESUME):
        resp = client.get("/api/resume/active")
    assert resp.status_code == 200
    assert resp.json()["file_name"] == "resume.pdf"


def test_get_active_resume_not_found():
    with patch("services.resume.get_resume", return_value=None):
        resp = client.get("/api/resume/active")
    assert resp.status_code == 404


def test_get_current_resume_returns_null_for_empty_state():
    with patch("services.resume.get_resume", return_value=None):
        resp = client.get("/api/v1/resume/current")
    assert resp.status_code == 200
    assert resp.json() is None


def test_import_resume_returns_resume_and_profile_suggestions():
    with patch("services.resume.import_resume", return_value={
        "resume": _RESUME,
        "profile": None,
        "profile_updated": False,
        "profile_suggestions": _PROFILE,
        "profile_fields": ["full_name", "skills"],
    }):
        resp = client.post(
            "/api/resume/import",
            files={"file": ("resume.pdf", b"%PDF-1.4 fake", "application/pdf")},
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["resume"]["file_name"] == "resume.pdf"
    assert body["profile_updated"] is False
    assert body["profile_suggestions"]["full_name"] == "Jane Doe"
    assert body["profile_fields"] == ["full_name", "skills"]


def test_import_resume_rejects_oversize_with_413():
    """An upload above the byte cap is rejected at the router with 413, service untouched."""
    from config import settings

    limit = settings.resume_max_upload_bytes
    oversized = b"%PDF-" + b"\x00" * (limit + 1)
    with patch("services.resume.import_resume") as svc_import:
        resp = client.post(
            "/api/resume/import",
            files={"file": ("resume.pdf", oversized, "application/pdf")},
        )
    assert resp.status_code == 413
    svc_import.assert_not_called()


def test_bounded_upload_reader_never_requests_the_entire_body():
    import asyncio
    from api.routers.resume import _UPLOAD_READ_CHUNK_BYTES, _read_upload_bounded

    class ChunkedUpload:
        def __init__(self):
            self.requests = []
            self.parts = [b"abc", b"def", b""]

        async def read(self, size):
            self.requests.append(size)
            return self.parts.pop(0)

    upload = ChunkedUpload()
    result = asyncio.run(_read_upload_bounded(upload, 1024 * 1024))

    assert result == b"abcdef"
    assert upload.requests
    assert max(upload.requests) <= _UPLOAD_READ_CHUNK_BYTES


def test_bounded_upload_reader_rejects_actual_bytes_with_413():
    import asyncio
    from fastapi import HTTPException
    from api.routers.resume import _read_upload_bounded

    class OversizedUpload:
        async def read(self, size):
            return b"x" * size

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(_read_upload_bounded(OversizedUpload(), 10))

    assert exc_info.value.status_code == 413


def test_delete_resume_ok():
    with patch("services.resume.delete_resume", return_value={"deleted": True, "next_active_id": None}):
        resp = client.delete("/api/resume/1")
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


def test_delete_resume_not_found():
    with patch("services.resume.delete_resume", return_value=None):
        resp = client.delete("/api/resume/999")
    assert resp.status_code == 404


def test_diff_resumes_ok():
    with patch("services.resume.diff_resumes", return_value={
        "left": _RESUME,
        "right": {**_RESUME, "id": 2, "file_name": "new.pdf"},
        "summary": {"added": 1, "removed": 0, "unchanged": 2},
        "truncated": False,
        "lines": [{"kind": "added", "text": "FastAPI"}],
    }):
        resp = client.get("/api/resume/diff/1/2")
    assert resp.status_code == 200
    assert resp.json()["summary"]["added"] == 1


def test_get_gaps_ok():
    with patch("services.resume.get_gaps", return_value=_GAP):
        resp = client.get("/api/resume/gaps/10")
    assert resp.status_code == 200
    assert resp.json()["coverage"] == 0.65


def test_get_gaps_job_not_found():
    with patch("services.resume.get_gaps", side_effect=ValueError("Job ID 999 not found.")):
        resp = client.get("/api/resume/gaps/999")
    assert resp.status_code == 404


def test_get_gaps_no_resume():
    with patch("services.resume.get_gaps", side_effect=RuntimeError("No active resume")):
        resp = client.get("/api/resume/gaps/10")
    assert resp.status_code == 409


def test_get_tailor_draft_ok():
    with patch("services.resume.get_tailor_draft", return_value=_DRAFT):
        resp = client.get("/api/resume/draft/10")
    assert resp.status_code == 200
    assert resp.json()["coverage"] == 0.65


def test_get_tailor_draft_no_resume():
    with patch("services.resume.get_tailor_draft", side_effect=RuntimeError("No active resume")):
        resp = client.get("/api/resume/draft/10")
    assert resp.status_code == 409


def test_tailor_with_llm_no_api_key():
    with patch("services.resume.tailor_with_llm", side_effect=RuntimeError("ANTHROPIC_API_KEY is not set")):
        resp = client.post("/api/resume/tailor/10")
    assert resp.status_code == 409


def test_tailor_with_llm_job_not_found():
    with patch("services.resume.tailor_with_llm", side_effect=ValueError("Job ID 999 not found.")):
        resp = client.post("/api/resume/tailor/999")
    assert resp.status_code == 404
