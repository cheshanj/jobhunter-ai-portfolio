"""Tests for services/scam.py."""
from unittest.mock import MagicMock, patch
from contextlib import contextmanager

import pytest

import services.scam as svc


@pytest.fixture()
def mock_conn(monkeypatch):
    conn = MagicMock()

    @contextmanager
    def _fake_ctx():
        yield conn

    monkeypatch.setattr(svc, "db_connection", _fake_ctx)
    return conn


# ── score_one_job ──────────────────────────────────────────────────────────────

def test_score_one_job_delegates(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "score_one", lambda conn, job_id, verbose, force_llm: {"scam_score": 0.2})
    result = svc.score_one_job(7)
    assert result["scam_score"] == 0.2


def test_score_one_job_force_llm(mock_conn, monkeypatch):
    captured = {}
    def _fake(conn, job_id, verbose, force_llm):
        captured["force_llm"] = force_llm
        return {"scam_score": 0.9}
    monkeypatch.setattr(svc, "score_one", _fake)
    svc.score_one_job(7, force_llm=True)
    assert captured["force_llm"] is True


# ── score_all ─────────────────────────────────────────────────────────────────

def test_score_all_returns_stats(mock_conn, monkeypatch):
    monkeypatch.setattr(
        svc,
        "score_all_unscored",
        lambda conn, batch_size, verbose, progress_callback: {
            "total": 5,
            "flagged": 1,
            "clean": 4,
            "failed": 0,
        },
    )
    result = svc.score_all()
    assert result["total"] == 5


# ── get_flagged ───────────────────────────────────────────────────────────────

def test_get_flagged_passes_flagged_true(mock_conn, monkeypatch):
    captured = {}
    def _fake(conn, flagged, limit, min_score, province, reason):
        captured["flagged"] = flagged
        return []
    monkeypatch.setattr(svc, "get_scam_list", _fake)
    svc.get_flagged()
    assert captured["flagged"] is True


def test_get_unscored_delegates(mock_conn, monkeypatch):
    captured = {}
    def _fake(conn, limit):
        captured["limit"] = limit
        return [{"id": 1, "scam_score": None}]
    monkeypatch.setattr(svc, "get_unscored_jobs", _fake)

    result = svc.get_unscored(limit=20)

    assert captured["limit"] == 20
    assert result[0]["scam_score"] is None


# ── stats ─────────────────────────────────────────────────────────────────────

def test_stats_delegates(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "get_scam_stats", lambda conn: {"total": 100})
    assert svc.stats()["total"] == 100


# ── explain ───────────────────────────────────────────────────────────────────

def test_explain_returns_stored_result(mock_conn):
    row = {"id": 1, "title": "Dev", "company": "Acme", "scam_score": 0.8, "scam_flag": 1, "scam_reason": "test", "scam_layer": "rule"}
    mock_conn.execute.return_value.fetchone.return_value = row
    result = svc.explain(1)
    assert result["scam_score"] == 0.8
    assert result["live"] is False


def test_explain_runs_pipeline_when_unscored(mock_conn, monkeypatch):
    row = {"id": 2, "title": "X", "company": "Y", "scam_score": None, "scam_flag": None, "scam_reason": None, "scam_layer": None}
    mock_conn.execute.return_value.fetchone.return_value = row
    monkeypatch.setattr(svc, "score_job", lambda job: {"scam_score": 0.3, "scam_flag": 0, "scam_reason": "ok", "scam_layer": "rule"})
    result = svc.explain(2)
    assert result["live"] is True
    assert result["scam_score"] == 0.3


def test_explain_returns_none_when_not_found(mock_conn):
    mock_conn.execute.return_value.fetchone.return_value = None
    assert svc.explain(999) is None


# ── override ──────────────────────────────────────────────────────────────────

def test_override_sets_layer_override(mock_conn, monkeypatch):
    prior = {"scam_score": 0.5, "scam_flag": 0, "scam_layer": "rule"}
    monkeypatch.setattr(svc, "override_scam_verdict", lambda conn, jid, flag, reason, uid, now: (True, prior))
    assert svc.override(1, flag=True, reason="Manual check") is True


def test_override_requires_reason():
    with pytest.raises(ValueError):
        svc.override(1, flag=True, reason="")


def test_override_returns_false_when_not_found(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "override_scam_verdict", lambda conn, jid, flag, reason, uid, now: (False, None))
    assert svc.override(999, flag=False, reason="test") is False


# ── queue_for_rescore ─────────────────────────────────────────────────────────

def test_queue_for_rescore_nulls_fields(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "reset_scam_fields", lambda conn, jid: True)
    assert svc.queue_for_rescore(5) is True


def test_queue_for_rescore_returns_false_when_not_found(mock_conn, monkeypatch):
    monkeypatch.setattr(svc, "reset_scam_fields", lambda conn, jid: False)
    assert svc.queue_for_rescore(999) is False
