"""Read text-layer resumes without relying on native PDF bindings."""
from pathlib import Path

from pypdf import PdfReader


def read_pdf_text(path: Path) -> str:
    try:
        with path.open("rb") as stream, PdfReader(stream) as reader:
            if reader.is_encrypted:
                raise ValueError("Encrypted document")
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
    except Exception as exc:
        raise ValueError("Could not read PDF. Use a valid, unencrypted file.") from exc
    if not text.strip():
        raise ValueError("No text could be extracted from the resume. Scans need OCR.")
    return text
