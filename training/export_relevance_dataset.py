"""Export consented relevance-training rows for Colab."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from sqlite3 import Connection
from typing import Any

from candidate_profile.fields import skill_names
from db.database import db_connection

FIELDS = [
    "event_id",
    "user_id",
    "job_id",
    "label",
    "weight",
    "source_action",
    "job_title",
    "company",
    "location",
    "city",
    "province",
    "country",
    "source_board",
    "trust_source",
    "search_keywords",
    "search_location",
    "job_description",
    "profile_text",
    "resume_text",
    "created_at",
]


def _json_loads(value: Any, default: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return default


def _flatten_profile(row: dict) -> str:
    """Return compact profile text for model training."""
    parts = [
        row.get("current_title"),
        row.get("summary"),
        " ".join(row.get("preferred_titles") or []),
        " ".join(row.get("preferred_locations") or []),
    ]
    parts.extend(skill_names(row.get("skills") or []))
    for job in row.get("work_experience") or []:
        if not isinstance(job, dict):
            continue
        parts.extend([job.get("title"), job.get("company")])
        parts.extend(job.get("bullets") or [])
    return " ".join(str(part).strip() for part in parts if part).strip()


def _profile_payload(row: Any) -> dict:
    if row is None:
        return {}
    data = dict(row)
    for key in ("preferred_titles", "preferred_locations", "skills", "work_experience"):
        data[key] = _json_loads(data.get(key), [])
    return data


def consented_relevance_rows(conn: Connection) -> list[dict]:
    """Return relevance training rows for opted-in users only."""
    rows = conn.execute(
        """
        SELECT
            e.id AS event_id,
            e.user_id,
            e.job_id,
            e.label,
            e.weight,
            e.metadata,
            e.created_at,
            j.title AS job_title,
            j.company,
            j.location,
            j.city,
            j.province,
            j.country,
            j.source_board,
            j.trust_source,
            j.search_keywords,
            j.search_location,
            j.description AS job_description,
            r.raw_text AS resume_text,
            p.current_title,
            p.summary,
            p.preferred_titles,
            p.preferred_locations,
            p.skills,
            p.work_experience
        FROM ml_training_events e
        JOIN privacy_settings ps
          ON ps.user_id = e.user_id
         AND COALESCE(ps.allow_training_data_use, 0) = 1
        JOIN raw_jobs j ON j.id = e.job_id
        LEFT JOIN resumes r
          ON r.user_id = e.user_id
         AND r.is_active = 1
        LEFT JOIN user_profiles p
          ON p.user_id = e.user_id
        WHERE e.event_type = 'job_action'
        ORDER BY e.id
        """
    ).fetchall()
    exported = []
    for row in rows:
        data = dict(row)
        metadata = _json_loads(data.get("metadata"), {})
        profile = _profile_payload(data)
        exported.append({
            "event_id": data.get("event_id"),
            "user_id": data.get("user_id"),
            "job_id": data.get("job_id"),
            "label": data.get("label"),
            "weight": data.get("weight"),
            "source_action": metadata.get("action"),
            "job_title": data.get("job_title") or "",
            "company": data.get("company") or "",
            "location": data.get("location") or "",
            "city": data.get("city") or "",
            "province": data.get("province") or "",
            "country": data.get("country") or "",
            "source_board": data.get("source_board") or "",
            "trust_source": data.get("trust_source") or "",
            "search_keywords": data.get("search_keywords") or "",
            "search_location": data.get("search_location") or "",
            "job_description": data.get("job_description") or "",
            "profile_text": _flatten_profile(profile),
            "resume_text": data.get("resume_text") or "",
            "created_at": data.get("created_at") or "",
        })
    return exported


def write_jsonl(rows: list[dict], path: Path) -> None:
    """Write rows to JSONL."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def write_csv(rows: list[dict], path: Path) -> None:
    """Write rows to CSV."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows([{field: row.get(field, "") for field in FIELDS} for row in rows])


def export_dataset(path: Path, fmt: str = "jsonl") -> int:
    """Export the relevance dataset and return row count."""
    with db_connection() as conn:
        rows = consented_relevance_rows(conn)
    if fmt == "csv":
        write_csv(rows, path)
    else:
        write_jsonl(rows, path)
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="outputs/training/relevance_dataset.jsonl")
    parser.add_argument("--format", choices=["jsonl", "csv"], default="jsonl")
    args = parser.parse_args()
    count = export_dataset(Path(args.output), args.format)
    print(f"Exported {count} relevance training rows to {args.output}")


if __name__ == "__main__":
    main()
