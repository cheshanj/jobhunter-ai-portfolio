from relevance import scorer


def test_auth_failure_disables_relevance_llm(monkeypatch):
    """An invalid Anthropic key should not spam LLM calls during scraping."""
    calls = {"count": 0}

    class FakeMessages:
        def create(self, **kwargs):
            calls["count"] += 1
            raise Exception("Error code: 401 - authentication_error invalid x-api-key")

    class FakeClient:
        messages = FakeMessages()

    monkeypatch.setenv("ANTHROPIC_API_KEY", "bad-key")
    monkeypatch.setattr(scorer, "_client", FakeClient())
    monkeypatch.setattr(scorer, "_disabled_reason", None)

    job = {
        "id": 1,
        "title": "Office Coordinator",
        "description": "Coordinate staff schedules and payroll for clinic operations.",
    }

    first = scorer.score_relevance(job, "office manager")
    second = scorer.score_relevance(job, "office manager")

    assert first["layer"] == "local"
    assert second["layer"] == "local"
    assert calls["count"] == 1
    assert scorer.is_available() is False


def test_hr_profile_keeps_abbreviation_and_rejects_generic_assistant():
    job = {
        "title": "Warehouse Assistant",
        "description": "Pack orders, move inventory, and support shipping operations.",
    }

    result = scorer.score_relevance(job, "HR manager, HR, HR Assistant, Human Resources")

    assert result["relevant"] is False
    assert result["score"] <= 0.28
    assert "generic" in result["reason"].lower()


def test_hr_profile_accepts_human_resources_roles_without_llm(monkeypatch):
    monkeypatch.setattr(scorer, "_disabled_reason", "test-disable-llm")
    job = {
        "title": "Human Resources Assistant",
        "description": "Maintain employee records, support recruiting, and coordinate onboarding.",
    }

    result = scorer.score_relevance(job, "HR manager, HR, HR Assistant, Human Resources")

    assert result["relevant"] is True
    assert result["score"] >= 0.55
    assert result["layer"] in {"fast", "local"}
