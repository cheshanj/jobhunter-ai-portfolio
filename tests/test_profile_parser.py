import profile as stdlib_profile

from candidate_profile.parser import (
    _extract_education,
    _extract_experience,
    _extract_location,
    _extract_skills,
    _extract_summary,
)


def test_candidate_profile_package_does_not_shadow_stdlib_profile():
    assert callable(stdlib_profile.run)


def test_extract_skills_merges_electronic_health_records_fragment():
    skills = _extract_skills(
        "JaneApp, MyCallHero, Electronic,\n"
        "health Records, HRIS, Office 365"
    )

    names = [item["skill"] for item in skills]

    assert "Electronic Health Records" in names
    assert "Electronic" not in names
    assert "health Records" not in names


def test_extract_location_detects_canadian_header():
    location = _extract_location(
        "Jane Doe\nMission, BC V2V 1A1\njane@example.com\n604-555-0100"
    )

    assert location["city"] == "Mission"
    assert location["province"] == "British Columbia"
    assert location["country"] == "Canada"
    assert location["postal_code"] == "V2V 1A1"


def test_extract_summary_uses_explicit_summary_section():
    summary = _extract_summary({
        "summary": "Operations coordinator with scheduling, HR, payroll, reporting, and customer service experience.",
        "header": "Jane Doe",
    })

    assert summary.startswith("Operations coordinator")


def test_extract_summary_uses_conservative_header_fallback():
    summary = _extract_summary({
        "summary": "",
        "header": (
            "Jane Doe\n"
            "Mission, BC V2V 1A1\n"
            "jane@example.com\n"
            "Administrative professional with payroll, scheduling, records, reception, and team coordination experience."
        ),
    })

    assert "Administrative professional" in summary


def test_extract_experience_handles_company_date_title_pdf_order():
    experience = _extract_experience(
        "Haney Physiotherapy Clinic, Maple Ridge\n"
        "Jul 2024 - Present\n"
        "Medical Office Assistant\n"
        "● Greet patients and manage multi-line phone systems, ensuring effective\n"
        "communication between patients and practitioners.\n"
        "● Schedule and confirm medical appointments.\n"
        "Technologies/Platforms: Office 365, JaneApp\n"
        "Zincat Technologies, Colombo, Sri Lanka\n"
        "Apr. 2022 - Oct. 2022\n"
        "Human Resource Generalist\n"
        "● Managed monthly payroll for a team of 20 employees.\n"
    )

    assert experience[0]["company"] == "Haney Physiotherapy Clinic"
    assert experience[0]["location"] == "Maple Ridge"
    assert experience[0]["title"] == "Medical Office Assistant"
    assert experience[0]["start"] == "Jul 2024"
    assert experience[0]["end"] == "Present"
    assert experience[0]["bullets"][0] == (
        "Greet patients and manage multi-line phone systems, ensuring effective "
        "communication between patients and practitioners."
    )
    assert experience[1]["company"] == "Zincat Technologies"
    assert experience[1]["location"] == "Colombo, Sri Lanka"
    assert experience[1]["title"] == "Human Resource Generalist"


def test_extract_education_handles_institution_date_degree_pdf_order():
    education = _extract_education(
        "•\n"
        "University Canada West\n"
        "Oct 2022 - Sept 2023\n"
        "Master's in business administration\n"
        "•\n"
        "Chartered Institute of Personnel Management\n"
        "Jul 2018 - Jan 2019\n"
        "Certificate in Human Resources Management\n"
    )

    assert education[0]["institution"] == "University Canada West"
    assert education[0]["degree"] == "Master's in business administration"
    assert education[0]["year"] == "Sept 2023"
    assert education[1]["institution"] == "Chartered Institute of Personnel Management"
