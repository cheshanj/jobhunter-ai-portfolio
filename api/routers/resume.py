"""api/routers/resume.py — profile, gap analysis, tailoring, and export routes."""
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from api.downloads import safe_file_response
import services.resume as svc
from api.deps import current_user_id
from api.tasks import submit_task
from api.models import (
    ActionResult,
    BulletUpdateRequest,
    GapResult,
    ProfileExportResult,
    ProfileImportRequest,
    ProfileValidationResult,
    ResumeImportResult,
    ResumeDiffResult,
    ResumeRecord,
    TailorDraft,
    TailoredBulletsResult,
    TailoredResumePreview,
    TailoredResumeSummary,
    TailorResult,
    TaskRecord,
    UserProfile,
)

router = APIRouter(prefix="/resume", tags=["resume"])

_UPLOAD_READ_CHUNK_BYTES = 64 * 1024


async def _read_upload_bounded(file: UploadFile, max_bytes: int) -> bytes:
    """Read an upload incrementally, never retaining more than the configured cap."""
    payload = bytearray()
    while True:
        remaining = max_bytes - len(payload)
        chunk = await file.read(min(_UPLOAD_READ_CHUNK_BYTES, remaining + 1))
        if not chunk:
            return bytes(payload)
        payload.extend(chunk)
        if len(payload) > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"Resume exceeds the {max_bytes // (1024 * 1024)} MB upload limit.",
            )


@router.get("/profile", response_model=UserProfile)
def get_profile(user_id: int = Depends(current_user_id)):
    """Return the current user profile."""
    profile = svc.get_profile(user_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="No profile found. Open Profile and save your details, or run: python main.py profile setup")
    return profile


@router.put("/profile", response_model=UserProfile)
def update_profile(body: UserProfile, user_id: int = Depends(current_user_id)):
    """Upsert the user profile."""
    svc.update_profile(body.model_dump(exclude_none=False), user_id)
    updated = svc.get_profile(user_id)
    return updated


@router.get("/profile/validation", response_model=ProfileValidationResult)
def validate_profile(user_id: int = Depends(current_user_id)):
    """Return advisory completeness and validation for the current profile."""
    return svc.validate_profile(user_id)


