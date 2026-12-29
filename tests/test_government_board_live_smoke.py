"""Opt-in live smoke tests for government job board adapters.

Run with RUN_LIVE_GOV_BOARD_SMOKE=1 when checking current public site shapes.
"""
from __future__ import annotations

import os

import pytest

from scraper.workbc import scrape_jobbank, scrape_workbc


pytestmark = pytest.mark.skipif(
    os.getenv("RUN_LIVE_GOV_BOARD_SMOKE") != "1",
    reason="Set RUN_LIVE_GOV_BOARD_SMOKE=1 to hit public Job Bank and WorkBC sites.",
)


@pytest.mark.parametrize(
    ("board", "scraper"),
    [
        ("jobbank", scrape_jobbank),
        ("workbc", scrape_workbc),
    ],
)
def test_live_government_board_smoke(board, scraper):
    rows = scraper("office", "Vancouver, BC", results_wanted=2)

    assert rows, f"{board} returned no rows"
    first = rows[0]
    assert first["title"]
    assert first["company"]
    assert first["location"]
    assert first["description"]
    assert first["job_url"].startswith("http")
    assert first["trust_source"] == "government"
