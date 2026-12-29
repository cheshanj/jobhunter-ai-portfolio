import sqlite3
from pathlib import Path

from scam import pipeline


def _job(**overrides):
    job = {
        "id": 1,
        "title": "Customer Support Specialist",
        "company": "Example Co",
        "location": "Vancouver, BC",
        "description": " ".join(["Help customers solve product questions."] * 20),
        "description_len": 100,
        "salary_min": None,
        "salary_max": None,
        "salary_interval": "yearly",
        "source_board": "indeed",
        "scraped_at": "2026-05-22T00:00:00+00:00",
        "hash": "hash-1",
    }
    job.update(overrides)
    return job


def _memory_db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(Path("db/schema.sql").read_text())
    return conn


def _insert_job(conn, job):
    conn.execute(
        """INSERT INTO raw_jobs (
            title, company, location, description, description_len,
            source_board, scraped_at, hash
        ) VALUES (
            :title, :company, :location, :description, :description_len,
            :source_board, :scraped_at, :hash
        )""",
        job,
    )
    conn.commit()


def test_score_job_returns_rule_result_without_ml_when_rules_flag(monkeypatch):
    monkeypatch.setattr(
        pipeline,
        "rule_score",
        lambda job: {
            "score": 0.7,
            "flag": True,
            "reasons": ["No company name provided", "Description suspiciously short"],
            "layer": "rule",
        },
    )
    monkeypatch.setattr(pipeline, "ml_available", lambda: (_ for _ in ()).throw(AssertionError))

    result = pipeline.score_job(_job())

    assert result == {
        "scam_score": 0.7,
        "scam_flag": 1,
        "scam_reason": "No company name provided | Description suspiciously short",
        "scam_layer": "rule",
    }


def test_score_job_uses_llm_for_borderline_rule_and_ml_scores(monkeypatch):
    monkeypatch.setattr(
        pipeline,
        "rule_score",
        lambda job: {
            "score": 0.4,
            "flag": False,
            "reasons": ["No company name provided"],
            "layer": "rule",
        },
    )
    monkeypatch.setattr(pipeline, "ml_available", lambda: True)
    monkeypatch.setattr(pipeline, "ml_score", lambda job: {"score": 0.5, "flag": False, "layer": "ml"})
    monkeypatch.setattr(pipeline, "llm_available", lambda: True)
    monkeypatch.setattr(
        pipeline,
        "llm_score",
        lambda job: {
            "score": 0.8,
            "flag": True,
            "reason": "Upfront payment requested.",
            "signals": ["Requests payment before hiring"],
            "layer": "llm",
        },
    )

    result = pipeline.score_job(_job())

    assert result == {
        "scam_score": 0.8,
        "scam_flag": 1,
        "scam_reason": (
            "No company name provided | Upfront payment requested. | "
            "Requests payment before hiring"
        ),
        "scam_layer": "llm",
    }


def test_score_job_blends_rule_and_ml_when_ml_does_not_flag_or_need_llm(monkeypatch):
    monkeypatch.setattr(
        pipeline,
        "rule_score",
        lambda job: {"score": 0.2, "flag": False, "reasons": ["High salary"], "layer": "rule"},
    )
    monkeypatch.setattr(pipeline, "ml_available", lambda: True)
    monkeypatch.setattr(pipeline, "ml_score", lambda job: {"score": 0.5, "flag": False, "layer": "ml"})
    monkeypatch.setattr(pipeline, "llm_available", lambda: True)
    monkeypatch.setattr(pipeline, "llm_score", lambda job: (_ for _ in ()).throw(AssertionError))

    result = pipeline.score_job(_job())

    assert result == {
        "scam_score": 0.38,
        "scam_flag": 0,
        "scam_reason": "High salary",
        "scam_layer": "ml",
    }


def test_force_llm_score_job_bypasses_rule_and_ml_thresholds(monkeypatch):
    monkeypatch.setattr(
        pipeline,
        "rule_score",
        lambda job: {
            "score": 0.8,
            "flag": True,
            "reasons": ["No company name provided"],
            "layer": "rule",
        },
    )
    monkeypatch.setattr(pipeline, "ml_score", lambda job: (_ for _ in ()).throw(AssertionError))
    monkeypatch.setattr(pipeline, "llm_available", lambda: True)
    monkeypatch.setattr(
        pipeline,
        "llm_score",
        lambda job: {
            "score": 0.2,
            "flag": False,
            "reason": "Legitimate employer details found.",
            "signals": ["Consistent job description"],
            "layer": "llm",
        },
    )

    result = pipeline.force_llm_score_job(_job())

    assert result == {
        "scam_score": 0.2,
        "scam_flag": 0,
        "scam_reason": (
            "No company name provided | Legitimate employer details found. | "
            "Consistent job description"
        ),
        "scam_layer": "llm",
    }


