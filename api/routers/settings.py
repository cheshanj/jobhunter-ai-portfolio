"""api/routers/settings.py — API status and search profile management."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from api.auth import require_recent_auth
from api.deps import current_user_id, require_admin
from api.models import BoardHealthResponse, TaskRecord
from api.tasks import get_task, list_tasks, submit_task
from scraper.runner import run_profile
from services import settings as svc

router = APIRouter(prefix="/settings", tags=["settings"])


class ApiStatus(BaseModel):
    anthropic_key_set: bool
    haiku_model: str
    sonnet_model: str
    deployment_public_disabled: bool = True
    deployment_mode: str = "private_single_user"
    private_owner_restricted: bool = False
    oauth_providers: dict[str, bool] = Field(default_factory=dict)
    auth_base_url_set: bool = False
    auth_secret_strong: bool = False
    auth_cookie_secure: bool = False
    cors_explicit: bool = False
    ready_for_public: bool = False
    ready_for_deployment: bool = False
    readiness: list[str] = Field(default_factory=list)
    smtp_configured: bool = False
    postgres_configured: bool = False
    postgres_supported: bool = False
    session_revocation_enabled: bool = True
    oauth_callback_urls: dict[str, str] = Field(default_factory=dict)


class SearchProfile(BaseModel):
    id: int
    name: str
    keywords: str | None = None
    location: str | None = None
    radius_km: int | None = None
    boards: list[str] = Field(default_factory=list)
    results_per_board: int | None = None
    remote: int | None = None
    job_type: str | None = None
    is_active: int
    last_run_at: str | None = None


class PrivacySettings(BaseModel):
    retention_days: int = Field(ge=1, le=3650)
    generated_retention_days: int = Field(ge=1, le=3650)
    allow_training_data_use: bool = False


class BackupResult(BaseModel):
    ok: bool
    path: str


class ClearOutputsResult(BaseModel):
    ok: bool
    deleted_files: int


class CleanupTypeItem(BaseModel):
    artifact_type: str
    count: int
    bytes: int = 0


class SettingsPreferences(BaseModel):
    default_boards: list[str] = Field(default_factory=lambda: ["indeed", "linkedin", "jobbank", "workbc"])
    default_radius_km: int = Field(default=50, ge=0, le=500)
    default_results_per_board: int = Field(default=50, ge=1, le=500)
    default_remote: bool = False
    default_job_type: str | None = None
    export_default_format: str = "docx"
    enabled_boards: list[str] = Field(default_factory=lambda: ["indeed", "linkedin", "glassdoor", "zip_recruiter", "google", "craigslist", "jobbank", "workbc"])
    scam_model: str = "claude-haiku-4-5-20251001"
    resume_model: str = "claude-sonnet-5"
    llm_requests_per_minute: int = Field(default=4, ge=1, le=120)
    llm_max_output_tokens: int = Field(default=300, ge=50, le=4000)

    @field_validator("export_default_format")
    @classmethod
    def validate_export_format(cls, value: str) -> str:
        allowed = {"docx", "pdf", "tex", "ats", "all"}
        if value not in allowed:
            raise ValueError("Unsupported export format.")
        return value

    @field_validator("default_job_type")
    @classmethod
    def validate_job_type(cls, value: str | None) -> str | None:
        if value in (None, ""):
            return None
        allowed = {"fulltime", "parttime", "contract", "internship"}
        if value not in allowed:
            raise ValueError("Unsupported job type.")
        return value


class ConfirmRequest(BaseModel):
    confirm: str | None = None


class AuditEvent(BaseModel):
    id: int
    user_id: int | None = None
    event_type: str
    entity_type: str | None = None
    entity_id: str | None = None
    summary: str | None = None
    metadata: str | None = None
    created_at: str


class ModelArtifactStatus(BaseModel):
    name: str
    path: str
    exists: bool
    expected_sha256: str | None = None
    actual_sha256: str | None = None
    hash_ok: bool | None = None


class ModelHealth(BaseModel):
    available: bool
    metadata_ok: bool
    artifacts: list[ModelArtifactStatus] = Field(default_factory=list)
    relevance_model: dict[str, object] = Field(default_factory=dict)


class SearchProfileInput(BaseModel):
    name: str
    keywords: str
    location: str
    boards: list[str] = Field(default_factory=lambda: ["indeed", "glassdoor"])
    radius_km: int = 50
    results_per_board: int = 50
    remote: bool = False
    job_type: str | None = None
    is_active: bool = True

    @field_validator("name", "keywords", "location")
    @classmethod
    def non_empty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Required field cannot be blank.")
        return value

    @field_validator("boards")
    @classmethod
    def require_boards(cls, value: list[str]) -> list[str]:
        cleaned = [board.strip() for board in value if board.strip()]
        if not cleaned:
            raise ValueError("Choose at least one board.")
        return cleaned


@router.get("/status", response_model=ApiStatus)
def get_status(user_id: int = Depends(current_user_id)):
    """Return API key presence and model config."""
    return ApiStatus(**svc.get_api_status())


@router.get("/preferences", response_model=SettingsPreferences)
def get_preferences(user_id: int = Depends(current_user_id)):
    return SettingsPreferences(**svc.get_preferences(user_id))


@router.patch("/preferences", response_model=SettingsPreferences)
def update_preferences(body: SettingsPreferences, user_id: int = Depends(current_user_id)):
    result = svc.update_preferences(user_id, body.model_dump())
    return SettingsPreferences(**result)


@router.get("/profiles", response_model=list[SearchProfile])
def list_profiles(user_id: int = Depends(current_user_id)):
    """Return all saved search profiles."""
    return svc.list_search_profiles(user_id)


@router.post("/profiles", response_model=SearchProfile)
def create_profile(body: SearchProfileInput, user_id: int = Depends(current_user_id)):
    """Create a saved search profile."""
    try:
        return svc.create_search_profile(user_id, body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.put("/profiles/{name}", response_model=SearchProfile)
def update_profile(name: str, body: SearchProfileInput, user_id: int = Depends(current_user_id)):
    """Update a saved search profile."""
    result = svc.update_search_profile(user_id, name, body.model_dump())
    if result is None:
        raise HTTPException(status_code=404, detail=f"Profile '{name}' not found.")
    return result


@router.delete("/profiles/{name}", response_model=dict)
def delete_profile(name: str, user_id: int = Depends(current_user_id)):
    """Delete a saved search profile."""
    if not svc.delete_search_profile(user_id, name):
        raise HTTPException(status_code=404, detail=f"Profile '{name}' not found.")
    return {"ok": True}


@router.post("/profiles/{name}/scrape", response_model=TaskRecord)
def scrape_profile(name: str, user_id: int = Depends(current_user_id)):
    """Run one saved search profile as a background task."""
    profile = svc.get_search_profile_by_name(user_id, name)
    if profile is None:
        raise HTTPException(status_code=404, detail=f"Profile '{name}' not found.")
    return submit_task(
        "scrape", name, run_profile, profile, False,
        owner_user_id=user_id, user_id=user_id,
    )


@router.post("/profiles/scrape-active", response_model=TaskRecord)
def scrape_active_profiles(user_id: int = Depends(current_user_id)):
    """Refresh the job feed by running every active saved search sequentially."""
    active_profiles = [
        profile for profile in svc.list_search_profiles(user_id) if profile.get("is_active")
    ]
    if not active_profiles:
        raise HTTPException(
            status_code=409,
            detail="No active search profiles. Create or activate one in Settings first.",
        )

    existing = next(
        (
            task for task in list_tasks(user_id)
            if task.get("kind") == "scrape" and task.get("status") in {"queued", "running"}
        ),
        None,
    )
    if existing is not None:
        return existing

    return submit_task(
        "scrape",
        "Refresh job feed",
        svc.refresh_active_search_profiles,
        user_id,
        owner_user_id=user_id,
    )


@router.get("/tasks", response_model=list[TaskRecord])
def recent_tasks(user_id: int = Depends(current_user_id)):
    """Return recent background task status records."""
    return list_tasks(user_id)


@router.get("/tasks/{task_id}", response_model=TaskRecord)
def task_status(task_id: str, user_id: int = Depends(current_user_id)):
    """Return one background task status record."""
    task = get_task(task_id, user_id)
    if task is None:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found.")
    return task


@router.post("/profiles/{name}/activate", response_model=dict)
def activate_profile(name: str, user_id: int = Depends(current_user_id)):
    """Set a search profile active."""
    if not svc.set_search_profile_active(user_id, name, True):
        raise HTTPException(status_code=404, detail=f"Profile '{name}' not found.")
    return {"ok": True}


@router.post("/profiles/{name}/deactivate", response_model=dict)
def deactivate_profile(name: str, user_id: int = Depends(current_user_id)):
    """Set a search profile inactive."""
    if not svc.set_search_profile_active(user_id, name, False):
        raise HTTPException(status_code=404, detail=f"Profile '{name}' not found.")
    return {"ok": True}


@router.get("/privacy", response_model=PrivacySettings)
def get_privacy(user_id: int = Depends(current_user_id)):
    return svc.get_privacy(user_id)


@router.patch("/privacy", response_model=PrivacySettings)
def update_privacy(body: PrivacySettings, user_id: int = Depends(current_user_id)):
    result = svc.update_privacy(
        user_id,
        body.retention_days,
        body.generated_retention_days,
        body.allow_training_data_use,
    )
    return result


@router.post("/outputs/clear", response_model=ClearOutputsResult)
def clear_outputs(body: ConfirmRequest | None = None, user_id: int = Depends(current_user_id)):
    if body is None or body.confirm != "CLEAR":
        raise HTTPException(status_code=422, detail='Type "CLEAR" to clear generated outputs.')
    deleted = svc.clear_outputs(user_id)
    return ClearOutputsResult(ok=True, deleted_files=deleted)


@router.get("/outputs/types", response_model=list[CleanupTypeItem])
def output_types(user_id: int = Depends(current_user_id)):
    return svc.get_output_types(user_id)


@router.post("/outputs/clear/{artifact_type}", response_model=ClearOutputsResult)
def clear_outputs_by_type(artifact_type: str, body: ConfirmRequest | None = None, user_id: int = Depends(current_user_id)):
    if body is None or body.confirm != "CLEAR":
        raise HTTPException(status_code=422, detail='Type "CLEAR" to clear generated outputs.')
    deleted = svc.clear_outputs(user_id, artifact_type=artifact_type)
    return ClearOutputsResult(ok=True, deleted_files=deleted)


@router.post("/backup", response_model=BackupResult)
def create_backup(
    request: Request,
    body: ConfirmRequest | None = None,
    user_id: int = Depends(current_user_id),
    _admin: dict = Depends(require_admin),
):
    require_recent_auth(request)
    if body is None or body.confirm != "BACKUP":
        raise HTTPException(status_code=422, detail='Type "BACKUP" to create a database backup.')
    path = svc.create_backup(user_id)
    return BackupResult(ok=True, path=path)


@router.post("/restore", response_model=dict)
async def restore_backup(
    request: Request,
    user_id: int = Depends(current_user_id),
    _admin: dict = Depends(require_admin),
):
    require_recent_auth(request)
    if request.headers.get("x-restore-confirm") != "RESTORE":
        raise HTTPException(status_code=422, detail='Type "RESTORE" to restore a database backup.')
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > svc.MAX_RESTORE_BYTES:
                raise HTTPException(status_code=413, detail="Backup file exceeds the restore size limit.")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid Content-Length header.") from exc
    payload = bytearray()
    async for chunk in request.stream():
        payload.extend(chunk)
        if len(payload) > svc.MAX_RESTORE_BYTES:
            raise HTTPException(status_code=413, detail="Backup file exceeds the restore size limit.")
    try:
        svc.restore_backup(user_id, bytes(payload))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"ok": True}


@router.get("/audit-log", response_model=list[AuditEvent])
def audit_log(limit: int = 100, user_id: int = Depends(current_user_id)):
    return svc.get_audit_log(user_id, limit)


@router.get("/model-health", response_model=ModelHealth)
def model_health(user_id: int = Depends(current_user_id)):
    return svc.get_model_health()


@router.get("/board-health", response_model=BoardHealthResponse)
def board_health(user_id: int = Depends(current_user_id)):
    """Return per-board null-description rates and recent failed scrape runs."""
    return svc.get_board_health()


@router.get("/ops-dashboard", response_model=dict)
def ops_dashboard(user_id: int = Depends(current_user_id), _: dict = Depends(require_admin)):
    """Return admin-only operational status for scrapes, tasks, models, and local data."""
    ops = svc.get_ops_dashboard()
    api_status = svc.get_api_status()
    model = svc.get_model_health()
    board = svc.get_board_health()
    tasks = list_tasks(user_id)
    failed_tasks = [task for task in tasks if task.get("status") == "failed"]
    return {
        **ops,
        "api_status": api_status,
        "model_health": model,
        "board_health": board,
        "tasks": tasks,
        "failed_tasks": failed_tasks,
    }
