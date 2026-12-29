"""Safe file-download helpers for generated local artifacts."""
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ALLOWED_DOWNLOAD_ROOTS = (PROJECT_ROOT / "outputs",)


def _is_safe_download_path(path: Path, roots: tuple[Path, ...] = ALLOWED_DOWNLOAD_ROOTS) -> bool:
    """Return True only when path resolves under an allowed generated-output root."""
    resolved = path.resolve()
    for root in roots:
        try:
            resolved.relative_to(root.resolve())
        except ValueError:
            continue
        return True
    return False


def safe_file_response(
    path: Path,
    *,
    filename: str | None = None,
    media_type: str = "application/octet-stream",
) -> FileResponse:
    """Serve a generated file only if it lives under an allowed output directory."""
    resolved = Path(path).resolve()
    if not _is_safe_download_path(resolved) or not resolved.is_file():
        raise HTTPException(status_code=404, detail="File not found.")

    return FileResponse(
        path=str(resolved),
        filename=filename or resolved.name,
        media_type=media_type,
    )
