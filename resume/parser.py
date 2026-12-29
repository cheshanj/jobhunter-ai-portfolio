"""Parse resume files into plain text."""
from pathlib import Path


def _clean_text(text: str) -> str:
    """Normalize whitespace while preserving readable text."""
    return " ".join((text or "").split())


def _read_pdf(path: Path) -> str:
    from resume.pdf import read_pdf_text
    return _clean_text(read_pdf_text(path))


def _read_docx(path: Path) -> str:
    """Extract text from a DOCX resume."""
    try:
        from docx import Document
    except ImportError as exc:
        raise RuntimeError("python-docx is required for DOCX import.") from exc

    doc = Document(path)
    parts = [paragraph.text for paragraph in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                parts.extend(paragraph.text for paragraph in cell.paragraphs)
    return _clean_text("\n".join(parts))


def _read_text(path: Path) -> str:
    """Read a plain text resume."""
    return _clean_text(path.read_text(encoding="utf-8", errors="ignore"))


def parse_resume(path_value: str) -> dict:
    """Parse a supported resume file into an importable dict."""
    path = Path(path_value).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"Resume file not found: {path}")
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        raw_text = _read_pdf(path)
        file_type = "pdf"
    elif suffix == ".docx":
        raw_text = _read_docx(path)
        file_type = "docx"
    elif suffix in {".txt", ".md"}:
        raw_text = _read_text(path)
        file_type = suffix.lstrip(".")
    else:
        raise ValueError("Supported resume formats: .pdf, .docx, .txt, .md")

    if not raw_text:
        raise ValueError("No text could be extracted from the resume.")

    return {
        "source_path": str(path),
        "file_name": path.name,
        "file_type": file_type,
        "raw_text": raw_text,
        "word_count": len(raw_text.split()),
    }
