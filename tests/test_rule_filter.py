import pytest

from scam import rule_filter


def _job(**overrides):
    job = {
        "id": 1,
        "title": "Software Developer",
        "company": "Example Co",
        "location": "Vancouver, BC",
        "description": " ".join(["Build reliable Python services."] * 20),
        "description_len": 80,
        "salary_min": None,
        "salary_max": None,
        "salary_interval": "yearly",
    }
    job.update(overrides)
    return job


def test_score_job_flags_obvious_scam_with_reasons():
    result = rule_filter.score_job(
        _job(
            company=None,
            location=None,
            description="Send your SIN to recruiter@gmail.com.",
            description_len=6,
        )
    )

    assert result["flag"] is True
    assert result["score"] == 1.0
    assert result["layer"] == "rule"
    assert "No company name provided" in result["reasons"]
    assert any("Description suspiciously short" in reason for reason in result["reasons"])
    assert any("sensitive information" in reason for reason in result["reasons"])
    assert any("personal email domain" in reason for reason in result["reasons"])


def test_score_job_keeps_legitimate_listing_clean():
    result = rule_filter.score_job(_job())

    assert result == {
        "score": 0.0,
        "flag": False,
        "reasons": [],
        "layer": "rule",
    }
    assert rule_filter.needs_ml(result) is True


def test_salary_rule_flags_high_non_executive_salary_but_not_director():
    non_exec = rule_filter.score_job(
        _job(title="Junior Analyst", salary_max=225_000, salary_interval="yearly")
    )
    director = rule_filter.score_job(
        _job(title="Director of Engineering", salary_max=225_000, salary_interval="yearly")
    )

    assert non_exec["score"] == pytest.approx(0.2)
    assert any("Salary unrealistically high" in reason for reason in non_exec["reasons"])
    assert director["score"] == 0.0


@pytest.mark.parametrize(
    ("rule_score", "ml_result", "expected"),
    [
        (0.3, {"score": 0.4}, True),
        (0.59, {"score": 0.69}, True),
        (0.2, {"score": 0.5}, False),
        (0.4, {"score": 0.8}, False),
        (0.4, None, True),
        (0.2, None, False),
    ],
)
def test_needs_llm_only_for_borderline_rule_and_ml_scores(rule_score, ml_result, expected):
    rule_result = {"score": rule_score, "flag": rule_score >= 0.6}

    assert rule_filter.needs_llm(rule_result, ml_result) is expected
