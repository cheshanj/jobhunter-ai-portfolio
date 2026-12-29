"""
api/models.py — Pydantic response models for all API endpoints.
"""
from __future__ import annotations

from typing import Any, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

from candidate_profile.fields import normalize_certifications, normalize_skills


class _Base(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="ignore")


# ── Jobs ──────────────────────────────────────────────────────────────────────

class JobSummary(_Base):
    id: int
    title: Optional[str] = None
    company: Optional[str] = None
    location: Optional[str] = None
    city: Optional[str] = None
    province: Optional[str] = None
    source_board: Optional[str] = None
    trust_source: Optional[str] = None
    is_remote: Optional[int] = None
    salary_min: Optional[float] = None
    salary_max: Optional[float] = None
    salary_currency: Optional[str] = None
    salary_interval: Optional[str] = None
    scam_score: Optional[float] = None
    scam_flag: Optional[int] = None
    relevance_score: Optional[float] = None
    relevance_flag: Optional[int] = None
    is_active: Optional[int] = None
    is_bookmarked: Optional[int] = None
    is_hidden: Optional[int] = None
    viewed_at: Optional[str] = None
    applied: Optional[int] = None
    scraped_at: Optional[str] = None
    posted_at: Optional[str] = None
    url: Optional[str] = None


class JobSource(_Base):
    source_board: str
    url: Optional[str] = None
    job_id_external: Optional[str] = None
    salary_min: Optional[float] = None
    salary_max: Optional[float] = None
    salary_currency: Optional[str] = None
    salary_interval: Optional[str] = None
    trust_source: Optional[str] = None
    scraped_at: Optional[str] = None


class JobDetail(JobSummary):
    description: Optional[str] = None
    job_type: Optional[str] = None
    country: Optional[str] = None
    description_len: Optional[int] = None
    scam_reason: Optional[str] = None
    scam_layer: Optional[str] = None
    override_at: Optional[str] = None
    override_user_id: Optional[int] = None
    prior_scam_score: Optional[float] = None
    prior_scam_flag: Optional[int] = None
    prior_scam_layer: Optional[str] = None
    relevance_reason: Optional[str] = None
    search_keywords: Optional[str] = None
    search_location: Optional[str] = None
    job_id_external: Optional[str] = None
    notes: Optional[str] = None
    sources: list[JobSource] = Field(default_factory=list)


class BoardCount(_Base):
    source_board: str
    n: int


class JobStats(_Base):
    total_jobs: int
    boards: list[BoardCount] = Field(default_factory=list)
    latest_scrape: Optional[str] = None
    total_runs: int
    scam_flagged: int
    new_jobs_today: int = 0
    saved_jobs: int = 0


class JobPage(_Base):
    items: list[JobSummary] = Field(default_factory=list)
    total: int
    limit: int
    offset: int


class QueueCounts(_Base):
    new: int = 0
    good_fit: int = 0
    needs_scam_review: int = 0
    ready_to_apply: int = 0


class ActionResult(_Base):
    ok: bool


class BulkJobActionRequest(_Base):
    job_ids: list[int]
    action: str


class BulkJobActionResult(_Base):
    ok: bool
    updated: int
    failed: list[int] = Field(default_factory=list)


class JobPurgeRequest(_Base):
    """Delete stale jobs. `older_than_days=None` clears the whole catalogue."""
    older_than_days: Optional[int] = Field(default=None, ge=0)
    keep_tracked: bool = True


class JobPurgeResult(_Base):
    deleted: int
    skipped_tracked: int
    remaining: int


class TaskRecord(_Base):
    id: str
    kind: str
    label: Optional[str] = None
    status: str
    created_at: str
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    message: Optional[str] = None
    result: Optional[Any] = None
    error: Optional[str] = None
    attempts: int = 0
    worker_id: Optional[str] = None
    progress_current: Optional[int] = None
    progress_total: Optional[int] = None


# ── Scam ──────────────────────────────────────────────────────────────────────

class ScamResult(_Base):
    scam_score: Optional[float] = None
    scam_flag: Optional[int] = None
    scam_reason: Optional[str] = None
    scam_layer: Optional[str] = None


class ScamBatchResult(_Base):
    total: int
    flagged: int
    clean: int
    failed: int


class AuditEvent(_Base):
    id: int
    user_id: Optional[int] = None
    event_type: str
    entity_type: Optional[str] = None
    entity_id: Optional[str] = None
    summary: Optional[str] = None
    metadata: Optional[str] = None
    created_at: str


class ScamSelectedRequest(_Base):
    job_ids: list[int]
    force_llm: bool = False
    confirm: Optional[str] = None


class LayerCount(_Base):
    scam_layer: str
    n: int


class ScamStats(_Base):
    total: int
    scored: int
    flagged: int
    by_layer: list[LayerCount] = Field(default_factory=list)


