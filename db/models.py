"""
db/models.py — SQLAlchemy 2.0 ORM models for all JobHunter AI tables.

JSON columns use the JsonText TypeDecorator so SQLite stores TEXT and
the ORM transparently marshals Python dicts/lists in/out.

Deprecated raw_jobs columns (is_bookmarked, viewed_at, applied) are NOT
defined here; they are dropped via Alembic migration 0002.
"""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy import (
    Column,
    Float,
    ForeignKey,
    Index,
    Integer,
    PrimaryKeyConstraint,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, relationship
from sqlalchemy.types import TypeDecorator


class JsonText(TypeDecorator):
    """Store a Python dict/list as a JSON TEXT column (SQLite-compatible)."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> str | None:
        return json.dumps(value) if value is not None else None

    def process_result_value(self, value: Any, dialect: Any) -> Any:
        return json.loads(value) if value is not None else None


class Base(DeclarativeBase):
    pass


class RawJob(Base):
    __tablename__ = "raw_jobs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(Text, nullable=False)
    company = Column(Text)
    location = Column(Text)
    city = Column(Text)
    province = Column(Text)
    country = Column(Text, default="Canada")
    job_type = Column(Text)
    is_remote = Column(Integer, default=0)
    salary_min = Column(Float)
    salary_max = Column(Float)
    salary_currency = Column(Text, default="CAD")
    salary_interval = Column(Text)
    description = Column(Text)
    description_len = Column(Integer)
    source_board = Column(Text, nullable=False)
    trust_source = Column(Text, default="commercial")
    url = Column(Text)
    job_id_external = Column(Text)
    posted_at = Column(Text)
    scraped_at = Column(Text, nullable=False)
    hash = Column(Text, nullable=False, unique=True)
    scam_score = Column(Float)
    scam_flag = Column(Integer)
    scam_reason = Column(Text)
    scam_layer = Column(Text)
    override_at = Column(Text)
    override_reason = Column(Text)
    prior_scam_score = Column(Float)
    prior_scam_flag = Column(Integer)
    prior_scam_layer = Column(Text)
    override_user_id = Column(Integer)
    relevance_score = Column(Float)
    relevance_flag = Column(Integer)
    relevance_reason = Column(Text)
    is_active = Column(Integer, default=1)
    search_keywords = Column(Text)
    search_location = Column(Text)

    sources = relationship("JobSource", back_populates="job", cascade="all, delete-orphan")

    __table_args__ = (
        Index("idx_jobs_hash", "hash"),
        Index("idx_jobs_scraped_at", "scraped_at"),
        Index("idx_jobs_source", "source_board"),
        Index("idx_jobs_scam_flag", "scam_flag"),
        Index("idx_jobs_company", "company"),
    )


class JobSource(Base):
    __tablename__ = "job_sources"

    id = Column(Integer, primary_key=True, autoincrement=True)
    job_id = Column(Integer, ForeignKey("raw_jobs.id", ondelete="CASCADE"), nullable=False)
    source_board = Column(Text, nullable=False)
    url = Column(Text)
    job_id_external = Column(Text)
    trust_source = Column(Text, default="commercial")
    salary_min = Column(Float)
    salary_max = Column(Float)
    salary_currency = Column(Text, default="CAD")
    salary_interval = Column(Text)
    scraped_at = Column(Text, nullable=False)

    job = relationship("RawJob", back_populates="sources")

    __table_args__ = (
        UniqueConstraint("job_id", "source_board"),
        Index("idx_job_sources_job", "job_id"),
        Index("idx_job_sources_board", "source_board"),
    )


class SearchProfile(Base):
    __tablename__ = "search_profiles"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, default=1)
    name = Column(Text, nullable=False)
    keywords = Column(Text, nullable=False)
    location = Column(Text, nullable=False)
    radius_km = Column(Integer, default=50)
    boards = Column(Text, nullable=False)  # raw JSON — callers manage json.dumps/loads
    results_per_board = Column(Integer, default=50)
    remote = Column(Integer, default=0)
    job_type = Column(Text)
    is_active = Column(Integer, default=1)
    created_at = Column(Text, nullable=False)
    last_run_at = Column(Text)

    __table_args__ = (
        Index("idx_search_profiles_user_name", "user_id", "name"),
    )


class ScrapeRun(Base):
    __tablename__ = "scrape_runs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    profile_name = Column(Text, nullable=False)
    started_at = Column(Text, nullable=False)
    finished_at = Column(Text)
    jobs_found = Column(Integer, default=0)
    jobs_new = Column(Integer, default=0)
    jobs_duplicate = Column(Integer, default=0)
    jobs_cross_board = Column(Integer, default=0)
    jobs_failed = Column(Integer, default=0)
    status = Column(Text, default="running")
    error_msg = Column(Text)
    user_id = Column(Integer)


class Resume(Base):
    __tablename__ = "resumes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, default=1)
    source_path = Column(Text, nullable=False)
    file_name = Column(Text, nullable=False)
    file_type = Column(Text, nullable=False)
    raw_text = Column(Text, nullable=False)
    word_count = Column(Integer, nullable=False)
    imported_at = Column(Text, nullable=False)
    is_active = Column(Integer, default=1)

    __table_args__ = (
        Index("idx_resumes_user_active", "user_id", "is_active"),
        Index("idx_resumes_active", "is_active"),
    )


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    email = Column(Text, unique=True)
    password_hash = Column(Text)
    display_name = Column(Text)
    avatar_url = Column(Text)
    role = Column(Text, default="user")
    is_active = Column(Integer, default=1)
    created_at = Column(Text, nullable=False)
    updated_at = Column(Text, nullable=False)
    last_login_at = Column(Text)


class UserIdentity(Base):
    __tablename__ = "user_identities"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    provider = Column(Text, nullable=False)
    provider_subject = Column(Text, nullable=False)
    email = Column(Text)
    email_verified = Column(Integer, default=0)
    created_at = Column(Text, nullable=False)
    last_login_at = Column(Text)

    __table_args__ = (
        UniqueConstraint("provider", "provider_subject"),
    )


class JobUserState(Base):
    __tablename__ = "job_user_state"

    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    job_id = Column(Integer, ForeignKey("raw_jobs.id"), nullable=False)
    is_bookmarked = Column(Integer, default=0)
    is_hidden = Column(Integer, default=0)
    viewed_at = Column(Text)
    notes = Column(Text)
    updated_at = Column(Text, nullable=False)

    __table_args__ = (
        PrimaryKeyConstraint("user_id", "job_id"),
        Index("idx_job_user_state_user", "user_id"),
    )


class PrivacySetting(Base):
    __tablename__ = "privacy_settings"

    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    retention_days = Column(Integer, default=365)
    generated_retention_days = Column(Integer, default=90)
    allow_training_data_use = Column(Integer, default=0)
    created_at = Column(Text, nullable=False)
    updated_at = Column(Text, nullable=False)


class UserSetting(Base):
    __tablename__ = "user_settings"

    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    key = Column(Text, nullable=False)
    value = Column(Text, nullable=False)  # raw JSON; callers manage marshalling
    updated_at = Column(Text, nullable=False)

    __table_args__ = (
        PrimaryKeyConstraint("user_id", "key"),
    )


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    event_type = Column(Text, nullable=False)
    entity_type = Column(Text)
    entity_id = Column(Text)
    summary = Column(Text)
    event_metadata = Column("metadata", Text)  # 'metadata' is reserved by SA; use event_metadata attr
    created_at = Column(Text, nullable=False)

    __table_args__ = (
        Index("idx_audit_events_user_created", "user_id", "created_at"),
    )


class MlTrainingEvent(Base):
    __tablename__ = "ml_training_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    job_id = Column(Integer, ForeignKey("raw_jobs.id"))
    event_type = Column(Text, nullable=False)
    label = Column(Text, nullable=False)
    weight = Column(Float, default=1.0)
    event_metadata = Column("metadata", Text)
    created_at = Column(Text, nullable=False)

    __table_args__ = (
        Index("idx_ml_training_events_user_created", "user_id", "created_at"),
        Index("idx_ml_training_events_job", "job_id"),
    )


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    token_hash = Column(Text, nullable=False, unique=True)
    expires_at = Column(Text, nullable=False)
    used_at = Column(Text)
    created_at = Column(Text, nullable=False)

    __table_args__ = (
        Index("idx_password_reset_user", "user_id", "expires_at"),
    )


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    jti = Column(Text, nullable=False, unique=True)
    created_at = Column(Text, nullable=False)
    expires_at = Column(Text, nullable=False)
    revoked_at = Column(Text)

    __table_args__ = (
        Index("idx_auth_sessions_user", "user_id", "expires_at", "revoked_at"),
    )


class UserProfile(Base):
    __tablename__ = "user_profiles"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, default=1)
    full_name = Column(Text)
    email = Column(Text)
    phone = Column(Text)
    city = Column(Text)
    province = Column(Text)
    linkedin_url = Column(Text)
    current_title = Column(Text)
    years_experience = Column(Integer)
    summary = Column(Text)
    preferred_titles = Column(JsonText)
    salary_min = Column(Float)
    salary_max = Column(Float)
    work_type = Column(Text)
    preferred_locations = Column(JsonText)
    skills = Column(JsonText)
    work_experience = Column(JsonText)
    education = Column(JsonText)
    certifications = Column(JsonText)
    resume_raw_text = Column(Text)
    resume_file_path = Column(Text)
    onboarding_complete = Column(Integer, default=0)
    created_at = Column(Text, nullable=False)
    updated_at = Column(Text, nullable=False)


class TailoredResume(Base):
    __tablename__ = "tailored_resumes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, default=1)
    job_id = Column(Integer, ForeignKey("raw_jobs.id"), nullable=False)
    created_at = Column(Text, nullable=False)
    changes_made = Column(JsonText)
    gap_report = Column(JsonText)
    has_unapproved = Column(Integer, default=0)
    exported_at = Column(Text)
    export_path = Column(Text)


class AppliedJob(Base):
    __tablename__ = "applied_jobs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, nullable=False)
    job_id = Column(Integer, ForeignKey("raw_jobs.id"), nullable=False)
    applied_at = Column(Text, nullable=False)
    status = Column(Text, default="applied")
    notes = Column(Text)
    follow_up_at = Column(Text)
    contact_person = Column(Text)
    application_url = Column(Text)
    portal_login_note = Column(Text)
    interview_date = Column(Text)
    next_action = Column(Text)
    follow_up_notes = Column(Text)
    rejection_reason = Column(Text)
    updated_at = Column(Text, nullable=False)
    tailored_resume_id = Column(Integer, ForeignKey("tailored_resumes.id"))
    cover_letter_id = Column(Integer, ForeignKey("cover_letters.id"))

    __table_args__ = (
        UniqueConstraint("user_id", "job_id"),
        Index("idx_applied_jobs_user_status", "user_id", "status"),
        Index("idx_applied_jobs_follow_up", "user_id", "follow_up_at"),
    )


class CoverLetter(Base):
    __tablename__ = "cover_letters"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, nullable=False)
    job_id = Column(Integer, ForeignKey("raw_jobs.id"), nullable=False)
    created_at = Column(Text, nullable=False)
    content = Column(Text, nullable=False)
    approved = Column(Integer, default=0)
    exported_at = Column(Text)
    export_path = Column(Text)

    __table_args__ = (
        Index("idx_cover_letters_user_job", "user_id", "job_id"),
    )


class GeneratedArtifact(Base):
    __tablename__ = "generated_artifacts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    artifact_type = Column(Text, nullable=False)
    source_table = Column(Text)
    source_id = Column(Integer)
    job_id = Column(Integer, ForeignKey("raw_jobs.id"))
    file_path = Column(Text, nullable=False, unique=True)
    file_name = Column(Text, nullable=False)
    mime_type = Column(Text)
    file_size = Column(Integer, default=0)
    created_at = Column(Text, nullable=False)
    downloaded_at = Column(Text)
    deleted_at = Column(Text)

    __table_args__ = (
        Index("idx_generated_artifacts_user", "user_id", "deleted_at"),
        Index("idx_generated_artifacts_source", "source_table", "source_id"),
    )


class CompanyNote(Base):
    __tablename__ = "company_notes"

    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    company_name = Column(Text, nullable=False)
    notes = Column(Text, nullable=False, default="")
    updated_at = Column(Text, nullable=False)

    __table_args__ = (
        PrimaryKeyConstraint("user_id", "company_name"),
    )
