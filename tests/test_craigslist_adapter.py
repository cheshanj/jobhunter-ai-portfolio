import sys
import types
from io import BytesIO

from scraper import craigslist_adapter
from scraper import runner


def test_craigslist_site_for_bc_locations():
    assert craigslist_adapter.craigslist_site_for_location("Vancouver, BC") == "vancouver"
    assert craigslist_adapter.craigslist_site_for_location("Mission, BC") == "abbotsford"
    assert craigslist_adapter.craigslist_site_for_location("Unknown, BC") == "vancouver"


def test_scrape_craigslist_normalizes_detail_rows(monkeypatch):
    class FakeJobsQuery:
        def search_detail(self, limit, include_body):
            assert limit == 2
            assert include_body is True
            return [
                {
                    "id": "123",
                    "title": "Office Assistant",
                    "neighborhood": "Mission",
                    "last_updated": "2026-05-22 10:00",
                    "url": "https://vancouver.craigslist.org/test/123.html",
                    "body": "Manage records and scheduling.",
                }
            ]

    fake_module = types.SimpleNamespace(jobs=lambda site, query: FakeJobsQuery())
    monkeypatch.setitem(sys.modules, "pycraigslist", fake_module)

    rows = craigslist_adapter.scrape_craigslist("office assistant", "Mission, BC", 2)

    assert rows == [
        {
            "title": "Office Assistant",
            "company": None,
            "location": "Mission",
            "description": "Manage records and scheduling.",
            "date_posted": "2026-05-22 10:00",
            "job_url": "https://vancouver.craigslist.org/test/123.html",
            "id": "123",
            "is_remote": False,
        }
    ]


def test_runner_supports_craigslist_board(monkeypatch):
    monkeypatch.setattr(
        runner,
        "_scrape_board",
        lambda **kwargs: [{"title": "Craigslist Job"}] if kwargs["board"] == "craigslist" else [],
    )

    rows, used_location = runner._scrape_board_with_fallbacks(
        board="craigslist",
        keywords="office manager",
        location="Mission, BC",
        results_wanted=5,
        radius_km=50,
        job_type=None,
        is_remote=False,
    )

    assert rows == [{"title": "Craigslist Job"}]
    assert used_location == "Mission, BC"


def test_scrape_craigslist_uses_json_when_pycraigslist_missing(monkeypatch):
    import json as _json

    monkeypatch.setenv("CRAIGSLIST_FLARESOLVERR_URL", "")

    payload = _json.dumps([
        [
            {
                "PostingID": 1234567890,
                "PostingTitle": "Office Coordinator",
                "PostingURL": "https://vancouver.craigslist.org/van/ofc/d/test/1234567890.html",
                "PostedDate": 1748000000,
                "CategoryID": 12,
            }
        ],
        {"baseurl": "//vancouver.craigslist.org", "geocoded": 1},
    ]).encode()

    class FakeHeaders:
        def get(self, key, default=""):
            return default

    class FakeResponse(BytesIO):
        headers = FakeHeaders()

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    monkeypatch.delitem(sys.modules, "pycraigslist", raising=False)
    monkeypatch.setattr(
        craigslist_adapter.urllib.request,
        "urlopen",
        lambda request, timeout: FakeResponse(payload),
    )

    rows = craigslist_adapter.scrape_craigslist("office", "Vancouver, BC", 1)

    assert rows[0]["title"] == "Office Coordinator"
    assert rows[0]["job_url"].startswith("https://vancouver.craigslist.org/")
    assert rows[0]["id"] == "1234567890"


def test_craigslist_json_can_use_configured_proxy(monkeypatch):
    payload = b'[[], {"baseurl": "//vancouver.craigslist.org"}]'
    opened = {}

    monkeypatch.setenv("CRAIGSLIST_FLARESOLVERR_URL", "")

    class FakeHeaders:
        def get(self, key, default=""):
            return default

    class FakeResponse(BytesIO):
        headers = FakeHeaders()

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    class FakeOpener:
        def open(self, request, timeout):
            opened["url"] = request.full_url
            opened["timeout"] = timeout
            return FakeResponse(payload)

    monkeypatch.setenv("CRAIGSLIST_PROXY_URL", "http://127.0.0.1:8888")
    monkeypatch.setattr(craigslist_adapter.urllib.request, "build_opener", lambda handler: FakeOpener())

    rows = craigslist_adapter._scrape_craigslist_json("office", "Vancouver, BC", 1)

    assert rows == []
    assert opened["url"].startswith("https://vancouver.craigslist.org/jsonsearch/jjj/")
    assert opened["timeout"] == 20


def test_craigslist_json_can_use_flaresolverr(monkeypatch):
    import json as _json

    craigslist_payload = _json.dumps([
        [
            {
                "PostingID": 2468,
                "PostingTitle": "Records Assistant",
                "PostingURL": "https://vancouver.craigslist.org/van/ofc/d/test/2468.html",
                "PostedDate": 1748000000,
            }
        ],
        {"baseurl": "//vancouver.craigslist.org"},
    ])
    flaresolverr_payload = _json.dumps({
        "status": "ok",
        "solution": {"response": craigslist_payload},
    }).encode()
    sent = {}

    class FakeResponse(BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    def fake_urlopen(request, timeout):
        sent["url"] = request.full_url
        sent["body"] = _json.loads(request.data.decode())
        sent["timeout"] = timeout
        return FakeResponse(flaresolverr_payload)

    monkeypatch.setenv("CRAIGSLIST_FLARESOLVERR_URL", "http://127.0.0.1:8191")
    monkeypatch.setenv("CRAIGSLIST_PROXY_URL", "http://127.0.0.1:8888")
    monkeypatch.setattr(craigslist_adapter.urllib.request, "urlopen", fake_urlopen)

    rows = craigslist_adapter._scrape_craigslist_json("records", "Vancouver, BC", 1)

    assert rows[0]["title"] == "Records Assistant"
    assert sent["url"] == "http://127.0.0.1:8191/v1"
    assert sent["body"]["cmd"] == "request.get"
    assert sent["body"]["proxy"]["url"] == "http://127.0.0.1:8888"


def test_craigslist_json_decodes_flaresolverr_browser_wrapper():
    from scraper.craigslist_adapter import _decode_json_search_payload

    wrapped = b'<html><body><pre>[[{"PostingID": 42}], {"count": 1}]</pre></body></html>'

    payload = _decode_json_search_payload(wrapped)

    assert payload[0][0]["PostingID"] == 42
