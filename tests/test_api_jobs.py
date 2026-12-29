"""Smoke tests for /api/jobs routes."""
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)

_JOB = {
    "id": 1, "title": "Engineer", "company": "Acme", "location": "Vancouver, BC",
    "city": "Vancouver", "province": "BC", "source_board": "indeed",
    "trust_source": "commercial", "is_remote": 0, "salary_min": None,
    "salary_max": None, "salary_currency": None, "salary_interval": None,
    "scam_score": 0.1, "scam_flag": 0, "relevance_score": 0.8,
    "relevance_flag": 1, "is_active": 1, "is_bookmarked": 0, "applied": 0,
    "scraped_at": "2026-05-01T00:00:00+00:00", "posted_at": None, "url": "http://x.com",
    "description": "Python dev role.", "job_type": None, "country": "Canada",
    "description_len": 14, "scam_reason": None, "scam_layer": "rule",
    "relevance_reason": None, "search_keywords": "engineer", "search_location": "Vancouver",
    "job_id_external": None,
}

_STATS = {
    "total_jobs": 42,
    "boards": [{"source_board": "indeed", "n": 20}],
    "latest_scrape": "2026-05-01T00:00:00+00:00",
    "total_runs": 3,
    "scam_flagged": 2,
}


def test_health():
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_list_jobs_ok():
    page = {"items": [_JOB], "total": 1, "limit": 50, "offset": 0}
    with patch("services.jobs.list_jobs", return_value=page):
        resp = client.get("/api/jobs/")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 1
    assert data["items"][0]["id"] == 1


def test_list_jobs_empty():
    page = {"items": [], "total": 0, "limit": 50, "offset": 0}
    with patch("services.jobs.list_jobs", return_value=page):
        resp = client.get("/api/jobs/")
    assert resp.status_code == 200
    assert resp.json()["items"] == []


def test_get_stats_ok():
    with patch("services.jobs.get_stats", return_value=_STATS):
        resp = client.get("/api/jobs/stats")
    assert resp.status_code == 200
    assert resp.json()["total_jobs"] == 42


def test_get_job_ok():
    with patch("services.jobs.get_job", return_value=_JOB):
        resp = client.get("/api/jobs/1")
    assert resp.status_code == 200
    assert resp.json()["title"] == "Engineer"


def test_get_job_not_found():
    with patch("services.jobs.get_job", return_value=None):
        resp = client.get("/api/jobs/999")
    assert resp.status_code == 404


def test_hide_job_ok():
    with patch("services.jobs.hide_job", return_value=True):
        resp = client.post("/api/jobs/1/hide")
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


def test_hide_job_not_found():
    with patch("services.jobs.hide_job", return_value=False):
        resp = client.post("/api/jobs/999/hide")
    assert resp.status_code == 404


def test_save_job_ok():
    with patch("services.jobs.save_job", return_value=True):
        resp = client.post("/api/jobs/1/save")
    assert resp.status_code == 200


def test_save_job_not_found():
    with patch("services.jobs.save_job", return_value=False):
        resp = client.post("/api/jobs/999/save")
    assert resp.status_code == 404


def test_unsave_job_ok():
    with patch("services.jobs.unsave_job", return_value=True):
        resp = client.delete("/api/jobs/1/save")
    assert resp.status_code == 200
