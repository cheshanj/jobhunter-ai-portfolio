import logging
import sqlite3
from pathlib import Path

from db.init import _cleanup_stale_sqlite_batch_tables
from db.database import (
    _migrate,
    generated_artifact_stats,
    get_ops_dashboard,
    get_user_setting,
    list_generated_artifacts,
    list_generated_artifacts_for_source,
    mark_generated_artifacts_deleted,
    record_generated_artifact,
    update_user_setting,
    utc_now_iso,
)
from db.repositories.resume import delete_resume, get_active_resume, insert_resume, list_resumes


def _schema_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(Path("db/schema.sql").read_text(encoding="utf-8"))
    return conn


def test_migrate_detects_hash_unique_autoindex(caplog):
    conn = _schema_conn()
    try:
        with caplog.at_level(logging.WARNING):
            _migrate(conn)
    finally:
        conn.close()

    assert "raw_jobs.hash lacks a UNIQUE index" not in caplog.text


def test_migrate_removes_legacy_global_search_profile_name_unique():
    conn = _schema_conn()
    try:
        conn.execute("DROP TABLE search_profiles")
        conn.execute("""
            CREATE TABLE search_profiles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL DEFAULT 1,
                name TEXT UNIQUE NOT NULL,
                keywords TEXT NOT NULL,
                location TEXT NOT NULL,
                radius_km INTEGER DEFAULT 50,
                boards TEXT NOT NULL,
                results_per_board INTEGER DEFAULT 50,
                remote INTEGER DEFAULT 0,
                job_type TEXT DEFAULT NULL,
                is_active INTEGER DEFAULT 1,
                created_at TEXT NOT NULL,
                last_run_at TEXT DEFAULT NULL
            )
        """)
        conn.execute("""
            INSERT INTO search_profiles
                (user_id, name, keywords, location, boards, created_at)
            VALUES (2, 'HR', 'human resources', 'Vancouver, BC', '["indeed"]', ?)
        """, (utc_now_iso(),))
        conn.commit()

        _migrate(conn)

        conn.execute("""
            INSERT INTO search_profiles
                (user_id, name, keywords, location, boards, created_at)
            VALUES (1, 'HR', 'assistant', 'Abbotsford, BC', '["indeed"]', ?)
        """, (utc_now_iso(),))
        rows = conn.execute(
            "SELECT user_id, name FROM search_profiles WHERE name = 'HR' ORDER BY user_id"
        ).fetchall()

        assert [(row["user_id"], row["name"]) for row in rows] == [(1, "HR"), (2, "HR")]
    finally:
        conn.close()


def test_cleanup_stale_alembic_sqlite_batch_tables(tmp_path):
    db_path = tmp_path / "stale-batch.db"
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("CREATE TABLE raw_jobs (id INTEGER PRIMARY KEY)")
        conn.execute("CREATE TABLE _alembic_tmp_raw_jobs (id INTEGER PRIMARY KEY)")
        conn.commit()
    finally:
        conn.close()

    _cleanup_stale_sqlite_batch_tables(f"sqlite:///{db_path.as_posix()}")

    conn = sqlite3.connect(db_path)
    try:
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        }
    finally:
        conn.close()

    assert "raw_jobs" in tables
    assert "_alembic_tmp_raw_jobs" not in tables


def test_generated_artifact_metadata_lifecycle(tmp_path):
    conn = _schema_conn()
    try:
        now = utc_now_iso()
        conn.execute(
            "INSERT INTO users (id, created_at, updated_at) VALUES (1, ?, ?)",
            (now, now),
        )
        artifact_path = tmp_path / "resume.docx"
        artifact_path.write_text("generated", encoding="utf-8")

        artifact_id = record_generated_artifact(
            conn,
            user_id=1,
            artifact_type="resume_export",
            source_table="tailored_resumes",
            source_id=5,
            file_path=artifact_path,
            mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )

        active = list_generated_artifacts(conn, 1)
        assert active[0]["id"] == artifact_id
        assert active[0]["file_name"] == "resume.docx"
        assert active[0]["file_size"] == len("generated")

        mark_generated_artifacts_deleted(conn, [artifact_id])

        assert list_generated_artifacts(conn, 1) == []
        assert list_generated_artifacts(conn, 1, include_deleted=True)[0]["deleted_at"] is not None
    finally:
        conn.close()


def test_generated_artifacts_can_be_listed_by_source(tmp_path):
    conn = _schema_conn()
    try:
        now = utc_now_iso()
        conn.execute(
            "INSERT INTO users (id, created_at, updated_at) VALUES (1, ?, ?)",
            (now, now),
        )
        resume_path = tmp_path / "resume.docx"
        letter_path = tmp_path / "letter.docx"
        resume_path.write_text("resume", encoding="utf-8")
        letter_path.write_text("letter", encoding="utf-8")

        resume_id = record_generated_artifact(
            conn,
            user_id=1,
            artifact_type="resume_export",
            source_table="tailored_resumes",
            source_id=5,
            file_path=resume_path,
        )
        record_generated_artifact(
            conn,
            user_id=1,
            artifact_type="cover_letter",
            source_table="cover_letters",
            source_id=7,
            file_path=letter_path,
        )

        rows = list_generated_artifacts_for_source(conn, 1, "tailored_resumes", 5)

        assert [row["id"] for row in rows] == [resume_id]
        assert rows[0]["file_name"] == "resume.docx"
    finally:
        conn.close()


