"""Tests for services/applications.py."""
from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest

import services.applications as svc


@pytest.fixture()
def mock_conn(monkeypatch):
    conn = MagicMock()

    @contextmanager
    def _fake_ctx():
        yield conn

    monkeypatch.setattr(svc, "db_connection", _fake_ctx)
    return conn


_APP = {"job_id": 1, "user_id": 1, "status": "applied", "applied_at": "2026-01-01T00:00:00+00:00"}


# ── apply ─────────────────────────────────────────────────────────────────────

def test_apply_delegates_to_mark_applied(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "mark_applied", lambda conn, job_id, user_id, notes: _APP)
    result = svc.apply(1)
    assert result["status"] == "applied"


def test_apply_passes_notes(mock_conn, monkeypatch):
    captured = {}
    def _fake(conn, job_id, user_id, notes):
        captured["notes"] = notes
        return _APP
    monkeypatch.setattr(svc, "mark_applied", _fake)
    svc.apply(1, notes="Applied via website")
    assert captured["notes"] == "Applied via website"


# ── update_status ─────────────────────────────────────────────────────────────

def test_update_status_delegates(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "tracking_update_status", lambda conn, job_id, user_id, status, notes: {"status": status})
    result = svc.update_status(1, "interviewing")
    assert result["status"] == "interviewing"


def test_update_status_invalid_raises(mock_conn, monkeypatch):
    def _raise(conn, job_id, user_id, status, notes):
        raise ValueError(f"Invalid status '{status}'.")
    monkeypatch.setattr(svc, "tracking_update_status", _raise)
    with pytest.raises(ValueError, match="Invalid status"):
        svc.update_status(1, "ghosted")


def test_update_details_delegates(mock_conn, monkeypatch):
    captured = {}

    def _fake(conn, job_id, user_id, **fields):
        captured.update(fields)
        return {**_APP, **fields}

    monkeypatch.setattr(svc, "tracking_update_details", _fake)
    result = svc.update_details(1, user_id=2, contact_person="Sam")

    assert result["contact_person"] == "Sam"
    assert captured == {"contact_person": "Sam"}


# ── set_follow_up_date ────────────────────────────────────────────────────────

def test_set_follow_up_date_delegates(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "set_follow_up", lambda conn, job_id, user_id, follow_up_date: {"follow_up_at": follow_up_date})
    result = svc.set_follow_up_date(1, "2026-06-01")
    assert result["follow_up_at"] == "2026-06-01"


# ── get_pipeline_summary ──────────────────────────────────────────────────────

def test_get_pipeline_summary_delegates(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "get_pipeline", lambda conn, user_id: [_APP])
    result = svc.get_pipeline_summary()
    assert len(result) == 1
    assert result[0]["status"] == "applied"


def test_set_attachments_delegates_after_validation(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "get_tailored_resume_by_id", lambda conn, rid, uid: {"id": rid, "job_id": 1})
    monkeypatch.setattr(svc, "get_cover_letter_by_id", lambda conn, cid, uid: {"id": cid, "job_id": 1})
    captured = {}

    def _fake(conn, job_id, user_id, tailored_resume_id, cover_letter_id):
        captured.update({
            "job_id": job_id,
            "user_id": user_id,
            "tailored_resume_id": tailored_resume_id,
            "cover_letter_id": cover_letter_id,
        })
        return True

    monkeypatch.setattr(svc, "db_set_attachments", _fake)
    assert svc.set_attachments(1, user_id=2, tailored_resume_id=10, cover_letter_id=20) is True
    assert captured == {
        "job_id": 1,
        "user_id": 2,
        "tailored_resume_id": 10,
        "cover_letter_id": 20,
    }


def test_set_attachments_rejects_wrong_tailored_resume(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "get_tailored_resume_by_id", lambda conn, rid, uid: None)
    with pytest.raises(ValueError, match="Tailored resume"):
        svc.set_attachments(1, user_id=2, tailored_resume_id=999)


# ── get_due_follow_up_list ────────────────────────────────────────────────────

def test_get_due_follow_ups_delegates(mock_conn, monkeypatch):
    due = [{**_APP, "follow_up_at": "2026-01-01"}]
    monkeypatch.setattr(svc, "get_due_follow_ups", lambda conn, user_id: due)
    result = svc.get_due_follow_up_list()
    assert result[0]["follow_up_at"] == "2026-01-01"


def test_get_due_follow_ups_empty(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "get_due_follow_ups", lambda conn, user_id: [])
    assert svc.get_due_follow_up_list() == []
