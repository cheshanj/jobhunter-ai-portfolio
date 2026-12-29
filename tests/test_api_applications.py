"""Smoke tests for /api/applications routes."""
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)

_APP = {
    "job_id": 1, "user_id": 1, "status": "applied",
    "applied_at": "2026-05-01T00:00:00+00:00",
    "follow_up_at": None, "notes": None,
    "updated_at": "2026-05-01T00:00:00+00:00",
    "title": "Engineer", "company": "Acme",
}


def test_get_pipeline_ok():
    with patch("services.applications.get_pipeline_summary", return_value=[_APP]):
        resp = client.get("/api/applications/")
    assert resp.status_code == 200
    assert resp.json()[0]["status"] == "applied"


def test_get_pipeline_empty():
    with patch("services.applications.get_pipeline_summary", return_value=[]):
        resp = client.get("/api/applications/")
    assert resp.status_code == 200
    assert resp.json() == []


def test_get_due_follow_ups_ok():
    due = [{**_APP, "follow_up_at": "2026-01-01"}]
    with patch("services.applications.get_due_follow_up_list", return_value=due):
        resp = client.get("/api/applications/follow-ups")
    assert resp.status_code == 200
    assert resp.json()[0]["follow_up_at"] == "2026-01-01"


def test_apply_ok():
    with patch("services.applications.apply", return_value=_APP):
        resp = client.post("/api/applications/1/apply", json={"notes": "Applied online"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "applied"


def test_apply_no_notes():
    with patch("services.applications.apply", return_value=_APP):
        resp = client.post("/api/applications/1/apply", json={})
    assert resp.status_code == 200


def test_update_status_ok():
    updated = {**_APP, "status": "interviewing"}
    with patch("services.applications.update_status", return_value=updated):
        resp = client.patch("/api/applications/1/status", json={"status": "interviewing"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "interviewing"


def test_update_status_invalid():
    with patch("services.applications.update_status", side_effect=ValueError("Invalid status 'ghosted'.")):
        resp = client.patch("/api/applications/1/status", json={"status": "ghosted"})
    assert resp.status_code == 422


def test_update_application_details_ok():
    updated = {**_APP, "contact_person": "Sam", "next_action": "Follow up"}
    with patch("services.applications.update_details", return_value=updated):
        resp = client.patch(
            "/api/applications/1",
            json={"contact_person": "Sam", "next_action": "Follow up"},
        )
    assert resp.status_code == 200
    assert resp.json()["contact_person"] == "Sam"


def test_set_follow_up_ok():
    with patch("services.applications.set_follow_up_date", return_value={"follow_up_at": "2026-06-01"}):
        resp = client.put("/api/applications/1/follow-up", json={"follow_up_date": "2026-06-01"})
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


def test_set_attachments_ok():
    with patch("services.applications.set_attachments", return_value=True):
        resp = client.patch(
            "/api/applications/1/attachments",
            json={"tailored_resume_id": 10, "cover_letter_id": 20},
        )
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


def test_set_attachments_wrong_job_rejected():
    with patch("services.applications.set_attachments", side_effect=ValueError("wrong job")):
        resp = client.patch(
            "/api/applications/1/attachments",
            json={"tailored_resume_id": 999},
        )
    assert resp.status_code == 422
