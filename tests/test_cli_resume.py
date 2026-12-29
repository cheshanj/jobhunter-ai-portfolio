import os
import time

from click.testing import CliRunner

import main
from main import cli


def test_resume_upload_alias_is_registered():
    """Ensure resume upload remains a supported alias for resume import."""
    result = CliRunner().invoke(cli, ["resume", "upload", "--help"])

    assert result.exit_code == 0
    assert "alias for 'resume import'" in result.output


def test_resume_import_command_is_registered():
    """Ensure the documented `resume import` command still exists."""
    result = CliRunner().invoke(cli, ["resume", "import", "--help"])

    assert result.exit_code == 0
    assert "PATH" in result.output


def test_resume_import_rejects_unsupported_extension(tmp_path, monkeypatch):
    """A disallowed extension is rejected before any copy/scan happens."""
    monkeypatch.setattr(main, "init_db", lambda: None)
    bad = tmp_path / "resume.exe"
    bad.write_bytes(b"MZ")

    result = CliRunner().invoke(cli, ["resume", "import", str(bad)])

    assert result.exit_code == 1
    assert "Unsupported file type" in result.output


def test_resume_import_accepts_file_older_than_retention(tmp_path, monkeypatch):
    """Regression: a source resume older than the retention window must still import.

    The stored copy must not be pruned before it is parsed (mtime-based prune bug).
    """
    monkeypatch.setattr(main, "init_db", lambda: None)
    monkeypatch.setattr(main, "utc_now_iso", lambda: "2026-07-19T00:00:00+00:00")

    captured = {}
    stored = {}

    def fake_insert_resume(conn, parsed, user_id):
        captured["parsed"] = parsed
        captured["user_id"] = user_id
        stored["path"] = parsed.get("stored_path")
        return 1

    monkeypatch.setattr(main, "insert_resume", fake_insert_resume)
    cleanup_users = []
    monkeypatch.setattr(
        "services.settings.apply_retention_cleanup",
        lambda user_id: cleanup_users.append(user_id) or {
            "resumes": 0, "artifacts": 0, "files": 0, "uploads": 0,
        },
    )

    class _Conn:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(main, "db_connection", lambda: _Conn())
    monkeypatch.setattr(main, "get_current_user_id", lambda: 1)

    src = tmp_path / "old_resume.txt"
    src.write_text("Jane Doe\nPython SQL FastAPI engineer building platforms.\n")
    old = time.time() - 60 * 86400  # 60 days ago, well past 30-day retention
    os.utime(src, (old, old))

    try:
        result = CliRunner().invoke(cli, ["resume", "import", str(src)])

        assert result.exit_code == 0, result.output
        assert "OK Resume imported" in result.output
        # Original filename is preserved for display, not the timestamped internal name.
        assert captured["parsed"]["file_name"] == "old_resume.txt"
        assert captured["user_id"] == 1
        assert cleanup_users == [1]
        # Rich can wrap the retention note after a long upload path.
        assert "Privacy settings" in " ".join(result.output.split())
    finally:
        # Clean up the stored copy created under the real uploads/ tree.
        if stored.get("path"):
            import pathlib

            pathlib.Path(stored["path"]).unlink(missing_ok=True)


def test_resume_import_removes_stored_copy_on_parse_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "__file__", str(tmp_path / "main.py"))
    monkeypatch.setattr(main, "init_db", lambda: None)
    monkeypatch.setattr(main, "get_current_user_id", lambda: 7)
    monkeypatch.setattr(main, "_scan_stored_copy", lambda _path: None)
    monkeypatch.setattr(
        "resume.parser.parse_resume", lambda _path: (_ for _ in ()).throw(ValueError("bad parse"))
    )
    src = tmp_path / "resume.txt"
    src.write_text("valid text input")

    result = CliRunner().invoke(cli, ["resume", "import", str(src)])

    assert result.exit_code == 1
    assert "Resume import failed" in result.output
    assert list((tmp_path / "uploads" / "7").glob("*")) == []


def test_resume_import_removes_stored_copy_on_db_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "__file__", str(tmp_path / "main.py"))
    monkeypatch.setattr(main, "init_db", lambda: None)
    monkeypatch.setattr(main, "get_current_user_id", lambda: 7)
    monkeypatch.setattr(main, "_scan_stored_copy", lambda _path: None)
    monkeypatch.setattr(
        "resume.parser.parse_resume",
        lambda _path: {
            "file_name": "resume.txt",
            "file_type": "txt",
            "raw_text": "valid text",
            "word_count": 2,
            "source_path": "ignored",
        },
    )

    class _Conn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(main, "db_connection", lambda: _Conn())
    captured = {}

    def fail_insert(_conn, parsed, user_id):
        captured["user_id"] = user_id
        captured["stored_path"] = parsed["stored_path"]
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(main, "insert_resume", fail_insert)
    src = tmp_path / "resume.txt"
    src.write_text("valid text input")

    result = CliRunner().invoke(cli, ["resume", "import", str(src)])

    assert result.exit_code == 1
    assert captured["user_id"] == 7
    assert not os.path.exists(captured["stored_path"])
