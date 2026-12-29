from pathlib import Path

from fastapi import HTTPException

from api.downloads import _is_safe_download_path, safe_file_response
from api.main import _cors_origins


def test_cors_uses_explicit_allowlist_when_env_is_set(monkeypatch):
    monkeypatch.setenv("CORS_ALLOW_ORIGINS", "https://example.com")

    assert _cors_origins() == ["https://example.com"]


def test_safe_download_path_must_stay_inside_allowed_root(tmp_path: Path):
    root = tmp_path / "outputs"
    outside = tmp_path / "private"
    root.mkdir()
    outside.mkdir()

    assert _is_safe_download_path(root / "resume.docx", (root,))
    assert not _is_safe_download_path(outside / "resume.docx", (root,))


def test_safe_file_response_rejects_outside_allowed_roots(tmp_path: Path):
    outside_file = tmp_path / "secret.env"
    outside_file.write_text("ANTHROPIC_API_KEY=test", encoding="utf-8")

    try:
        safe_file_response(outside_file)
    except HTTPException as exc:
        assert exc.status_code == 404
    else:
        raise AssertionError("safe_file_response accepted a file outside outputs/")
