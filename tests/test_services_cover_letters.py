"""Tests for services/cover_letters.py — all DB and API calls monkeypatched."""
import pytest
from unittest.mock import MagicMock, patch


# ── helpers ────────────────────────────────────────────────────────────────────

def _fake_letter(letter_id=1, job_id=10, approved=0):
    return {
        "id": letter_id,
        "user_id": 1,
        "job_id": job_id,
        "content": "Dear Hiring Manager…",
        "approved": approved,
        "created_at": "2024-01-01T00:00:00+00:00",
        "exported_at": None,
        "export_path": None,
    }


def _fake_job(job_id=10):
    return {
        "id": job_id,
        "title": "Software Engineer",
        "company": "Acme Corp",
        "description": "We need a great engineer to build reliable backend APIs, improve operations workflows, and collaborate with product teams.",
    }


def _fake_profile():
    return {
        "user_id": 1,
        "full_name": "Jane Doe",
        "current_title": "Software Engineer",
        "years_experience": 5,
        "summary": "Experienced engineer.",
        "skills": [{"skill": "Python"}, {"skill": "FastAPI"}],
        "work_experience": [{"title": "SE", "company": "Corp", "bullets": ["Built things", "Shipped features"]}],
        "education": [],
        "certifications": [],
    }


# ── is_available ───────────────────────────────────────────────────────────────

