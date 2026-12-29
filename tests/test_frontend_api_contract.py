"""Frontend/backend contract checks for API shapes consumed by React.

These tests intentionally compare the TypeScript client interfaces against the
FastAPI OpenAPI schemas. They catch high-impact drift such as a backend JSON
field rename that unit tests with mocked service calls would otherwise miss.
"""
from __future__ import annotations

import re
from pathlib import Path

from api.main import app


ROOT = Path(__file__).resolve().parents[1]


CONTRACTS = [
    ("frontend/src/api/jobs.ts", "JobSummary", "JobSummary"),
    ("frontend/src/api/jobs.ts", "JobDetail", "JobDetail"),
    ("frontend/src/api/jobs.ts", "JobPage", "JobPage"),
    ("frontend/src/api/jobs.ts", "JobStats", "JobStats"),
    ("frontend/src/api/jobs.ts", "JobSource", "JobSource"),
    ("frontend/src/api/jobs.ts", "TimelineEvent", "TimelineEvent"),
    ("frontend/src/api/jobs.ts", "RelevanceScoreResult", "RelevanceScoreResult"),
    ("frontend/src/api/scam.ts", "ScamJobSummary", "ScamJobSummary"),
    ("frontend/src/api/scam.ts", "ScamStats", "ScamStats"),
    ("frontend/src/api/scam.ts", "ExplainResult", "ExplainResult"),
    ("frontend/src/api/scam.ts", "BoardHealthItem", "BoardHealthItem"),
    ("frontend/src/api/scam.ts", "BoardHealthResponse", "BoardHealthResponse"),
    ("frontend/src/api/scam.ts", "ScamBatchResult", "ScamBatchResult"),
    ("frontend/src/api/settings.ts", "ApiStatus", "ApiStatus"),
    ("frontend/src/api/settings.ts", "SearchProfile", "SearchProfile"),
    ("frontend/src/api/settings.ts", "PrivacySettings", "PrivacySettings"),
    ("frontend/src/api/settings.ts", "SettingsPreferences", "SettingsPreferences"),
    ("frontend/src/api/settings.ts", "CleanupTypeItem", "CleanupTypeItem"),
    ("frontend/src/api/settings.ts", "ModelHealth", "ModelHealth"),
    ("frontend/src/api/auth.ts", "AuthSession", "SessionOut"),
    ("frontend/src/api/resume.ts", "UserProfile", "UserProfile"),
    ("frontend/src/api/resume.ts", "ResumeRecord", "ResumeRecord"),
    ("frontend/src/api/resume.ts", "ResumeImportResult", "ResumeImportResult"),
    ("frontend/src/api/resume.ts", "GapResult", "GapResult"),
    ("frontend/src/api/resume.ts", "TailorDraft", "TailorDraft"),
    ("frontend/src/api/resume.ts", "BulletChange", "BulletChange"),
    ("frontend/src/api/resume.ts", "TailoredBullets", "TailoredBulletsResult"),
    ("frontend/src/api/resume.ts", "TailoredResumeSummary", "TailoredResumeSummary"),
    ("frontend/src/api/applications.ts", "ApplicationRecord", "ApplicationRecord"),
    ("frontend/src/api/coverLetters.ts", "CoverLetter", "CoverLetter"),
    ("frontend/src/api/coverLetters.ts", "CoverLetterSummary", "CoverLetterSummary"),
]


ENDPOINT_CONTRACTS = [
    ("get", "/api/v1/jobs/", "JobPage"),
    ("get", "/api/v1/jobs/{job_id}", "JobDetail"),
    ("get", "/api/v1/jobs/stats", "JobStats"),
    ("get", "/api/v1/scam/flagged", "ScamJobSummary", "array"),
    ("get", "/api/v1/scam/unscored", "ScamJobSummary", "array"),
    ("get", "/api/v1/scam/{job_id}/explain", "ExplainResult"),
    ("get", "/api/v1/settings/preferences", "SettingsPreferences"),
    ("get", "/api/v1/settings/model-health", "ModelHealth"),
    ("get", "/api/v1/settings/board-health", "BoardHealthResponse"),
    ("get", "/api/v1/auth/sessions", "SessionOut", "array"),
    ("get", "/api/v1/resume/history", "ResumeRecord", "array"),
    ("get", "/api/v1/resume/profile", "UserProfile"),
    ("post", "/api/v1/resume/import", "ResumeImportResult"),
    ("get", "/api/v1/applications/", "ApplicationRecord", "array"),
    ("get", "/api/v1/cover-letters/{job_id}", "CoverLetter"),
]


def _interface_body(source: str, name: str) -> tuple[str, str | None]:
    match = re.search(rf"export\s+interface\s+{name}(?:\s+extends\s+(\w+))?\s*{{", source)
    assert match, f"Missing frontend interface {name}"
    extends = match.group(1)
    start = match.end() - 1
    depth = 0
    for index in range(start, len(source)):
        char = source[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return source[start + 1:index], extends
    raise AssertionError(f"Unclosed frontend interface {name}")


def _top_level_fields(source: str, name: str, seen: set[str] | None = None) -> set[str]:
    seen = seen or set()
    assert name not in seen, f"Circular TypeScript interface inheritance for {name}"
    seen.add(name)
    body, extends = _interface_body(source, name)
    fields = set()
    if extends:
        fields.update(_top_level_fields(source, extends, seen))

    depth = 1
    line = []
    for char in body:
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
        if char == "\n":
            text = "".join(line).strip()
            if depth == 1:
                match = re.match(r"([A-Za-z_][A-Za-z0-9_]*)\??\s*:", text)
                if match:
                    fields.add(match.group(1))
            line = []
        else:
            line.append(char)
    text = "".join(line).strip()
    match = re.match(r"([A-Za-z_][A-Za-z0-9_]*)\??\s*:", text)
    if match:
        fields.add(match.group(1))
    return fields


def _schema_fields(openapi: dict, schema_name: str) -> set[str]:
    schema = openapi["components"]["schemas"][schema_name]
    return set(schema.get("properties", {}))


def _response_component(openapi: dict, method: str, path: str) -> tuple[str, str | None]:
    schema = openapi["paths"][path][method]["responses"]["200"]["content"]["application/json"]["schema"]
    container = None
    if schema.get("type") == "array":
        container = "array"
        schema = schema["items"]
    ref = schema.get("$ref")
    assert ref, f"{method.upper()} {path} does not return a component schema"
    return ref.rsplit("/", 1)[-1], container


def test_frontend_interfaces_match_backend_response_fields():
    openapi = app.openapi()
    for ts_path, interface_name, schema_name in CONTRACTS:
        source = (ROOT / ts_path).read_text(encoding="utf-8")
        frontend_fields = _top_level_fields(source, interface_name)
        backend_fields = _schema_fields(openapi, schema_name)

        missing = sorted(frontend_fields - backend_fields)
        assert not missing, (
            f"{interface_name} expects fields missing from backend schema "
            f"{schema_name}: {missing}"
        )


def test_frontend_consumed_endpoints_keep_expected_response_models():
    openapi = app.openapi()
    for contract in ENDPOINT_CONTRACTS:
        method, path, expected_schema, *maybe_container = contract
        expected_container = maybe_container[0] if maybe_container else None
        actual_schema, actual_container = _response_component(openapi, method, path)
        assert actual_schema == expected_schema
        assert actual_container == expected_container
