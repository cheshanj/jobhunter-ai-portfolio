"""api/routers/cover_letters.py — cover letter generation, approval, and export."""
from fastapi import APIRouter, Depends, HTTPException

from api.downloads import safe_file_response
import services.cover_letters as svc
from api.deps import current_user_id
from api.models import ActionResult, CoverLetter, CoverLetterContentRequest, CoverLetterSummary, TaskRecord
from api.tasks import submit_task

router = APIRouter(prefix="/cover-letters", tags=["cover-letters"])


@router.post("/generate/{job_id}", response_model=CoverLetter | TaskRecord)
def generate(
    job_id: int,
    background: bool = False,
    user_id: int = Depends(current_user_id),
):
    """Generate a cover letter for a job using the configured Claude Sonnet model."""
    if not svc.is_available():
        raise HTTPException(status_code=409, detail="ANTHROPIC_API_KEY is not set.")
    if background:
        return submit_task(
            "cover-letter", f"job:{job_id}", svc.generate, job_id, user_id,
            owner_user_id=user_id,
        )
    try:
        return svc.generate(job_id, user_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/history/{job_id}", response_model=list[CoverLetterSummary])
def list_cover_letter_history(job_id: int, user_id: int = Depends(current_user_id)):
    """Return all cover letter versions for a job (summaries, no content)."""
    return svc.list_history(job_id, user_id)


@router.get("/version/{letter_id}", response_model=CoverLetter)
def get_letter_version(letter_id: int, user_id: int = Depends(current_user_id)):
    """Return one cover letter version by ID."""
    letter = svc.get_by_id(letter_id, user_id)
    if letter is None:
        raise HTTPException(status_code=404, detail=f"Cover letter {letter_id} not found.")
    return letter


@router.delete("/version/{letter_id}", response_model=ActionResult)
def archive_letter_version(
    letter_id: int,
    cleanup_outputs: bool = False,
    user_id: int = Depends(current_user_id),
):
    """Soft-archive a cover letter version from history."""
    ok = svc.archive(letter_id, user_id, cleanup_outputs=cleanup_outputs)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Cover letter {letter_id} not found.")
    return ActionResult(ok=True)


@router.get("/{job_id}", response_model=CoverLetter)
def get_letter(job_id: int, user_id: int = Depends(current_user_id)):
    """Return the most recent cover letter for a job."""
    letter = svc.get(job_id, user_id)
    if letter is None:
        raise HTTPException(status_code=404, detail=f"No cover letter found for job {job_id}.")
    return letter


@router.post("/{letter_id}/approve", response_model=ActionResult)
def approve(letter_id: int, user_id: int = Depends(current_user_id)):
    """Mark a cover letter as approved."""
    ok = svc.approve(letter_id, user_id)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Cover letter {letter_id} not found.")
    return {"ok": True}


@router.patch("/{letter_id}/content", response_model=CoverLetter)
def update_content(
    letter_id: int,
    body: CoverLetterContentRequest,
    user_id: int = Depends(current_user_id),
):
    """Replace the cover letter body (resets approved to 0)."""
    try:
        ok = svc.update_content(letter_id, body.content, user_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if not ok:
        raise HTTPException(status_code=404, detail=f"Cover letter {letter_id} not found.")
    return svc.get_by_id(letter_id, user_id)


@router.get("/{letter_id}/export")
def export_letter(letter_id: int, user_id: int = Depends(current_user_id)):
    """Export an approved cover letter as DOCX."""
    try:
        path = svc.export_letter(letter_id, user_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return safe_file_response(
        path,
        filename=path.name,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