def test_is_available_true(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    from importlib import reload
    import services.cover_letters as m
    assert m.is_available() is True


def test_is_available_false(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    import services.cover_letters as m
    assert m.is_available() is False


# ── generate ──────────────────────────────────────────────────────────────────

def test_generate_raises_if_no_api_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    import services.cover_letters as m
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        m.generate(job_id=10)


def test_generate_raises_if_job_missing(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    with (
        patch("services.cover_letters.db_connection"),
        patch("services.cover_letters.get_job_by_id", return_value=None),
        patch("services.cover_letters.get_user_profile", return_value=_fake_profile()),
    ):
        import services.cover_letters as m
        with pytest.raises(ValueError, match="not found"):
            m.generate(job_id=99)


def test_generate_raises_if_no_profile(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    with (
        patch("services.cover_letters.db_connection"),
        patch("services.cover_letters.get_job_by_id", return_value=_fake_job()),
        patch("services.cover_letters.get_user_profile", return_value=None),
    ):
        import services.cover_letters as m
        with pytest.raises(RuntimeError, match="No user profile"):
            m.generate(job_id=10)


def test_generate_calls_claude_and_saves(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")

    fake_text = (
        "I am excited to apply for this software engineering role because it aligns with my backend API "
        "experience and collaborative product work. My profile includes Python development, reliable service "
        "delivery, and practical work with operations teams. I would bring that evidence-based experience to "
        "support Acme Corp with clear communication, maintainable systems, and careful execution."
    )
    fake_response = MagicMock()
    fake_response.content = [MagicMock(text=fake_text)]
    fake_client = MagicMock()
    fake_client.messages.create.return_value = fake_response

    conn_mock = MagicMock()
    cursor_mock = MagicMock()
    cursor_mock.lastrowid = 42
    conn_mock.execute.return_value = cursor_mock
    conn_mock.__enter__ = lambda s: conn_mock
    conn_mock.__exit__ = MagicMock(return_value=False)

    with (
        patch("services.cover_letters.db_connection", return_value=conn_mock),
        patch("services.cover_letters.get_job_by_id", return_value=_fake_job()),
        patch("services.cover_letters.get_user_profile", return_value=_fake_profile()),
        patch("anthropic.Anthropic", return_value=fake_client),
    ):
        import services.cover_letters as m
        result = m.generate(job_id=10)

    assert result["id"] == 42
    assert result["content"] == fake_text
    assert result["approved"] == 0


# ── get ───────────────────────────────────────────────────────────────────────

def test_get_returns_none_if_no_letter():
    conn_mock = MagicMock()
    conn_mock.execute.return_value.fetchone.return_value = None
    conn_mock.__enter__ = lambda s: conn_mock
    conn_mock.__exit__ = MagicMock(return_value=False)

    with patch("services.cover_letters.db_connection", return_value=conn_mock):
        import services.cover_letters as m
        assert m.get(job_id=99) is None


def test_get_returns_letter():
    import sqlite3
    row = sqlite3.Row
    letter = _fake_letter()
    conn_mock = MagicMock()
    conn_mock.execute.return_value.fetchone.return_value = letter
    conn_mock.__enter__ = lambda s: conn_mock
    conn_mock.__exit__ = MagicMock(return_value=False)

    with patch("services.cover_letters.db_connection", return_value=conn_mock):
        import services.cover_letters as m
        # Patch dict() call — fetchone already returns a dict
        result = m.get(job_id=10)
    assert result is not None


# ── approve ───────────────────────────────────────────────────────────────────

def test_approve_returns_true():
    conn_mock = MagicMock()
    conn_mock.execute.return_value.rowcount = 1
    conn_mock.__enter__ = lambda s: conn_mock
    conn_mock.__exit__ = MagicMock(return_value=False)

    with patch("services.cover_letters.db_connection", return_value=conn_mock):
        import services.cover_letters as m
        assert m.approve(letter_id=1) is True


def test_approve_returns_false_if_not_found():
    conn_mock = MagicMock()
    conn_mock.execute.return_value.rowcount = 0
    conn_mock.__enter__ = lambda s: conn_mock
    conn_mock.__exit__ = MagicMock(return_value=False)

    with patch("services.cover_letters.db_connection", return_value=conn_mock):
        import services.cover_letters as m
        assert m.approve(letter_id=999) is False


# ── update_content ────────────────────────────────────────────────────────────

def test_update_content_raises_on_empty():
    import services.cover_letters as m
    with pytest.raises(ValueError, match="cannot be empty"):
        m.update_content(letter_id=1, content="   ")


def test_update_content_returns_true():
    conn_mock = MagicMock()
    conn_mock.execute.return_value.rowcount = 1
    conn_mock.__enter__ = lambda s: conn_mock
    conn_mock.__exit__ = MagicMock(return_value=False)

    with patch("services.cover_letters.db_connection", return_value=conn_mock):
        import services.cover_letters as m
        assert m.update_content(letter_id=1, content="New content here.") is True


def test_archive_can_cleanup_outputs():
    conn_mock = MagicMock()
    conn_mock.__enter__ = lambda s: conn_mock
    conn_mock.__exit__ = MagicMock(return_value=False)

    with patch("services.cover_letters.db_connection", return_value=conn_mock), \
         patch("services.cover_letters.cl_repo.archive_cover_letter", return_value=True), \
         patch("services.cover_letters.cleanup_source_artifacts", return_value=1) as cleanup:
        import services.cover_letters as m
        assert m.archive(letter_id=9, user_id=7, cleanup_outputs=True) is True

    cleanup.assert_called_once_with(7, "cover_letters", 9)


def test_archive_defaults_to_keep_outputs():
    conn_mock = MagicMock()
    conn_mock.__enter__ = lambda s: conn_mock
    conn_mock.__exit__ = MagicMock(return_value=False)

    with patch("services.cover_letters.db_connection", return_value=conn_mock), \
         patch("services.cover_letters.cl_repo.archive_cover_letter", return_value=True), \
         patch("services.cover_letters.cleanup_source_artifacts", return_value=1) as cleanup:
        import services.cover_letters as m
        assert m.archive(letter_id=9, user_id=7) is True

    cleanup.assert_not_called()


# ── export_letter ─────────────────────────────────────────────────────────────

def test_export_letter_raises_if_not_found():
    with patch("services.cover_letters.get_by_id", return_value=None):
        import services.cover_letters as m
        with pytest.raises(RuntimeError, match="not found"):
            m.export_letter(letter_id=999)


def test_export_letter_raises_if_not_approved():
    letter = _fake_letter(approved=0)
    with patch("services.cover_letters.get_by_id", return_value=letter):
        import services.cover_letters as m
        with pytest.raises(RuntimeError, match="not been approved"):
            m.export_letter(letter_id=1)