def test_force_llm_score_job_returns_none_when_llm_unavailable(monkeypatch):
    monkeypatch.setattr(pipeline, "llm_available", lambda: False)
    monkeypatch.setattr(pipeline, "llm_score", lambda job: (_ for _ in ()).throw(AssertionError))

    assert pipeline.force_llm_score_job(_job()) is None


def test_score_one_force_llm_persists_llm_result(monkeypatch):
    conn = _memory_db()
    _insert_job(conn, _job())
    monkeypatch.setattr(
        pipeline,
        "force_llm_score_job",
        lambda job: {
            "scam_score": 0.65,
            "scam_flag": 1,
            "scam_reason": "LLM confirmed suspicious payment language.",
            "scam_layer": "llm",
        },
    )

    result = pipeline.score_one(conn, 1, verbose=False, force_llm=True)
    row = conn.execute("SELECT scam_score, scam_flag, scam_reason, scam_layer FROM raw_jobs WHERE id = 1").fetchone()

    assert result["scam_layer"] == "llm"
    assert row["scam_score"] == 0.65
    assert row["scam_flag"] == 1
    assert row["scam_reason"] == "LLM confirmed suspicious payment language."
    assert row["scam_layer"] == "llm"


def test_score_all_unscored_processes_more_than_one_batch(monkeypatch):
    conn = _memory_db()
    for i in range(150):
        _insert_job(conn, _job(id=i + 1, title=f"Job {i}", hash=f"hash-{i}"))

    monkeypatch.setattr(
        pipeline,
        "score_job",
        lambda job: {
            "scam_score": 0.1,
            "scam_flag": 0,
            "scam_reason": None,
            "scam_layer": "rule",
        },
    )

    stats = pipeline.score_all_unscored(conn, batch_size=100, verbose=False)
    remaining = conn.execute("SELECT COUNT(*) FROM raw_jobs WHERE scam_score IS NULL").fetchone()[0]

    assert stats == {"total": 150, "flagged": 0, "clean": 150, "failed": 0}
    assert remaining == 0


def test_score_all_unscored_reports_countable_progress(monkeypatch):
    conn = _memory_db()
    for i in range(3):
        _insert_job(conn, _job(id=i + 1, title=f"Job {i}", hash=f"hash-progress-{i}"))

    monkeypatch.setattr(
        pipeline,
        "score_job",
        lambda job: {
            "scam_score": 0.1,
            "scam_flag": 0,
            "scam_reason": None,
            "scam_layer": "rule",
        },
    )
    updates = []

    pipeline.score_all_unscored(
        conn,
        batch_size=2,
        verbose=False,
        progress_callback=lambda current, total: updates.append((current, total)),
    )

    assert updates == [(0, 3), (1, 3), (2, 3), (3, 3)]


def test_score_all_unscored_commits_before_progress_callback_writes(monkeypatch, tmp_path):
    db_path = tmp_path / "score-progress.db"
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(Path("db/schema.sql").read_text())
    _insert_job(conn, _job(id=1, title="Progress Lock", hash="hash-progress-lock"))
    conn.execute(
        """INSERT INTO background_tasks (
            id, user_id, kind, label, status, payload, created_at, message
        ) VALUES (
            'task-1', 1, 'score', 'score-all', 'running', '{}',
            '2026-06-02T00:00:00+00:00', 'Running'
        )"""
    )
    conn.commit()

    monkeypatch.setattr(
        pipeline,
        "score_job",
        lambda job: {
            "scam_score": 0.1,
            "scam_flag": 0,
            "scam_reason": None,
            "scam_layer": "rule",
        },
    )

    def progress(current, total):
        with sqlite3.connect(db_path, timeout=1) as progress_conn:
            progress_conn.execute(
                "UPDATE background_tasks SET progress_current = ?, progress_total = ? WHERE id = 'task-1'",
                (current, total),
            )

    stats = pipeline.score_all_unscored(conn, batch_size=1, verbose=False, progress_callback=progress)

    assert stats == {"total": 1, "flagged": 0, "clean": 1, "failed": 0}
    task = conn.execute(
        "SELECT progress_current, progress_total FROM background_tasks WHERE id = 'task-1'"
    ).fetchone()
    assert dict(task) == {"progress_current": 1, "progress_total": 1}
