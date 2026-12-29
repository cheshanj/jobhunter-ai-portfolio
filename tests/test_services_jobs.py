"""Tests for services/jobs.py."""
from unittest.mock import MagicMock, patch

import pytest

import services.jobs as svc


@pytest.fixture()
def mock_conn(monkeypatch):
    """Patch db_connection to yield a mock connection."""
    conn = MagicMock()
    from contextlib import contextmanager

    @contextmanager
    def _fake_ctx():
        yield conn

    monkeypatch.setattr(svc, "db_connection", _fake_ctx)
    return conn


# ── list_jobs ─────────────────────────────────────────────────────────────────

def test_list_jobs_calls_get_recent(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "get_recent_jobs", lambda conn, **kw: ([{"id": 1, "scam_flag": 0}], 1))
    result = svc.list_jobs(limit=10)
    assert result["items"] == [{"id": 1, "scam_flag": 0}]
    assert result["total"] == 1


def test_list_jobs_filters_flagged(mock_conn, monkeypatch):
    jobs = [{"id": 1, "scam_flag": 0}, {"id": 2, "scam_flag": 1}]
    monkeypatch.setattr(svc, "get_recent_jobs", lambda conn, **kw: (jobs, 2))
    result = svc.list_jobs(include_flagged=False)
    assert all(j["scam_flag"] == 0 for j in result["items"])
    assert len(result["items"]) == 1


def test_list_jobs_relevant_only_passes_filter(mock_conn, monkeypatch):
    captured = {}

    def _fake(conn, **kw):
        captured.update(kw)
        return [], 0

    monkeypatch.setattr(svc, "get_recent_jobs", _fake)
    svc.list_jobs(relevant_only=True)
    assert captured["relevance_filter"] == "relevant"


def test_list_jobs_passes_rich_filters(mock_conn, monkeypatch):
    captured = {}

    def _fake(conn, **kw):
        captured.update(kw)
        return [], 0

    monkeypatch.setattr(svc, "get_recent_jobs", _fake)
    svc.list_jobs(
        company="Acme",
        date_from="2026-01-01",
        date_to="2026-02-01",
        salary_min=50000,
        salary_max=100000,
        location_query="Mission, BC",
        radius_km=25,
        location_lat=49.132,
        location_lng=-122.302,
        remote_state="hybrid",
        applied_state="not_applied",
        review_queue="ready_to_apply",
        sort="salary",
        sort_dir="asc",
    )
    assert captured["company"] == "Acme"
    assert captured["location_query"] == "Mission, BC"
    assert captured["radius_km"] == 25
    assert captured["location_lat"] == 49.132
    assert captured["location_lng"] == -122.302
    assert captured["remote_state"] == "hybrid"
    assert captured["applied_state"] == "not_applied"
    assert captured["review_queue"] == "ready_to_apply"
    assert captured["sort"] == "salary"
    assert captured["sort_dir"] == "asc"


# ── get_job ───────────────────────────────────────────────────────────────────

def test_get_job_returns_dict(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "get_job_by_id", lambda conn, job_id, user_id=None: {"id": job_id, "sources": []})
    assert svc.get_job(42) == {"id": 42, "sources": []}


def test_get_job_returns_none_when_missing(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "get_job_by_id", lambda conn, job_id, user_id=None: None)
    assert svc.get_job(99) is None


# ── get_stats ─────────────────────────────────────────────────────────────────

def test_get_stats_converts_rows(mock_conn, monkeypatch):
    board_row = MagicMock()
    board_row.__iter__ = MagicMock(return_value=iter([("indeed", 5)]))
    board_row.keys = MagicMock(return_value=["source_board", "n"])

    fake_stats = {"total_jobs": 10, "boards": [board_row], "latest_scrape": "2026-01-01", "total_runs": 2, "scam_flagged": 1}
    monkeypatch.setattr(svc, "get_db_stats", lambda conn, user_id=None: fake_stats)
    result = svc.get_stats()
    assert result["total_jobs"] == 10
    assert isinstance(result["boards"], list)


# ── hide_job ──────────────────────────────────────────────────────────────────

def test_hide_job_sets_user_hidden_state(mock_conn, monkeypatch):
    captured = {}
    def _fake(conn, user_id, job_id, **kw):
        captured.update({"user_id": user_id, "job_id": job_id, **kw})
        return True
    monkeypatch.setattr(svc, "upsert_job_user_state", _fake)
    assert svc.hide_job(5) is True
    assert captured == {"user_id": 1, "job_id": 5, "is_hidden": 1}


def test_hide_job_returns_false_when_not_found(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "upsert_job_user_state", lambda *a, **kw: False)
    assert svc.hide_job(999) is False


# ── save_job / unsave_job ──────────────────────────────────────────────────────

def test_save_job_sets_bookmarked(mock_conn, monkeypatch):
    captured = {}
    def _fake(conn, user_id, job_id, **kw):
        captured.update({"user_id": user_id, "job_id": job_id, **kw})
        return True
    monkeypatch.setattr(svc, "upsert_job_user_state", _fake)
    assert svc.save_job(3) is True
    assert captured == {"user_id": 1, "job_id": 3, "is_bookmarked": 1}


def test_unsave_job_clears_bookmarked(mock_conn, monkeypatch):
    captured = {}
    def _fake(conn, user_id, job_id, **kw):
        captured.update({"user_id": user_id, "job_id": job_id, **kw})
        return True
    monkeypatch.setattr(svc, "upsert_job_user_state", _fake)
    assert svc.unsave_job(3) is True
    assert captured == {"user_id": 1, "job_id": 3, "is_bookmarked": 0}


def test_save_job_returns_false_when_not_found(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "upsert_job_user_state", lambda *a, **kw: False)
    assert svc.save_job(404) is False


def test_bulk_save_updates_each_job(mock_conn, monkeypatch):
    calls = []

    def _fake(conn, user_id, job_id, **kw):
        calls.append((user_id, job_id, kw))
        return True

    monkeypatch.setattr(svc, "upsert_job_user_state", _fake)
    result = svc.bulk_update_jobs([3, 4], "save", user_id=9)

    assert result == {"ok": True, "updated": 2, "failed": []}
    assert calls == [(9, 3, {"is_bookmarked": 1}), (9, 4, {"is_bookmarked": 1})]


def test_bulk_rejects_invalid_action():
    with pytest.raises(ValueError):
        svc.bulk_update_jobs([1], "archive")
