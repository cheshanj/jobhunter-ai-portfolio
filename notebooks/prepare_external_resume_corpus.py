"""Prepare external resume-only datasets for optional Colab warmup.

This script normalizes CSV/JSON/JSONL/PDF resume datasets into a redacted JSONL corpus:
{"source", "category", "text"}

It does not create relevance labels. Use the output only for optional resume-domain
warmup before supervised training on consented JobHunter AI labels.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import zipfile
from pathlib import Path
from typing import Any, Iterable

EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d[\d\s().-]{7,}\d)(?!\d)")
URL_RE = re.compile(r"\b(?:https?://|www\.)\S+", re.IGNORECASE)
SPACE_RE = re.compile(r"\s+")

TEXT_KEYS = (
    "text",
    "resume_text",
    "Resume",
    "Resume_str",
    "content",
    "raw_text",
    "description",
)
CATEGORY_KEYS = ("category", "Category", "label", "role", "job_title", "title")


def redact(text: str) -> str:
    """Remove common direct identifiers from resume text."""
    cleaned = EMAIL_RE.sub(" [EMAIL] ", text)
    cleaned = URL_RE.sub(" [URL] ", cleaned)
    cleaned = PHONE_RE.sub(" [PHONE] ", cleaned)
    return SPACE_RE.sub(" ", cleaned).strip()


def _first_value(row: dict[str, Any], keys: Iterable[str]) -> str:
    for key in keys:
        value = row.get(key)
        if value not in (None, ""):
            return str(value)
    return ""


def _flatten_json(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        parts: list[str] = []
        for item in value.values():
            text = _flatten_json(item)
            if text:
                parts.append(text)
        return " ".join(parts)
    if isinstance(value, list):
        return " ".join(_flatten_json(item) for item in value)
    if value is None:
        return ""
    return str(value)


def _row_text(row: dict[str, Any]) -> str:
    text = _first_value(row, TEXT_KEYS)
    if text:
        return text
    return _flatten_json(row)


def iter_csv(path: Path) -> Iterable[dict[str, Any]]:
    with path.open("r", encoding="utf-8", errors="replace", newline="") as handle:
        reader = csv.DictReader(handle)
        yield from reader


def iter_json(path: Path) -> Iterable[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    if isinstance(data, dict):
        for key in ("data", "train", "rows", "resumes"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                yield item


def iter_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if line.strip():
                item = json.loads(line)
                if isinstance(item, dict):
                    yield item


def _pdf_text_from_bytes(data: bytes) -> str:
    from pypdf import PdfReader

    with PdfReader(io.BytesIO(data)) as reader:
        if reader.is_encrypted:
            raise ValueError("Encrypted PDFs are not supported.")
        return " ".join(page.extract_text() or "" for page in reader.pages)


def iter_pdf(path: Path) -> Iterable[dict[str, Any]]:
    text = _pdf_text_from_bytes(path.read_bytes())
    yield {"text": text, "category": path.parent.name if path.parent.name else ""}


def iter_zip(path: Path) -> Iterable[dict[str, Any]]:
    supported = {".csv", ".json", ".jsonl", ".pdf"}
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            inner = Path(info.filename)
            suffix = inner.suffix.lower()
            if suffix not in supported:
                continue
            data = archive.read(info)
            category = inner.parent.name if inner.parent.name else ""
            if suffix == ".pdf":
                yield {"text": _pdf_text_from_bytes(data), "category": category, "_zip_source": info.filename}
            elif suffix == ".csv":
                text = io.TextIOWrapper(io.BytesIO(data), encoding="utf-8", errors="replace", newline="")
                yield from csv.DictReader(text)
            elif suffix == ".jsonl":
                text = io.TextIOWrapper(io.BytesIO(data), encoding="utf-8", errors="replace")
                for line in text:
                    if line.strip():
                        item = json.loads(line)
                        if isinstance(item, dict):
                            yield item
            elif suffix == ".json":
                parsed = json.loads(data.decode("utf-8", errors="replace"))
                if isinstance(parsed, dict):
                    for key in ("data", "train", "rows", "resumes"):
                        if isinstance(parsed.get(key), list):
                            parsed = parsed[key]
                            break
                if isinstance(parsed, list):
                    for item in parsed:
                        if isinstance(item, dict):
                            yield item


def iter_rows(path: Path) -> Iterable[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        yield from iter_csv(path)
    elif suffix == ".jsonl":
        yield from iter_jsonl(path)
    elif suffix == ".json":
        yield from iter_json(path)
    elif suffix == ".pdf":
        yield from iter_pdf(path)
    elif suffix == ".zip":
        yield from iter_zip(path)


def normalize_file(path: Path, source: str, min_words: int) -> list[dict[str, str]]:
    rows = []
    for row in iter_rows(path):
        text = redact(_row_text(row))
        if len(text.split()) < min_words:
            continue
        rows.append({
            "source": source + ("/" + row["_zip_source"] if row.get("_zip_source") else ""),
            "category": _first_value(row, CATEGORY_KEYS),
            "text": text,
        })
    return rows


def prepare(input_dir: Path, output: Path, min_words: int) -> int:
    output.parent.mkdir(parents=True, exist_ok=True)
    supported = {".csv", ".json", ".jsonl", ".pdf", ".zip"}
    count = 0
    with output.open("w", encoding="utf-8") as handle:
        for path in sorted(p for p in input_dir.rglob("*") if p.suffix.lower() in supported):
            source = path.relative_to(input_dir).as_posix()
            for row in normalize_file(path, source, min_words):
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
                count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", default="data/external_resumes")
    parser.add_argument("--output", default="data/external_resume_corpus.jsonl")
    parser.add_argument("--min-words", type=int, default=80)
    args = parser.parse_args()
    count = prepare(Path(args.input_dir), Path(args.output), args.min_words)
    print(f"Wrote {count} redacted external resume rows to {args.output}")


if __name__ == "__main__":
    main()