class ExplainResult(_Base):
    job_id: int
    title: Optional[str] = None
    company: Optional[str] = None
    scam_score: Optional[float] = None
    scam_flag: Optional[int] = None
    scam_reason: Optional[str] = None
    scam_layer: Optional[str] = None
    override_at: Optional[str] = None
    override_user_id: Optional[int] = None
    override_reviewer: Optional[str] = None
    prior_scam_score: Optional[float] = None
    prior_scam_flag: Optional[int] = None
    prior_scam_layer: Optional[str] = None
    live: bool = False


class OverrideRequest(_Base):
    flag: bool
    reason: str


class ScamJobSummary(_Base):
    id: int
    title: Optional[str] = None
    company: Optional[str] = None
    location: Optional[str] = None
    source_board: Optional[str] = None
    scam_score: Optional[float] = None
    scam_flag: Optional[int] = None
    scam_layer: Optional[str] = None
    scam_reason: Optional[str] = None
    override_at: Optional[str] = None
    override_user_id: Optional[int] = None
    override_reviewer: Optional[str] = None
    prior_scam_score: Optional[float] = None
    prior_scam_flag: Optional[int] = None
    prior_scam_layer: Optional[str] = None


# ── Resume ────────────────────────────────────────────────────────────────────

class GapResult(_Base):
    coverage: Optional[float] = None
    match_score: Optional[float] = None
    semantic_score: Optional[float] = None
    semantic_layer: Optional[str] = None
    phrase_coverage: Optional[float] = None
    fit_score: Optional[float] = None
    score_components: dict[str, float] = Field(default_factory=dict)
    matched: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
    matched_phrases: list[str] = Field(default_factory=list)
    missing_phrases: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)


class TailorDraft(_Base):
    coverage: Optional[float] = None
    summary: Optional[str] = None
    strengths: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    bullet_suggestions: list[str] = Field(default_factory=list)
    verify_before_using: list[str] = Field(default_factory=list)
    missing_keywords: list[str] = Field(default_factory=list)


class ResumeRecord(_Base):
    id: int
    file_name: Optional[str] = None
    file_type: Optional[str] = None
    word_count: Optional[int] = None
    imported_at: Optional[str] = None
    is_active: Optional[int] = None


class ProfileSkill(_Base):
    """One skill in canonical shape. See candidate_profile/fields.py."""
    skill: str
    years: Optional[int] = None
    level: Optional[str] = None


class ProfileCertification(_Base):
    """One certification in canonical shape. See candidate_profile/fields.py."""
    name: str
    issuer: Optional[str] = None
    year: Optional[str] = None
    credential_id: Optional[str] = None


class UserProfile(_Base):
    user_id: int
    full_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    phone_country_code: Optional[str] = "+1"
    city: Optional[str] = None
    province: Optional[str] = None
    country: Optional[str] = "Canada"
    postal_code: Optional[str] = None
    linkedin_url: Optional[str] = None
    current_title: Optional[str] = None
    years_experience: Optional[Any] = None
    summary: Optional[str] = None
    skills: list[ProfileSkill] = Field(default_factory=list)
    work_experience: list[Any] = Field(default_factory=list)
    education: list[Any] = Field(default_factory=list)
    certifications: list[ProfileCertification] = Field(default_factory=list)
    preferred_titles: list[Any] = Field(default_factory=list)
    preferred_locations: list[Any] = Field(default_factory=list)
    salary_min: Optional[float] = None
    salary_max: Optional[float] = None
    work_type: Optional[str] = None
    onboarding_complete: Optional[int] = None

    # Hand-edited imports and legacy rows use plain strings or a `name` key, so
    # both sections are coerced to the canonical shape before validation.
    @field_validator("skills", mode="before")
    @classmethod
    def _coerce_skills(cls, value: Any) -> Any:
        return normalize_skills(value) if isinstance(value, list) else value

    @field_validator("certifications", mode="before")
    @classmethod
    def _coerce_certifications(cls, value: Any) -> Any:
        return normalize_certifications(value) if isinstance(value, list) else value


class ProfileValidationSection(_Base):
    id: str
    label: str
    score: float
    complete: bool
    counts_toward_score: bool = True
    missing: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ProfileValidationResult(_Base):
    score: float
    complete: bool
    sections: list[ProfileValidationSection] = Field(default_factory=list)
    missing_required: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    next_actions: list[str] = Field(default_factory=list)


class ProfileExportResult(_Base):
    schema_version: int
    exported_at: str
    profile: UserProfile
    validation: ProfileValidationResult


class ProfileImportRequest(_Base):
    profile: UserProfile


class ResumeImportResult(_Base):
    resume: ResumeRecord
    profile: Optional[UserProfile] = None
    profile_updated: bool = False
    profile_suggestions: Optional[UserProfile] = None
    profile_fields: list[str] = Field(default_factory=list)


class ResumeDiffLine(_Base):
    kind: str
    text: str


class ResumeDiffResult(_Base):
    left: ResumeRecord
    right: ResumeRecord
    summary: dict[str, int]
    truncated: bool = False
    lines: list[ResumeDiffLine] = Field(default_factory=list)


