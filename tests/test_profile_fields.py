"""Tests for canonical profile skill/certification shapes."""
import json

import pytest

from candidate_profile.fields import (
    certification_lines,
    certification_text,
    normalize_certification,
    normalize_certifications,
    normalize_skill,
    normalize_skills,
    skill_name,
    skill_names,
)


# ── Skills ────────────────────────────────────────────────────────────────────

def test_normalize_skill_accepts_canonical_shape():
    assert normalize_skill({"skill": "Payroll", "years": 3, "level": "advanced"}) == {
        "skill": "Payroll", "years": 3, "level": "advanced",
    }


def test_normalize_skill_accepts_name_key_from_hand_edited_import():
    assert normalize_skill({"name": "Medical billing", "level": "advanced", "years": 2}) == {
        "skill": "Medical billing", "years": 2, "level": "advanced",
    }


def test_normalize_skill_accepts_plain_string():
    assert normalize_skill("Excel") == {"skill": "Excel", "years": None, "level": None}


def test_normalize_skill_parses_years_written_as_text():
    assert normalize_skill({"skill": "ICBC claims", "years": "3 years"})["years"] == 3


def test_normalize_skill_drops_entries_without_a_name():
    assert normalize_skill({"years": 4}) is None
    assert normalize_skill("   ") is None
    assert normalize_skills([{"years": 4}, "", {"skill": "Kept"}]) == [
        {"skill": "Kept", "years": None, "level": None}
    ]


def test_skill_name_and_names_handle_mixed_shapes():
    values = [{"name": "A"}, {"skill": "B"}, "C", {"years": 1}]
    assert skill_name(values[0]) == "A"
    assert skill_names(values) == ["A", "B", "C"]
    assert skill_names(values, limit=2) == ["A", "B"]


# ── Certifications ────────────────────────────────────────────────────────────

def test_normalize_certification_keeps_structured_fields():
    record = normalize_certification({
        "name": "CPHR Candidate",
        "issuer": "CPHR BC & Yukon",
        "year": "2024",
        "credential_id": "1321722",
    })
    assert record == {
        "name": "CPHR Candidate",
        "issuer": "CPHR BC & Yukon",
        "year": "2024",
        "credential_id": "1321722",
    }


def test_normalize_certification_upgrades_legacy_string():
    assert normalize_certification("PMP") == {
        "name": "PMP", "issuer": None, "year": None, "credential_id": None,
    }


def test_normalize_certification_coerces_non_string_year():
    assert normalize_certification({"name": "AWS SAA", "year": 2021})["year"] == "2021"


def test_normalize_certifications_drops_nameless_entries():
    assert normalize_certifications([{"issuer": "Nobody"}, "", {"name": "Kept"}]) == [
        {"name": "Kept", "issuer": None, "year": None, "credential_id": None}
    ]


@pytest.mark.parametrize("value,expected", [
    ({"name": "CPHR Candidate", "issuer": "CPHR BC & Yukon", "year": "2024", "credential_id": "1321722"},
     "CPHR Candidate - CPHR BC & Yukon (2024), ID 1321722"),
    ({"name": "AWS SAA", "year": "2021"}, "AWS SAA (2021)"),
    ({"name": "First Aid", "issuer": "Red Cross"}, "First Aid - Red Cross"),
    ("PMP", "PMP"),
    ({"issuer": "orphan"}, ""),
])
def test_certification_text_renders_ascii_safe_lines(value, expected):
    assert certification_text(value) == expected


def test_certification_text_never_leaks_a_dict_repr():
    line = certification_text({"name": "CPHR", "issuer": "BC"})
    assert "{" not in line and "'" not in line


def test_certification_lines_skips_empty_entries():
    assert certification_lines([{"name": "A"}, {"issuer": "no name"}, "B"]) == ["A", "B"]


# ── Downstream consumers ──────────────────────────────────────────────────────

def test_api_model_coerces_hand_edited_profile_sections():
    from api.models import UserProfile

    profile = UserProfile(
        user_id=1,
        skills=[{"name": "Medical billing", "level": "advanced", "years": 2}],
        certifications=[{"name": "CPHR", "issuer": "CPHR BC", "year": 2024, "credential_id": "1"}],
    )
    assert profile.skills[0].skill == "Medical billing"
    assert profile.certifications[0].year == "2024"


def test_cover_letter_prompt_handles_name_keyed_skills():
    from services import cover_letters

    prompt = cover_letters._build_prompt(
        {"full_name": "Jane", "skills": [{"name": "Payroll"}, "Excel"], "work_experience": []},
        {"title": "HR Coordinator", "company": "Acme", "description": "Payroll duties."},
    )
    assert "Payroll, Excel" in prompt


def test_resume_export_normalization_renders_certifications_as_text():
    from resume.exporter import normalize_resume_profile

    resume = normalize_resume_profile({
        "full_name": "Jane Doe",
        "skills": json.dumps([{"name": "Payroll"}]),
        "certifications": json.dumps([
            {"name": "CPHR Candidate", "issuer": "CPHR BC & Yukon", "year": "2024", "credential_id": "1321722"}
        ]),
    })
    assert resume["skills"] == ["Payroll"]
    assert resume["certifications"] == ["CPHR Candidate - CPHR BC & Yukon (2024), ID 1321722"]


def test_tex_export_includes_certifications(tmp_path):
    from resume.exporter import export_resume_tex

    path = export_resume_tex(
        {
            "full_name": "Jane Doe",
            "certifications": json.dumps([{"name": "CPHR Candidate", "issuer": "CPHR BC & Yukon"}]),
        },
        job_id=1,
        output_dir=tmp_path,
    )
    content = path.read_text(encoding="utf-8")
    assert r"\section{Certifications}" in content
    assert "CPHR Candidate - CPHR BC \\& Yukon" in content
