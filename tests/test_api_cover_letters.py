"""Tests for api/routers/cover_letters.py."""
import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch

from api.main import app

client = TestClient(app)


def _letter(letter_id=1, job_id=10, approved=0):
    return {
        "id": letter_id,
        "user_id": 1,
        "job_id": job_id,
        "content": "Cover letter body here.",
        "approved": approved,
        "created_at": "2024-01-01T00:00:00+00:00",
        "exported_at": None,
        "export_path": None,
    }


# ── POST /api/cover-letters/generate/{job_id} ─────────────────────────────────

def test_generate_returns_409_if_no_api_key():
    with patch("services.cover_letters.is_available", return_value=False):
        r = client.post("/api/cover-letters/generate/10")
    assert r.status_code == 409
    assert "ANTHROPIC_API_KEY" in r.json()["error"]["message"]


def test_generate_returns_404_if_job_missing():
    with (
        patch("services.cover_letters.is_available", return_value=True),
        patch("services.cover_letters.generate", side_effect=ValueError("Job ID 99 not found.")),
    ):
        r = client.post("/api/cover-letters/generate/99")
    assert r.status_code == 404


def test_generate_returns_409_on_runtime_error():
    with (
        patch("services.cover_letters.is_available", return_value=True),
        patch("services.cover_letters.generate", side_effect=RuntimeError("No user profile found.")),
    ):
        r = client.post("/api/cover-letters/generate/10")
    assert r.status_code == 409


def test_generate_success():
    with (
        patch("services.cover_letters.is_available", return_value=True),
        patch("services.cover_letters.generate", return_value=_letter()),
    ):
        r = client.post("/api/cover-letters/generate/10")
    assert r.status_code == 200
    data = r.json()
    assert data["id"] == 1
    assert data["approved"] == 0


# ── GET /api/cover-letters/{job_id} ──────────────────────────────────────────

def test_get_letter_not_found():
    with patch("services.cover_letters.get", return_value=None):
        r = client.get("/api/cover-letters/99")
    assert r.status_code == 404


def test_get_letter_success():
    with patch("services.cover_letters.get", return_value=_letter()):
        r = client.get("/api/cover-letters/10")
    assert r.status_code == 200
    assert r.json()["job_id"] == 10


# ── POST /api/cover-letters/{letter_id}/approve ───────────────────────────────

def test_approve_not_found():
    with patch("services.cover_letters.approve", return_value=False):
        r = client.post("/api/cover-letters/99/approve")
    assert r.status_code == 404


def test_approve_success():
    with patch("services.cover_letters.approve", return_value=True):
        r = client.post("/api/cover-letters/1/approve")
    assert r.status_code == 200
    assert r.json()["ok"] is True


# ── PATCH /api/cover-letters/{letter_id}/content ─────────────────────────────

def test_update_content_422_on_empty():
    with patch("services.cover_letters.update_content", side_effect=ValueError("cannot be empty")):
        r = client.patch("/api/cover-letters/1/content", json={"content": "   "})
    assert r.status_code == 422


def test_update_content_not_found():
    with (
        patch("services.cover_letters.update_content", return_value=False),
    ):
        r = client.patch("/api/cover-letters/99/content", json={"content": "Some text here."})
    assert r.status_code == 404


def test_update_content_success():
    updated = _letter(approved=0)
    updated["content"] = "Updated letter text."
    with (
        patch("services.cover_letters.update_content", return_value=True),
        patch("services.cover_letters.get_by_id", return_value=updated),
    ):
        r = client.patch("/api/cover-letters/1/content", json={"content": "Updated letter text."})
    assert r.status_code == 200
    assert r.json()["content"] == "Updated letter text."


# ── GET /api/cover-letters/{letter_id}/export ────────────────────────────────

def test_export_letter_not_approved():
    with patch("services.cover_letters.export_letter", side_effect=RuntimeError("not been approved")):
        r = client.get("/api/cover-letters/1/export")
    assert r.status_code == 409
    assert "approved" in r.json()["error"]["message"]