def test_generated_artifact_stats_group_by_type(tmp_path):
    conn = _schema_conn()
    try:
        now = utc_now_iso()
        conn.execute("INSERT INTO users (id, created_at, updated_at) VALUES (1, ?, ?)", (now, now))
        resume_path = tmp_path / "resume.docx"
        letter_path = tmp_path / "letter.docx"
        resume_path.write_text("resume", encoding="utf-8")
        letter_path.write_text("letter", encoding="utf-8")

        record_generated_artifact(conn, user_id=1, artifact_type="resume_export", file_path=resume_path)
        record_generated_artifact(conn, user_id=1, artifact_type="cover_letter", file_path=letter_path)

        stats = {row["artifact_type"]: row for row in generated_artifact_stats(conn, 1)}
        assert stats["resume_export"]["count"] == 1
        assert stats["cover_letter"]["bytes"] == len("letter")
    finally:
        conn.close()


def test_delete_active_resume_promotes_newest_remaining():
    conn = _schema_conn()
    try:
        now = utc_now_iso()
        conn.execute("INSERT INTO users (id, created_at, updated_at) VALUES (1, ?, ?)", (now, now))
        first_id = insert_resume(conn, {
            "source_path": "old.pdf",
            "file_name": "old.pdf",
            "file_type": "pdf",
            "raw_text": "old",
            "word_count": 1,
            "imported_at": "2026-01-01T00:00:00+00:00",
        }, user_id=1)
        second_id = insert_resume(conn, {
            "source_path": "new.pdf",
            "file_name": "new.pdf",
            "file_type": "pdf",
            "raw_text": "new",
            "word_count": 1,
            "imported_at": "2026-01-02T00:00:00+00:00",
        }, user_id=1)

        result = delete_resume(conn, second_id, user_id=1)

        assert result == {"deleted": True, "next_active_id": first_id}
        assert get_active_resume(conn, 1)["id"] == first_id
        assert [row["id"] for row in list_resumes(conn, 1)] == [first_id]
    finally:
        conn.close()


def test_delete_only_resume_leaves_no_active_resume():
    conn = _schema_conn()
    try:
        now = utc_now_iso()
        conn.execute("INSERT INTO users (id, created_at, updated_at) VALUES (1, ?, ?)", (now, now))
        resume_id = insert_resume(conn, {
            "source_path": "only.pdf",
            "file_name": "only.pdf",
            "file_type": "pdf",
            "raw_text": "only",
            "word_count": 1,
            "imported_at": "2026-01-01T00:00:00+00:00",
        }, user_id=1)

        result = delete_resume(conn, resume_id, user_id=1)

        assert result == {"deleted": True, "next_active_id": None}
        assert get_active_resume(conn, 1) is None
        assert list_resumes(conn, 1) == []
    finally:
        conn.close()


def test_user_settings_json_roundtrip():
    conn = _schema_conn()
    try:
        now = utc_now_iso()
        conn.execute("INSERT INTO users (id, created_at, updated_at) VALUES (1, ?, ?)", (now, now))

        assert get_user_setting(conn, 1, "settings_preferences", {"export_default_format": "docx"}) == {"export_default_format": "docx"}
        update_user_setting(conn, 1, "settings_preferences", {"export_default_format": "pdf"})

        assert get_user_setting(conn, 1, "settings_preferences", {"export_default_format": "docx"})["export_default_format"] == "pdf"
    finally:
        conn.close()


def test_ops_dashboard_collects_scrape_and_failure_rows():
    conn = _schema_conn()
    try:
        now = utc_now_iso()
        conn.execute("INSERT INTO users (id, created_at, updated_at) VALUES (1, ?, ?)", (now, now))
        conn.execute(
            """INSERT INTO scrape_runs
               (profile_name, started_at, finished_at, jobs_found, jobs_new, jobs_failed, status, error_msg, user_id)
               VALUES ('morning', ?, ?, 8, 3, 1, 'failed', 'shape changed', 1)""",
            (now, now),
        )
        conn.execute(
            """INSERT INTO raw_jobs
               (title, company, location, source_board, scraped_at, hash, scam_score, scam_layer)
               VALUES ('Bad score', 'Acme', 'Vancouver', 'indeed', ?, 'ops-hash', -1, 'error')""",
            (now,),
        )
        conn.commit()

        data = get_ops_dashboard(conn)

        assert data["scrape_runs"][0]["profile_name"] == "morning"
        assert data["failed_runs"][0]["error_msg"] == "shape changed"
        assert data["llm_failures"][0]["title"] == "Bad score"
        assert data["result_trends"][0]["jobs_found"] == 8
    finally:
        conn.close()
