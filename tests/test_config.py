import ast
from pathlib import Path

import pytest
from pydantic import ValidationError

from config import Settings


ROOT = Path(__file__).resolve().parents[1]
SCAN_PATHS = ["api", "relevance", "resume", "scraper", "services", "scam", "main.py"]
ALLOWED_OS_ATTRS = {"getpid", "kill"}


def _base_env() -> dict[str, str]:
    return {"AUTH_SECRET_KEY": "test-secret-for-settings"}


def test_settings_fail_fast_when_required_secret_is_missing(monkeypatch):
    monkeypatch.delenv("AUTH_SECRET_KEY", raising=False)
    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None)

    assert "auth_secret_key" in str(exc.value)


def test_settings_validate_operator_controlled_values(monkeypatch):
    monkeypatch.setenv("AUTH_SECRET_KEY", _base_env()["AUTH_SECRET_KEY"])
    monkeypatch.setenv("CORS_ALLOW_ORIGINS", "https://one.example, https://two.example")
    monkeypatch.setenv("JOBHUNTER_TASK_QUEUE_MODE", "SQLITE")
    monkeypatch.setenv("AUTH_COOKIE_SAMESITE", "Strict")
    monkeypatch.setenv("CLAUDE_BATCH_DELAY_SECONDS", "0.25")
    monkeypatch.setenv("PRIVATE_OWNER_EMAIL", " Owner@Example.COM ")
    settings = Settings(
        _env_file=None,
    )

    assert settings.cors_allow_origins == "https://one.example,https://two.example"
    assert settings.jobhunter_task_queue_mode == "sqlite"
    assert settings.auth_cookie_samesite == "strict"
    assert settings.claude_batch_delay_seconds == 0.25
    assert settings.private_owner_email == "owner@example.com"


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("CORS_ALLOW_ORIGINS", ""),
        ("CORS_ALLOW_ORIGINS", "*"),
        ("CORS_ALLOW_ORIGINS", "https://app.example,*"),
        ("JOBHUNTER_TASK_QUEUE_MODE", "redis"),
        ("AUTH_COOKIE_SAMESITE", "sometimes"),
        ("AUTH_REGISTER_RATE_LIMIT", "0"),
        ("SMTP_PORT", "99999"),
        ("PRIVATE_OWNER_EMAIL", "not-an-email"),
    ],
)
def test_settings_reject_invalid_env_values(monkeypatch, key: str, value: str):
    monkeypatch.setenv("AUTH_SECRET_KEY", _base_env()["AUTH_SECRET_KEY"])
    monkeypatch.setenv(key, value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_runtime_modules_do_not_read_environment_directly():
    offenders: list[str] = []
    paths: list[Path] = []
    for scan_path in SCAN_PATHS:
        path = ROOT / scan_path
        if path.is_file():
            paths.append(path)
        else:
            paths.extend(path.rglob("*.py"))

    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                if node.value.id == "os" and node.attr not in ALLOWED_OS_ATTRS:
                    offenders.append(f"{path.relative_to(ROOT)}:{node.lineno} os.{node.attr}")
            if isinstance(node, ast.Name) and node.id == "load_dotenv":
                offenders.append(f"{path.relative_to(ROOT)}:{node.lineno} load_dotenv")

    assert offenders == []
