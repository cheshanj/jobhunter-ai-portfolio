from scraper import runner


def test_location_fallbacks_expand_bc_locations():
    assert runner._location_fallbacks("Mission, BC") == [
        "Mission, BC",
        "Mission, British Columbia",
        "Mission",
        "British Columbia",
        "Canada",
    ]


def test_glassdoor_uses_location_fallback_until_rows(monkeypatch):
    attempts = []

    def fake_scrape(**kwargs):
        attempts.append(kwargs["location"])
        if kwargs["location"] == "Mission, British Columbia":
            return [{"title": "Office Manager"}]
        return []

    monkeypatch.setattr(runner, "_scrape_board", fake_scrape)

    rows, used_location = runner._scrape_board_with_fallbacks(
        board="glassdoor",
        keywords="office manager",
        location="Mission, BC",
        results_wanted=5,
        radius_km=50,
        job_type=None,
        is_remote=False,
    )

    assert rows == [{"title": "Office Manager"}]
    assert used_location == "Mission, British Columbia"
    assert attempts == ["Mission, BC", "Mission, British Columbia"]


def test_glassdoor_location_attempts_are_limited(monkeypatch):
    attempts = []

    def fake_scrape(**kwargs):
        attempts.append(kwargs["location"])
        return []

    monkeypatch.setattr(runner, "_scrape_board", fake_scrape)

    rows, used_location = runner._scrape_board_with_fallbacks(
        board="glassdoor",
        keywords="office manager",
        location="Mission, BC",
        results_wanted=5,
        radius_km=50,
        job_type=None,
        is_remote=False,
    )

    assert rows == []
    assert used_location == "Mission, British Columbia"
    assert attempts == ["Mission, BC", "Mission, British Columbia"]


def test_jobspy_kwargs_only_country_scope_indeed_and_glassdoor():
    common = {
        "keywords": "office manager",
        "location": "Mission, BC",
        "results_wanted": 5,
        "radius_km": 50,
        "job_type": None,
        "is_remote": False,
        "country_indeed": "Canada",
    }

    indeed_kwargs = runner._jobspy_kwargs(board="indeed", **common)
    glassdoor_kwargs = runner._jobspy_kwargs(board="glassdoor", **common)
    linkedin_kwargs = runner._jobspy_kwargs(board="linkedin", **common)
    zip_kwargs = runner._jobspy_kwargs(board="zip_recruiter", **common)

    assert indeed_kwargs["country_indeed"] == "Canada"
    assert glassdoor_kwargs["country_indeed"] == "Canada"
    assert "country_indeed" not in linkedin_kwargs
    assert "country_indeed" not in zip_kwargs


def test_craigslist_is_supported_as_special_adapter_board():
    assert runner.SUPPORTED_BOARDS["craigslist"] == "craigslist"