@router.get("/profile/export", response_model=ProfileExportResult)
def export_profile(user_id: int = Depends(current_user_id)):
    """Return an export-safe JSON package for the current profile."""
    try:
        return svc.export_profile(user_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/profile/import", response_model=UserProfile)
def import_profile(body: ProfileImportRequest, user_id: int = Depends(current_user_id)):
    """Import profile JSON into the current user's profile."""
    return svc.import_profile(body.model_dump(exclude_none=False), user_id)


@router.get("/active", response_model=ResumeRecord)
def get_active_resume(user_id: int = Depends(current_user_id)):
    """Return metadata for the active imported resume."""
    resume = svc.get_resume(user_id)
    if resume is None:
        raise HTTPException(status_code=404, detail="No resume imported yet.")
    return resume


@router.get("/current", response_model=ResumeRecord | None)
def get_current_resume(user_id: int = Depends(current_user_id)):
    """Return the active resume or null for first-run and empty-state views."""
    return svc.get_resume(user_id)


@router.get("/history", response_model=list[ResumeRecord])
def list_resumes(user_id: int = Depends(current_user_id)):
    """Return all imported resumes for the current user, newest first."""
    return svc.list_resumes(user_id)


@router.post("/import", response_model=ResumeImportResult)
async def import_resume(
    file: UploadFile = File(...),
    user_id: int = Depends(current_user_id),
):
    """Upload a PDF or DOCX resume, parse it, and make it the active resume."""
    from config import settings

    max_bytes = settings.resume_max_upload_bytes
    # Reject by declared size before reading the body into memory, so an oversized
    # upload can't exhaust RAM before the service-layer guard runs.
    if file.size is not None and file.size > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"Resume exceeds the {max_bytes // (1024 * 1024)} MB upload limit.",
        )
    file_bytes = await _read_upload_bounded(file, max_bytes)
    try:
        return svc.import_resume(file_bytes, file.filename or "resume.pdf", user_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.delete("/{resume_id}", response_model=ActionResult)
def delete_resume(resume_id: int, user_id: int = Depends(current_user_id)):
    """Hard-delete a resume import. Profile details are preserved."""
    result = svc.delete_resume(resume_id, user_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Resume {resume_id} not found.")
    return ActionResult(ok=True)


@router.post("/{resume_id}/activate", response_model=ActionResult)
def activate_resume(resume_id: int, user_id: int = Depends(current_user_id)):
    """Set a previously imported resume as the active one."""
    ok = svc.activate_resume(resume_id, user_id)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Resume {resume_id} not found.")
    return ActionResult(ok=True)


@router.get("/diff/{left_id}/{right_id}", response_model=ResumeDiffResult)
def diff_resumes(left_id: int, right_id: int, user_id: int = Depends(current_user_id)):
    """Return a line-oriented diff between two imported resume versions."""
    try:
        return svc.diff_resumes(left_id, right_id, user_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/gaps/{job_id}", response_model=GapResult)
def get_gaps(job_id: int, user_id: int = Depends(current_user_id)):
    """Run keyword gap analysis between the active resume and a job posting."""
    try:
        return svc.get_gaps(job_id, user_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/draft/{job_id}", response_model=TailorDraft)
def get_tailor_draft(job_id: int, user_id: int = Depends(current_user_id)):
    """Return a rule-based tailoring draft (no LLM, no DB write)."""
    try:
        return svc.get_tailor_draft(job_id, user_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post("/tailor/{job_id}", response_model=TailorResult | TaskRecord)
def tailor_with_llm(
    job_id: int,
    background: bool = False,
    user_id: int = Depends(current_user_id),
):
    """Run LLM bullet rewriting for a job and save to tailored_resumes."""
    if background:
        return submit_task(
            "tailor", f"job:{job_id}", svc.tailor_with_llm, job_id, user_id,
            owner_user_id=user_id,
        )
    try:
        return svc.tailor_with_llm(job_id, user_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/export-draft/{job_id}")
def export_draft(job_id: int, user_id: int = Depends(current_user_id)):
    """Build a rule-based draft and download it as DOCX. No LLM required."""
    try:
        path = svc.export_draft(job_id, user_id=user_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return safe_file_response(
        path,
        filename=path.name,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


@router.get("/tailor/{job_id}/history", response_model=list[TailoredResumeSummary])
def list_tailoring_history(job_id: int, user_id: int = Depends(current_user_id)):
    """Return all tailored resume versions for a job (summaries only, no changes_made)."""
    return svc.list_tailoring_history(job_id, user_id)


@router.get("/tailor/version/{tailored_id}", response_model=TailoredResumePreview)
def get_tailored_version(tailored_id: int, user_id: int = Depends(current_user_id)):
    """Return one tailored resume version with its change preview data."""
    record = svc.get_tailored_preview(tailored_id, user_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Tailored resume {tailored_id} not found.")
    return record


@router.delete("/tailor/version/{tailored_id}", response_model=ActionResult)
def archive_tailored_version(
    tailored_id: int,
    cleanup_outputs: bool = False,
    user_id: int = Depends(current_user_id),
):
    """Soft-archive a tailored resume version from history."""
    ok = svc.archive_tailored_version(tailored_id, user_id, cleanup_outputs=cleanup_outputs)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Tailored resume {tailored_id} not found.")
    return ActionResult(ok=True)


@router.get("/tailor/{job_id}", response_model=TailoredBulletsResult)
def get_tailored_bullets(job_id: int, user_id: int = Depends(current_user_id)):
    """Return stored tailored bullets for a job (from the most recent LLM tailor run)."""
    record = svc.get_tailored_bullets(job_id, user_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"No tailored resume found for job {job_id}.")
    return {
        "id": record["id"],
        "job_id": record["job_id"],
        "user_id": record["user_id"],
        "has_unapproved": bool(record.get("has_unapproved")),
        "changes": record.get("changes_made", []),
        "created_at": record.get("created_at"),
    }


@router.patch("/tailor/{job_id}/bullets/{index}", response_model=ActionResult)
def update_bullet(
    job_id: int,
    index: int,
    body: BulletUpdateRequest,
    user_id: int = Depends(current_user_id),
):
    """Update one bullet's approval status (accepted/rejected/edited/skipped)."""
    try:
        ok = svc.update_bullet(job_id, index, body.status, body.edited_text, user_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if not ok:
        raise HTTPException(status_code=404, detail="Bullet or tailored resume not found.")
    return {"ok": True}


_EXPORT_MEDIA_TYPES = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf":  "application/pdf",
    "tex":  "application/x-tex",
    "ats":  "text/plain; charset=ascii",
    "all":  "application/zip",
}


@router.get("/export/{job_id}")
def export_resume(
    job_id: int,
    fmt: str = "docx",
    tailored_id: int | None = None,
    user_id: int = Depends(current_user_id),
):
    """Export an approved tailored resume. Pass tailored_id to export a specific version."""
    try:
        path = svc.export(job_id, fmt=fmt, user_id=user_id, tailored_id=tailored_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    media_type = _EXPORT_MEDIA_TYPES.get(fmt, "application/octet-stream")
    return safe_file_response(path, filename=path.name, media_type=media_type)
