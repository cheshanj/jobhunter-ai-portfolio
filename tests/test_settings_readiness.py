"""Tests for get_api_status() deployment readiness logic."""
from unittest.mock import patch


def _status(**overrides):
    """Return get_api_status() with selected settings patched."""
    from config import Settings
    defaults = dict(
        auth_secret_key="a" * 32,
        auth_base_url="http://localhost:8000",
        auth_cookie_secure=False,
        cors_allow_origins="http://localhost:5173",
        public_deployment_enabled=False,
        private_owner_email=None,
        database_url="sqlite:///data/jobhunter.db",
        smtp_host=None,
        smtp_from=None,
        anthropic_api_key=None,
        claude_scam_model="claude-haiku-4-5-20251001",
        claude_resume_model="claude-sonnet-5",
        google_client_id=None, google_client_secret=None,
        apple_client_id=None, apple_client_secret=None,
        microsoft_client_id=None, microsoft_client_secret=None,
        linkedin_client_id=None, linkedin_client_secret=None,
    )
    defaults.update(overrides)
    fake = Settings.model_construct(**defaults)
    with patch("services.settings.app_settings", fake):
        from services.settings import get_api_status
        return get_api_status()


def test_localhost_base_url_flagged_when_public_deployment_enabled():
    result = _status(
        auth_base_url="http://localhost:8000",
        public_deployment_enabled=True,
    )
    assert any("localhost" in msg.lower() for msg in result["readiness"])
    assert result["auth_base_url_localhost_in_prod"] is True


def test_localhost_base_url_not_flagged_in_private_mode():
    result = _status(
        auth_base_url="http://localhost:8000",
        public_deployment_enabled=False,
    )
    assert not any(
        "localhost" in msg.lower() and "production" in msg.lower()
        for msg in result["readiness"]
    )
    assert result["auth_base_url_localhost_in_prod"] is False


def test_non_localhost_base_url_not_flagged():
    result = _status(
        auth_base_url="https://jobhunter.example.com",
        public_deployment_enabled=True,
    )
    assert not any(
        "localhost" in msg.lower() and "production" in msg.lower()
        for msg in result["readiness"]
    )
    assert result["auth_base_url_localhost_in_prod"] is False


def test_private_single_user_mode_can_be_deployment_ready_without_postgres():
    result = _status(
        auth_base_url="https://jobs.example.com",
        auth_cookie_secure=True,
        cors_allow_origins="https://jobs.example.com",
        private_owner_email="owner@example.com",
        smtp_host="smtp.example.com",
        smtp_from="owner@example.com",
        google_client_id="google-id",
        google_client_secret="google-secret",
    )

    assert result["deployment_mode"] == "private_single_user"
    assert result["private_owner_restricted"] is True
    assert result["ready_for_deployment"] is True
    assert result["ready_for_public"] is False
    assert result["postgres_supported"] is False
    assert result["readiness"] == []


def test_private_deployment_requires_owner_restriction():
    result = _status(private_owner_email=None)

    assert result["ready_for_deployment"] is False
    assert any("private_owner_email" in item.lower() for item in result["readiness"])


def test_wildcard_cors_is_a_readiness_blocker_for_credentialed_requests():
    result = _status(cors_allow_origins="*")

    assert result["cors_explicit"] is False
    assert any("wildcard origins" in msg.lower() for msg in result["readiness"])


def test_wildcard_cors_is_blocked_even_when_mixed_with_explicit_origins():
    result = _status(cors_allow_origins="https://jobhunter.example.com, *")

    assert result["cors_explicit"] is False
    assert result["ready_for_public"] is False


def test_oauth_callback_urls_use_stable_v1_prefix():
    result = _status(auth_base_url="https://jobhunter.example.com")

    assert result["oauth_callback_urls"]["google"] == (
        "https://jobhunter.example.com/api/v1/auth/google/callback"
    )


def test_google_oauth_is_required_but_other_providers_are_optional():
    result = _status(
        google_client_id="google-id",
        google_client_secret="google-secret",
        apple_client_id=None,
        apple_client_secret=None,
        microsoft_client_id=None,
        microsoft_client_secret=None,
        linkedin_client_id=None,
        linkedin_client_secret=None,
    )

    messages = " ".join(result["readiness"]).lower()
    assert "google oauth" not in messages
    assert "apple" not in messages
    assert "microsoft" not in messages
    assert "linkedin" not in messages


def test_postgres_url_does_not_claim_public_readiness_without_runtime_support():
    result = _status(
        auth_base_url="https://jobhunter.example.com",
        auth_cookie_secure=True,
        cors_allow_origins="https://jobhunter.example.com",
        public_deployment_enabled=True,
        database_url="postgresql://user:pass@example/db",
        smtp_host="smtp.example.com",
        smtp_from="reset@example.com",
        google_client_id="google-id",
        google_client_secret="google-secret",
    )

    assert any("runtime support is not implemented" in msg for msg in result["readiness"])
    assert result["postgres_configured"] is True
    assert result["postgres_supported"] is False
    assert result["ready_for_public"] is False


def test_public_deployment_without_postgres_url_reports_configuration_blocker():
    result = _status(
        auth_base_url="https://jobhunter.example.com",
        auth_cookie_secure=True,
        cors_allow_origins="https://jobhunter.example.com",
        public_deployment_enabled=True,
        smtp_host="smtp.example.com",
        smtp_from="reset@example.com",
        google_client_id="google-id",
        google_client_secret="google-secret",
    )

    assert any("configure postgresql" in msg.lower() for msg in result["readiness"])
    assert result["postgres_configured"] is False
    assert result["postgres_supported"] is False
    assert result["ready_for_public"] is False
