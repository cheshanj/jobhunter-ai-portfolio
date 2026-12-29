"""CLI tests for deployment readiness checks."""
from click.testing import CliRunner

from main import cli


def _fake_status(ready: bool = False, *, private: bool = False):
    return {
        "auth_secret_strong": True,
        "auth_base_url_set": True,
        "auth_base_url_localhost_in_prod": False,
        "auth_cookie_secure": True,
        "cors_explicit": True,
        "oauth_providers": {
            "google": True,
            "apple": False,
            "microsoft": False,
            "linkedin": False,
        },
        "smtp_configured": True,
        "postgres_configured": True,
        "postgres_supported": ready,
        "deployment_public_disabled": private,
        "deployment_mode": "private_single_user" if private else "public_multi_user",
        "private_owner_restricted": private,
        "oauth_callback_urls": {
            "google": "https://jobhunter.example.com/api/v1/auth/google/callback",
        },
        "readiness": [] if ready else [
            "PostgreSQL DATABASE_URL is configured, but PostgreSQL runtime support is not implemented yet."
        ],
        "ready_for_public": ready,
        "ready_for_deployment": ready,
    }


def test_deploy_readiness_prints_google_callback(monkeypatch):
    from services import settings as settings_service

    monkeypatch.setattr(settings_service, "get_api_status", lambda: _fake_status())
    result = CliRunner().invoke(cli, ["deploy", "readiness"])

    assert result.exit_code == 0
    assert "Google callback" in result.output
    assert "/api/v1/auth/google/callback" in result.output
    assert "PostgreSQL runtime support" in result.output
    assert "BLOCKED" in result.output
    assert "implemented yet" in result.output
    assert "Readiness blockers" in result.output


def test_deploy_readiness_json_output(monkeypatch):
    from services import settings as settings_service

    monkeypatch.setattr(settings_service, "get_api_status", lambda: _fake_status(ready=True))
    result = CliRunner().invoke(cli, ["deploy", "readiness", "--json-output"])

    assert result.exit_code == 0
    assert '"ready_for_public": true' in result.output


def test_deploy_readiness_strict_fails_when_blocked(monkeypatch):
    from services import settings as settings_service

    monkeypatch.setattr(settings_service, "get_api_status", lambda: _fake_status())
    result = CliRunner().invoke(cli, ["deploy", "readiness", "--strict"])

    assert result.exit_code != 0
    assert "PostgreSQL runtime support" in result.output
    assert "BLOCKED" in result.output
    assert "implemented yet" in result.output
    assert "Deployment readiness blockers remain" in result.output


def test_deploy_readiness_strict_passes_for_private_single_user(monkeypatch):
    from services import settings as settings_service

    monkeypatch.setattr(
        settings_service,
        "get_api_status",
        lambda: _fake_status(ready=True, private=True),
    )
    result = CliRunner().invoke(cli, ["deploy", "readiness", "--strict"])

    assert result.exit_code == 0
    assert "Ready for private single-user deployment" in result.output


def test_google_oauth_check_passes_without_smtp_or_public_readiness(monkeypatch):
    from services import settings as settings_service

    monkeypatch.setattr(settings_service, "get_api_status", lambda: _fake_status())
    result = CliRunner().invoke(cli, ["deploy", "google-oauth", "--strict"])

    assert result.exit_code == 0
    assert "Google OAuth is ready" in result.output
    assert "/api/v1/auth/google/callback" in result.output


def test_google_oauth_check_json_output(monkeypatch):
    from services import settings as settings_service

    monkeypatch.setattr(settings_service, "get_api_status", lambda: _fake_status())
    result = CliRunner().invoke(cli, ["deploy", "google-oauth", "--json-output"])

    assert result.exit_code == 0
    assert '"ready": true' in result.output
    assert '"mode": "local"' in result.output


def test_google_oauth_check_strict_fails_without_google(monkeypatch):
    from services import settings as settings_service

    status = _fake_status()
    status["oauth_providers"]["google"] = False
    monkeypatch.setattr(settings_service, "get_api_status", lambda: status)
    result = CliRunner().invoke(cli, ["deploy", "google-oauth", "--strict"])

    assert result.exit_code != 0
    assert "Google OAuth readiness blockers remain" in result.output