class TailorResult(_Base):
    job_id: int
    has_unapproved: bool
    changes: list[Any] = Field(default_factory=list)


class BulletChange(_Base):
    original: str
    rewritten: str
    change_type: str
    reasoning: Optional[str] = None
    status: Optional[str] = None


class TailoredBulletsResult(_Base):
    id: int
    job_id: int
    user_id: int
    has_unapproved: bool
    changes: list[BulletChange] = Field(default_factory=list)
    created_at: Optional[str] = None


class TailoredResumePreview(_Base):
    id: int
    job_id: int
    user_id: int
    created_at: Optional[str] = None
    has_unapproved: Optional[int] = None
    exported_at: Optional[str] = None
    export_path: Optional[str] = None
    archived_at: Optional[str] = None
    changes: list[BulletChange] = Field(default_factory=list)


class BulletUpdateRequest(_Base):
    status: str
    edited_text: Optional[str] = None


class CoverLetter(_Base):
    id: int
    job_id: int
    user_id: int
    content: str
    approved: int
    created_at: Optional[str] = None
    exported_at: Optional[str] = None
    export_path: Optional[str] = None


class CoverLetterContentRequest(_Base):
    content: str


# ── Applications ──────────────────────────────────────────────────────────────

class TailoredResumeSummary(_Base):
    id: int
    job_id: int
    user_id: int
    created_at: Optional[str] = None
    has_unapproved: Optional[int] = None
    exported_at: Optional[str] = None
    export_path: Optional[str] = None
    archived_at: Optional[str] = None
    change_count: int = 0
    accepted_count: int = 0
    rejected_count: int = 0
    flagged_count: int = 0
    preview: list[str] = Field(default_factory=list)


class CoverLetterSummary(_Base):
    id: int
    job_id: int
    user_id: int
    created_at: Optional[str] = None
    approved: Optional[int] = None
    exported_at: Optional[str] = None
    export_path: Optional[str] = None
    archived_at: Optional[str] = None
    excerpt: Optional[str] = None


class AttachmentRequest(_Base):
    tailored_resume_id: Optional[int] = None
    cover_letter_id: Optional[int] = None


class ApplicationTimelineEvent(_Base):
    event: str
    label: str
    at: str


class ApplicationRecord(_Base):
    job_id: int
    user_id: int
    status: str
    applied_at: Optional[str] = None
    follow_up_at: Optional[str] = None
    notes: Optional[str] = None
    contact_person: Optional[str] = None
    application_url: Optional[str] = None
    portal_login_note: Optional[str] = None
    interview_date: Optional[str] = None
    next_action: Optional[str] = None
    follow_up_notes: Optional[str] = None
    rejection_reason: Optional[str] = None
    updated_at: Optional[str] = None
    title: Optional[str] = None
    company: Optional[str] = None
    tailored_resume_id: Optional[int] = None
    cover_letter_id: Optional[int] = None
    timeline: list["ApplicationTimelineEvent"] = Field(default_factory=list)


class ApplyRequest(_Base):
    notes: Optional[str] = None


class StatusUpdateRequest(_Base):
    status: str
    notes: Optional[str] = None


class ApplicationUpdateRequest(_Base):
    status: Optional[str] = None
    notes: Optional[str] = None
    follow_up_at: Optional[str] = None
    contact_person: Optional[str] = None
    application_url: Optional[str] = None
    portal_login_note: Optional[str] = None
    interview_date: Optional[str] = None
    next_action: Optional[str] = None
    follow_up_notes: Optional[str] = None
    rejection_reason: Optional[str] = None


class FollowUpRequest(_Base):
    follow_up_date: str


# ── Notes & Timeline ──────────────────────────────────────────────────────────

class NotesRequest(_Base):
    notes: str


class NotesResult(_Base):
    job_id: int
    notes: Optional[str] = None


class CompanyNotesResult(_Base):
    company: Optional[str] = None
    notes: Optional[str] = None


class TimelineEvent(_Base):
    event: str
    label: str
    at: str


# ── Relevance & Board Health ───────────────────────────────────────────────────

class RelevanceScoreResult(_Base):
    job_id: int
    relevance_score: Optional[float] = None
    relevance_flag: Optional[int] = None
    relevance_reason: Optional[str] = None
    layer: Optional[str] = None


class BoardHealthItem(_Base):
    source_board: str
    total: int
    null_desc_pct: float
    last_scraped: Optional[str] = None
    warnings: list[str] = Field(default_factory=list)


class FailedRunItem(_Base):
    profile_name: str
    error_msg: Optional[str] = None
    finished_at: Optional[str] = None


class BoardHealthTrendPoint(_Base):
    profile_name: str
    status: str
    jobs_found: int = 0
    jobs_failed: int = 0
    finished_at: Optional[str] = None
    error_msg: Optional[str] = None


class BoardHealthResponse(_Base):
    boards: list[BoardHealthItem] = Field(default_factory=list)
    failed_runs: list[FailedRunItem] = Field(default_factory=list)
    trends: list[BoardHealthTrendPoint] = Field(default_factory=list)
