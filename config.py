"""
config.py — Centralised application configuration via Pydantic BaseSettings.

All modules should import `settings` from here instead of calling os.getenv directly.
Raises ValidationError at startup if any required variable (auth_secret_key) is missing.
"""
from __future__ import annotations

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # REQUIRED — no default; ValidationError on startup if not set
    auth_secret_key: str = Field(min_length=1)

    database_url: str = "sqlite:///./data/jobhunter.db"

    # How long a SQLite connection waits for a competing writer before raising
    # "database is locked". Long-running background work (scrape, score-all)
    # holds write transactions for minutes, so API writes must wait, not fail.
    database_busy_timeout_ms: int = Field(default=30000, ge=1000, le=300000)

    # Which account the CLI acts as. Defaults to the single-user shim (user 1).
    # On a shared/multi-user DB the CLI refuses to run unless this is set to an
    # explicit account, so imports can't silently land in user 1's data.
    cli_user_id: int = Field(default=1, ge=1)

    auth_cookie_name: str = "jobhunter_session"
    auth_session_seconds: int = Field(default=60 * 60 * 24 * 14, gt=0)
    auth_cookie_secure: bool = False
    auth_cookie_samesite: str = "lax"
    auth_base_url: str = "http://localhost:8000"
    auth_expose_reset_token: bool = False
    auth_success_redirect: str = "/"
    auth_rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)
    auth_register_rate_limit: int = Field(default=20, ge=1, le=10000)
    auth_login_rate_limit: int = Field(default=30, ge=1, le=10000)
    auth_password_reset_rate_limit: int = Field(default=10, ge=1, le=10000)
    auth_rate_limit_max_keys: int = Field(default=10000, ge=100, le=1000000)
    auth_sensitive_reauth_seconds: int = Field(default=300, ge=30, le=3600)
    # When set, only this account may register, sign in, or establish an OAuth
    # session. Private external deployments should always set this value.
    private_owner_email: str | None = None
    admin_emails: str = ""
    cors_allow_origins: str = "http://localhost:5173"
    public_deployment_enabled: bool = False

    anthropic_api_key: str | None = None
    claude_scam_model: str = "claude-haiku-4-5-20251001"
    claude_resume_model: str = "claude-sonnet-5"
    claude_max_requests_per_minute: int = Field(default=4, gt=0, le=120)
    claude_max_output_tokens: int = Field(default=300, ge=50, le=4000)
    claude_batch_delay_seconds: float = Field(default=15, ge=0)

    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None
    smtp_use_tls: bool = True

    google_client_id: str | None = None
    google_client_secret: str | None = None
    apple_client_id: str | None = None
    apple_client_secret: str | None = None
    microsoft_client_id: str | None = None
    microsoft_client_secret: str | None = None
    linkedin_client_id: str | None = None
    linkedin_client_secret: str | None = None

    api_llm_rate_limit: int = Field(default=10, gt=0, le=1000)
    api_llm_rate_window_seconds: int = Field(default=60, gt=0)

    jobhunter_task_queue_mode: str = "thread"
    jobhunter_tasks_inline: bool = False

    scam_model_path: str = "models/scam_model.onnx"
    scam_vectorizer_path: str = "models/scam_vectorizer.pkl"
    scam_vectorizer_json_path: str = "models/scam_vectorizer.json"
    scam_metadata_path: str = "models/scam_model_metadata.json"
    scam_hashes_path: str = "models/scam_model_hashes.json"
    scam_hard_flag_threshold: float = 0.6
    scam_suspicious_threshold: float = 0.3
    scam_ml_flag_threshold: float = 0.7
    scam_salary_unrealistic_threshold: float = 200000

    craigslist_proxy_url: str = ""
    craigslist_flaresolverr_url: str = ""
    craigslist_flaresolverr_timeout_ms: int = Field(default=60000, ge=1000, le=300000)
    scraper_inter_board_delay: int = Field(default=3, ge=0, le=300)
    glassdoor_max_location_attempts: int = Field(default=2, ge=1, le=5)

    resume_max_upload_bytes: int = Field(
        default=10 * 1024 * 1024, ge=1024, le=100 * 1024 * 1024
    )

    resume_tailor_max_tokens: int = Field(default=2048, ge=256, le=4000)
    resume_tailor_min_job_words: int = Field(default=8, ge=1)
    resume_tailor_max_job_words: int = Field(default=450, ge=50, le=4000)
    resume_tailor_max_bullets: int = Field(default=30, ge=1, le=100)
    resume_tailor_max_bullet_chars: int = Field(default=500, ge=50, le=2000)

    cover_letter_max_tokens: int = Field(default=1024, ge=256, le=4000)
    cover_letter_max_job_description_words: int = Field(default=350, ge=50, le=4000)
    cover_letter_max_profile_bullets: int = Field(default=6, ge=1, le=50)
    semantic_match_max_words: int = Field(default=2500, ge=100, le=20000)

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        case_sensitive=False,
    )

    @field_validator("auth_cookie_samesite")
    @classmethod
    def validate_samesite(cls, value: str) -> str:
        normalized = value.lower()
        if normalized not in {"lax", "strict", "none"}:
            raise ValueError("AUTH_COOKIE_SAMESITE must be one of: lax, strict, none.")
        return normalized

    @model_validator(mode="after")
    def validate_cookie_security(self) -> "Settings":
        if self.auth_cookie_samesite == "none" and not self.auth_cookie_secure:
            raise ValueError("AUTH_COOKIE_SAMESITE=None requires AUTH_COOKIE_SECURE=true.")
        return self

    @field_validator("cors_allow_origins")
    @classmethod
    def validate_cors_origins(cls, value: str) -> str:
        origins = [item.strip() for item in value.split(",") if item.strip()]
        if not origins:
            raise ValueError("CORS_ALLOW_ORIGINS must contain at least one origin.")
        if "*" in origins:
            raise ValueError(
                "CORS_ALLOW_ORIGINS cannot contain '*' because authenticated requests use credentials."
            )
        return ",".join(origins)

    @field_validator("private_owner_email")
    @classmethod
    def validate_private_owner_email(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        normalized = value.strip().lower()
        if "@" not in normalized or "." not in normalized.rsplit("@", 1)[-1]:
            raise ValueError("PRIVATE_OWNER_EMAIL must be a valid email address.")
        return normalized

    @field_validator("jobhunter_task_queue_mode")
    @classmethod
    def validate_task_queue_mode(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"thread", "sqlite", "inline"}:
            raise ValueError("JOBHUNTER_TASK_QUEUE_MODE must be thread, sqlite, or inline.")
        return normalized


def get_settings() -> Settings:
    """Return a freshly loaded settings object for env-aware call sites."""
    return Settings()


def reload_settings() -> Settings:
    """Rebuild the module-level settings object after environment changes."""
    global settings
    settings = get_settings()
    return settings


settings = get_settings()
