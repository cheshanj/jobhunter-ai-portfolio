"""Generated output cleanup helpers."""
from __future__ import annotations

from pathlib import Path

from db.database import db_connection
from db.repositories import resume as resume_repo


def _allowed_output_root() -> Path:
    """Return the canonical generated outputs directory."""
    return (Path.cwd() / "outputs").resolve()


def cleanup_source_artifacts(user_id: int, source_table: str, source_id: int) -> int:
    """Delete generated files and soft-delete metadata for one owned source."""
    root = _allowed_output_root()
    deleted = 0
    deleted_ids: list[int] = []

    with db_connection() as conn:
        artifacts = resume_repo.list_generated_artifacts_for_source(
            conn,
            user_id,
            source_table,
            source_id,
        )

    for artifact in artifacts:
        path = Path(str(artifact["file_path"])).resolve()
        try:
            path.relative_to(root)
        except ValueError:
            continue
        if path.is_file():
            path.unlink()
            deleted += 1
        deleted_ids.append(int(artifact["id"]))

    with db_connection() as conn:
        resume_repo.mark_generated_artifacts_deleted(conn, deleted_ids)

    return deleted
