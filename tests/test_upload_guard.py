"""Tests for resume/upload_guard.py — shared resume-upload safety checks."""
import io
import zipfile

import pytest

from resume.upload_guard import (
    DEFAULT_MAX_UPLOAD_BYTES,
    UploadValidationError,
    enforce_size,
    sniff_matches_extension,
    validate_bytes,
    validate_path,
)

_PDF = b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n"
_DOCX = b"PK\x03\x04" + b"\x00" * 32


def test_enforce_size_allows_within_limit():
    enforce_size(1024, max_bytes=2048)  # no raise


def test_enforce_size_rejects_over_limit():
    with pytest.raises(UploadValidationError):
        enforce_size(4096, max_bytes=2048)


def test_sniff_pdf_signature():
    assert sniff_matches_extension(_PDF, ".pdf")
    assert not sniff_matches_extension(_DOCX, ".pdf")


def test_sniff_docx_zip_signature():
    assert sniff_matches_extension(_DOCX, ".docx")
    assert not sniff_matches_extension(_PDF, ".docx")


def test_sniff_text_has_no_signature():
    # Plain text has no magic bytes; guard defers to the caller's extension check.
    assert sniff_matches_extension(b"anything at all", ".txt")
    assert sniff_matches_extension(b"# heading", ".md")


def test_validate_bytes_rejects_mismatched_content():
    """A payload named .pdf but not actually a PDF is rejected."""
    with pytest.raises(UploadValidationError):
        validate_bytes(b"MZ\x90\x00 this is an exe", ".pdf")


def test_validate_bytes_rejects_oversize():
    with pytest.raises(UploadValidationError):
        validate_bytes(_PDF + b"\x00" * 100, ".pdf", max_bytes=10)


def test_validate_bytes_accepts_valid_pdf():
    validate_bytes(_PDF, ".pdf")  # no raise


def test_validate_path_checks_content_and_size(tmp_path):
    good = tmp_path / "resume.pdf"
    good.write_bytes(_PDF)
    validate_path(good, ".pdf")  # no raise

    fake = tmp_path / "fake.pdf"
    fake.write_bytes(b"not a pdf at all")
    with pytest.raises(UploadValidationError):
        validate_path(fake, ".pdf")


def test_validate_path_rejects_oversize(tmp_path):
    big = tmp_path / "big.pdf"
    big.write_bytes(_PDF + b"\x00" * 200)
    with pytest.raises(UploadValidationError):
        validate_path(big, ".pdf", max_bytes=50)


def test_default_limit_is_ten_mib():
    assert DEFAULT_MAX_UPLOAD_BYTES == 10 * 1024 * 1024


def test_validate_bytes_accepts_bounded_docx_container():
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "<Types />")
        archive.writestr("word/document.xml", "<document>Resume</document>")

    validate_bytes(payload.getvalue(), ".docx")


def test_validate_bytes_rejects_docx_compression_bomb():
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b"A" * (1024 * 1024))

    with pytest.raises(UploadValidationError, match="compression ratio"):
        validate_bytes(payload.getvalue(), ".docx")
