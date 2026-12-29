"""Smoke tests for /api/scam routes."""
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)

_SCAM_JOB = {
    "id": 5, "title": "Easy Money", "company": None, "location": None,
    "source_board": "craigslist", "scam_score": 0.92, "scam_flag": 1,
    "scam_layer": "rule", "scam_reason": "No company name",
}

_STATS = {"total": 100, "scored": 80, "flagged": 10, "by_layer": [{"scam_layer": "rule", "n": 50}]}

_EXPLAIN = {
    "job_id": 5, "title": "Easy Money", "company": None,
    "scam_score": 0.92, "scam_flag": 1, "scam_reason": "No company name",
    "scam_layer": "rule", "live": False,
}


def test_scam_stats_ok():
    with patch("services.scam.stats", return_value=_STATS):
        resp = client.get("/api/scam/stats")
    assert resp.status_code == 200
    assert resp.json()["flagged"] == 10


def test_get_flagged_ok():
    with patch("services.scam.get_flagged", return_value=[_SCAM_JOB]):
        resp = client.get("/api/scam/flagged")
    assert resp.status_code == 200
    assert resp.json()[0]["scam_flag"] == 1


def test_get_all_scored_ok():
    with patch("services.scam.get_all_scored", return_value=[_SCAM_JOB]):
        resp = client.get("/api/scam/scored")
    assert resp.status_code == 200


def test_get_unscored_ok():
    with patch("services.scam.get_unscored", return_value=[{**_SCAM_JOB, "scam_score": None, "scam_flag": None, "scam_layer": None, "scam_reason": None}]):
        resp = client.get("/api/scam/unscored")
    assert resp.status_code == 200
    assert resp.json()[0]["scam_score"] is None


def test_score_all_ok():
    with patch("services.scam.score_all", return_value={"total": 5, "flagged": 1, "clean": 4, "failed": 0}):
        resp = client.post("/api/scam/score-all")
    assert resp.status_code == 200
    assert resp.json()["total"] == 5


def test_score_all_background_queues_for_authenticated_user():
    task = {
        "id": "score-7",
        "kind": "score",
        "label": "score-all",
        "status": "queued",
        "result": None,
        "error": None,
        "created_at": "2026-05-28T00:00:00Z",
        "started_at": None,
        "finished_at": None,
        "message": None,
        "attempts": 0,
        "worker_id": None,
    }
    with patch("api.routers.scam.submit_task", return_value=task):
        resp = client.post("/api/scam/score-all?background=true")
    assert resp.status_code == 200
    assert resp.json()["status"] == "queued"


def test_score_one_ok():
    with patch("services.scam.score_one_job", return_value={"scam_score": 0.9, "scam_flag": 1, "scam_reason": "x", "scam_layer": "rule"}):
        resp = client.post("/api/scam/5/score")
    assert resp.status_code == 200
    assert resp.json()["scam_score"] == 0.9


def test_score_one_not_found():
    with patch("services.scam.score_one_job", return_value=None):
        resp = client.post("/api/scam/999/score")
    assert resp.status_code == 404


def test_explain_ok():
    with patch("services.scam.explain", return_value=_EXPLAIN):
        resp = client.get("/api/scam/5/explain")
    assert resp.status_code == 200
    assert resp.json()["live"] is False


def test_explain_not_found():
    with patch("services.scam.explain", return_value=None):
        resp = client.get("/api/scam/999/explain")
    assert resp.status_code == 404


def test_override_ok():
    with patch("services.scam.override", return_value=True):
        resp = client.post("/api/scam/5/override", json={"flag": True, "reason": "Manual check"})
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


def test_override_empty_reason():
    with patch("services.scam.override", side_effect=ValueError("reason required")):
        resp = client.post("/api/scam/5/override", json={"flag": True, "reason": ""})
    assert resp.status_code == 422


def test_override_not_found():
    with patch("services.scam.override", return_value=False):
        resp = client.post("/api/scam/999/override", json={"flag": False, "reason": "looks fine"})
    assert resp.status_code == 404


def test_queue_for_rescore_ok():
    with patch("services.scam.queue_for_rescore", return_value=True):
        resp = client.post("/api/scam/5/queue")
    assert resp.status_code == 200


def test_queue_for_rescore_not_found():
    with patch("services.scam.queue_for_rescore", return_value=False):
        resp = client.post("/api/scam/999/queue")
    assert resp.status_code == 404
