"""resume/upload_guard.py — shared resume-upload validation.

Content-based safety checks reused by every resume import path (CLI + web API)
so that no single caller can bypass them:

- byte-size cap (defends against disk-fill and parser decompression bombs)
- magic-byte sniffing (rejects files whose bytes don't match the claimed extension,
  cutting the attack surface reaching the PDF/DOCX/text parsers)

Extension allow-listing and virus scanning live in the callers, since those differ
by transport (a CLI path vs. an in-memory upload). This module only inspects bytes.
"""
from __future__ import annotations

import io
import logging
from pathlib import Path
import zipfile

logger = logging.getLogger(__name__)

# 10 MiB default; real resumes are well under 1 MiB. Overridable by callers.
DEFAULT_MAX_UPLOAD_BYTES = 10 * 1024 * 1024
DEFAULT_MAX_DOCX_ENTRIES = 1_000
DEFAULT_MAX_DOCX_EXPANDED_BYTES = 50 * 1024 * 1024
DEFAULT_MAX_DOCX_ENTRY_BYTES = 20 * 1024 * 1024
DEFAULT_MAX_DOCX_COMPRESSION_RATIO = 200

# Magic-byte signatures per allowed extension. A .docx is a ZIP (PK\x03\x04);
# a .pdf starts with %PDF-. Plain-text formats have no signature, so they are
# accepted on extension alone by callers that permit them.
_PDF_MAGIC = b"%PDF-"
_ZIP_MAGIC = b"PK\x03\x04"
_ZIP_EMPTY = b"PK\x05\x06"  # empty archive
_ZIP_SPANNED = b"PK\x07\x08"  # spanned archive marker


class UploadValidationError(ValueError):
    """Raised when uploaded resume bytes fail a safety check."""


def enforce_size(num_bytes: int, max_bytes: int = DEFAULT_MAX_UPLOAD_BYTES) -> None:
    """Reject uploads larger than ``max_bytes``. Raises ``UploadValidationError``."""
    if num_bytes > max_bytes:
        limit_mb = max_bytes / (1024 * 1024)
        raise UploadValidationError(
            f"Resume is too large ({num_bytes / (1024 * 1024):.1f} MB). "
            f"Maximum allowed is {limit_mb:.0f} MB."
        )


def sniff_matches_extension(header: bytes, ext: str) -> bool:
    """Return True if ``header`` bytes are consistent with the claimed extension.

    Text formats (.txt/.md) have no signature and always return True.
    """
    ext = ext.lower()
    if ext == ".pdf":
        return header.startswith(_PDF_MAGIC)
    if ext == ".docx":
        return header.startswith((_ZIP_MAGIC, _ZIP_EMPTY, _ZIP_SPANNED))
    # No reliable signature for plain text; leave extension check to caller.
    return True


def _validate_docx_archive(archive: zipfile.ZipFile) -> None:
    """Reject DOCX containers with unsafe entry counts or expansion characteristics."""
    try:
        entries = archive.infolist()
    except (OSError, zipfile.BadZipFile) as exc:
        raise UploadValidationError("DOCX container is corrupt or unsafe.") from exc
    if len(entries) > DEFAULT_MAX_DOCX_ENTRIES:
        raise UploadValidationError("DOCX container has too many entries.")

    expanded_total = 0
    for entry in entries:
        if entry.flag_bits & 0x1:
            raise UploadValidationError("Encrypted DOCX containers are not supported.")
        if entry.file_size > DEFAULT_MAX_DOCX_ENTRY_BYTES:
            raise UploadValidationError("DOCX container has an oversized expanded entry.")
        expanded_total += entry.file_size
        if expanded_total > DEFAULT_MAX_DOCX_EXPANDED_BYTES:
            raise UploadValidationError("DOCX expanded content exceeds the safety limit.")
        if entry.file_size and entry.compress_size == 0:
            raise UploadValidationError("DOCX container has an invalid compression size.")
        compression_ratio = entry.file_size / entry.compress_size if entry.compress_size else 0
        if compression_ratio > DEFAULT_MAX_DOCX_COMPRESSION_RATIO:
            raise UploadValidationError("DOCX container has an unsafe compression ratio.")


def _validate_docx_bytes(data: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            _validate_docx_archive(archive)
    except zipfile.BadZipFile as exc:
        raise UploadValidationError("DOCX container is corrupt or unsafe.") from exc


def _validate_docx_path(path: Path) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            _validate_docx_archive(archive)
    except zipfile.BadZipFile as exc:
        raise UploadValidationError("DOCX container is corrupt or unsafe.") from exc


def validate_bytes(
    data: bytes,
    ext: str,
    *,
    max_bytes: int = DEFAULT_MAX_UPLOAD_BYTES,
) -> None:
    """Validate in-memory resume bytes (web upload path).

    Raises ``UploadValidationError`` on oversize or content/extension mismatch.
    """
    enforce_size(len(data), max_bytes)
    if not sniff_matches_extension(data[:8], ext):
        raise UploadValidationError(
            f"File content does not match a {ext} file. The upload may be "
            "corrupt, mislabeled, or unsafe."
        )
    if ext.lower() == ".docx":
        _validate_docx_bytes(data)


def validate_path(
    path: Path,
    ext: str,
    *,
    max_bytes: int = DEFAULT_MAX_UPLOAD_BYTES,
) -> None:
    """Validate an on-disk resume file (CLI path) without reading it fully.

    Raises ``UploadValidationError`` on oversize or content/extension mismatch.
    """
    enforce_size(path.stat().st_size, max_bytes)
    with path.open("rb") as fh:
        header = fh.read(8)
    if not sniff_matches_extension(header, ext):
        raise UploadValidationError(
            f"File content does not match a {ext} file. The upload may be "
            "corrupt, mislabeled, or unsafe."
        )
    if ext.lower() == ".docx":
        _validate_docx_path(path)
