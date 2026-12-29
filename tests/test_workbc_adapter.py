"""
Tests for scraper/workbc.py — Canada Job Bank + WorkBC adapters.

Both adapters now use different protocols:
  - Job Bank: HTML scraping (search page returns text/html)
  - WorkBC: JSON API POST to the internal Elasticsearch endpoint

These tests fully mock the network layer so no real HTTP requests are made.
"""
import logging

from scraper import runner
from scraper.normalizer import normalize_job
from scraper.workbc import scrape_jobbank, scrape_workbc
from scam.rule_filter import score_job

# ── Shared mock helpers ───────────────────────────────────────────────────────

JOBBANK_HTML = """
<!DOCTYPE html>
<html>
<body>
<article class="action-buttons" id="article-123456">
  <a class="resultJobItem" href="/jobsearch/jobposting/123456?source=searchresults">
    <h3 class="title">
      <span class="noctitle">Office Coordinator</span>
    </h3>
    <ul class="list-unstyled">
      <li class="date">May 21, 2026</li>
      <li class="business">Government Office</li>
      <li class="location"><span>Location</span>Vancouver (BC)</li>
      <li class="salary"><span>Salary</span>$30.00 hourly</li>
    </ul>
  </a>
</article>
</body>
</html>
"""

JOBBANK_DETAIL_HTML = """
<!DOCTYPE html>
<html>
<body>
<section class="job-posting-detail-requirements">
  <h3>Overview</h3>
  <p>Coordinate office records and schedules. Supervise staff.</p>
</section>
</body>
</html>
"""

WORKBC_JSON = {
    "result": [
        {
            "JobId": "abc123",
            "Title": "Office Assistant",
            "EmployerName": "WorkBC Employer",
            "City": "Victoria",
            "DatePosted": "2026-05-24T00:00:00",
            "SalarySummary": "$25.00 hourly",
        }
    ],
    "count": 1,
    "pageNumber": 1,
    "pageSize": 10,
    "textHeaders": None,
}

WORKBC_DETAIL_JSON = {
    "result": [
        {
            "JobId": "abc123",
            "Title": "Office Assistant",
            "EmployerName": "WorkBC Employer",
            "City": "Victoria",
            "Province": "BC",
            "SalarySummary": "$25.00 hourly",
            "WorkplaceType": {"Id": 0, "Description": "On-site only"},
            "HoursOfWork": {"Description": ["Full-time"]},
            "PeriodOfEmployment": {"Description": ["Permanent"]},
            "NocGroup": "Administrative officers (13100)",
            "SkillCategories": [
                {
                    "Category": {"Id": 29, "Name": "Tasks"},
                    "SkillCount": 2,
                    "Skills": [
                        "Greet clients and answer phones",
                        "Maintain filing systems",
                    ],
                }
            ],
        }
    ]
}

DAYFORCE_HTML = """
<!DOCTYPE html>
<html>
<body>
<script id="__NEXT_DATA__" type="application/json">
{
  "props": {
    "pageProps": {
      "job": {
        "jobDescription": "<p>As a Benefits Specialist, you will administer total rewards programs.</p><p><strong>Why we'll love You:</strong></p><ul><li>5+ years of progressive experience in benefits administration, total rewards, or a related HR function</li><li>Deep experience with compliance, governance, disability management, RRSP and 401(k) administration</li><li>Advanced Excel skills and HRIS systems like Dayforce</li></ul><p><strong>Once here, you'll:</strong></p><ul><li>Own end-to-end administration of Canadian and U.S. benefits programs</li><li>Support employees through onboarding, life events, disability claims, and leaves of absence</li><li>Partner with Payroll and vendors on deductions, reconciliations, vendor payments, and service delivery</li></ul>",
        "jobDescriptionFooter": "<p>You belong here. Westland values diversity and supports accommodations through recruitment.</p>"
      }
    }
  }
}
</script>
</body>
</html>
"""


class FakeResponse:
    """Simple fake HTTP response supporting both JSON and HTML returns."""

    def __init__(self, payload=None, text="", status_code=200):
        self._payload = payload
        self.text = text
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise Exception(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


class FakeJobBankSession:
    """
    Mock session for Job Bank tests.

    - First call → returns JOBBANK_HTML (search results page)
    - Subsequent calls → returns JOBBANK_DETAIL_HTML (job detail page)
    """

    def __init__(self):
        self.calls = []
        self._call_count = 0

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        self._call_count += 1
        if self._call_count == 1:
            return FakeResponse(text=JOBBANK_HTML)
        return FakeResponse(text=JOBBANK_DETAIL_HTML)

    def post(self, url, **kwargs):
        raise NotImplementedError("Job Bank adapter should not POST")


class FakeWorkBCSession:
    """
    Mock session for WorkBC tests.

    - POST calls → returns the Elasticsearch search JSON
    - GET calls → returns the job detail JSON
    """

    def __init__(self):
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append(("GET", url, kwargs))
        return FakeResponse(payload=WORKBC_DETAIL_JSON)

    def post(self, url, **kwargs):
        self.calls.append(("POST", url, kwargs))
        return FakeResponse(payload=WORKBC_JSON)


# ── Job Bank tests ─────────────────────────────────────────────────────────────

def test_scrape_jobbank_parses_html_articles():
    """scrape_jobbank extracts job cards from the HTML search results page."""
    session = FakeJobBankSession()
    rows = scrape_jobbank("office", "Vancouver, BC", results_wanted=5, session=session)

    assert len(rows) == 1
    assert rows[0]["title"] == "Office Coordinator"
    assert rows[0]["company"] == "Government Office"
    assert rows[0]["trust_source"] == "government"
    assert rows[0]["id"] == "123456"
    assert rows[0]["job_url"] == "https://www.jobbank.gc.ca/jobsearch/jobposting/123456"


def test_scrape_jobbank_fetches_description_from_detail_page():
    """scrape_jobbank does a second-stage detail fetch to get descriptions."""
    session = FakeJobBankSession()
    rows = scrape_jobbank("office", "Vancouver, BC", results_wanted=5, session=session)

    assert len(rows) == 1
    # The description should contain content from the detail page
    assert "Coordinate office records" in rows[0]["description"]
    # Should have made at least 2 HTTP calls: 1 search + 1 detail
    assert len(session.calls) >= 2


def test_scrape_jobbank_normalizes_to_standard_row():
    """Normalized Job Bank row has correct source_board and trust_source."""
    session = FakeJobBankSession()
    rows = scrape_jobbank("office", "Vancouver, BC", results_wanted=5, session=session)
    normalized = normalize_job(rows[0], "jobbank", "office", "Vancouver, BC")

    assert normalized["source_board"] == "jobbank"
    assert normalized["trust_source"] == "government"
    assert normalized["company"] == "Government Office"
    # Dedup hash is deterministic
    assert normalized["hash"] == normalize_job(rows[0], "jobbank", "office", "Vancouver, BC")["hash"]


def test_scrape_jobbank_tolerates_changed_card_classes():
    html = """
    <html><body>
      <article class="new-card">
        <a href="/jobsearch/jobposting/222333">
          <h2>Records Clerk</h2>
          <span data-employer>Public Agency</span>
          <span data-location>Location Victoria (BC)</span>
        </a>
      </article>
    </body></html>
    """
    class ChangedJobBankSession(FakeJobBankSession):
        def get(self, url, **kwargs):
            self.calls.append((url, kwargs))
            return FakeResponse(text=html if len(self.calls) == 1 else JOBBANK_DETAIL_HTML)

    session = ChangedJobBankSession()
    rows = scrape_jobbank("records", "Victoria, BC", results_wanted=5, session=session)

    assert rows[0]["title"] == "Records Clerk"
    assert rows[0]["company"] == "Public Agency"


def test_scrape_jobbank_warns_when_search_shape_changes(caplog):
    class EmptyJobBankSession(FakeJobBankSession):
        def get(self, url, **kwargs):
            self.calls.append((url, kwargs))
            return FakeResponse(text="<html><body><main>No recognized cards</main></body></html>")

    caplog.set_level(logging.WARNING, logger="scraper.workbc")
    rows = scrape_jobbank("records", "Victoria, BC", results_wanted=5, session=EmptyJobBankSession())

    assert rows == []
    assert "Job Bank search response shape may have changed" in caplog.text


# ── WorkBC tests ───────────────────────────────────────────────────────────────

def test_scrape_workbc_uses_json_api():
    """scrape_workbc POSTs to the Elasticsearch JSON API (not HTML scraping)."""
    session = FakeWorkBCSession()
    rows = scrape_workbc("office", "Victoria, BC", results_wanted=5, session=session)

    assert len(rows) == 1
    # At least one POST call to the search endpoint
    post_calls = [c for c in session.calls if c[0] == "POST"]
    assert len(post_calls) >= 1


def test_scrape_workbc_returns_correct_fields():
    """scrape_workbc extracts title, company, location, and trust_source."""
    session = FakeWorkBCSession()
    rows = scrape_workbc("office", "Victoria, BC", results_wanted=5, session=session)

    assert len(rows) == 1
    assert rows[0]["title"] == "Office Assistant"
    assert rows[0]["company"] == "WorkBC Employer"
    assert rows[0]["trust_source"] == "government"
    assert "Victoria" in rows[0]["location"]


def test_scrape_workbc_description_contains_skills():
    """scrape_workbc detail fetch builds description from SkillCategories."""
    session = FakeWorkBCSession()
    rows = scrape_workbc("office", "Victoria, BC", results_wanted=5, session=session)

    assert len(rows) == 1
    # Description should include skill categories from detail API
    assert "Tasks" in rows[0]["description"]
    assert "Greet clients" in rows[0]["description"]


def test_scrape_workbc_normalizes_to_standard_row():
    """Normalized WorkBC row has correct source_board and trust_source."""
    session = FakeWorkBCSession()
    rows = scrape_workbc("office", "Victoria, BC", results_wanted=5, session=session)
    normalized = normalize_job(rows[0], "workbc", "office", "Victoria, BC")

    assert normalized["source_board"] == "workbc"
    assert normalized["trust_source"] == "government"


def test_scrape_workbc_tolerates_nested_result_shape():
    class ChangedWorkBCSession(FakeWorkBCSession):
        def post(self, url, **kwargs):
            self.calls.append(("POST", url, kwargs))
            return FakeResponse(payload={
                "data": {
                    "jobs": [{
                        "jobId": "xyz789",
                        "title": "Records Assistant",
                        "company": "Changed Employer",
                        "city": "Surrey",
                        "datePosted": "2026-05-25T00:00:00",
                        "salarySummary": "$26.00 hourly",
                    }]
                }
            })

        def get(self, url, **kwargs):
            self.calls.append(("GET", url, kwargs))
            return FakeResponse(payload={
                "result": {
                    "SalarySummary": "$26.00 hourly",
                    "SkillCategories": [{
                        "Category": {"Name": "Tasks"},
                        "Skills": ["Maintain records"],
                    }],
                }
            })

    rows = scrape_workbc("records", "Surrey, BC", results_wanted=5, session=ChangedWorkBCSession())

    assert rows[0]["id"] == "xyz789"
    assert rows[0]["title"] == "Records Assistant"
    assert rows[0]["company"] == "Changed Employer"
    assert "Maintain records" in rows[0]["description"]


def test_scrape_workbc_uses_dayforce_external_description_when_detail_is_short():
    class DayforceWorkBCSession(FakeWorkBCSession):
        def post(self, url, **kwargs):
            self.calls.append(("POST", url, kwargs))
            payload = {
                "result": [{
                    "JobId": "34730",
                    "Title": "Benefits Specialist, People & Performance",
                    "EmployerName": "Westland Insurance",
                    "City": "Surrey",
                    "SalarySummary": "$65,600 - $82,000 annually",
                    "ExternalSource": {
                        "Source": [{
                            "Url": "https://jobs.dayforcehcm.com/en-US/westlandcorp/CANDIDATEPORTAL/jobs/34730"
                        }]
                    },
                }]
            }
            return FakeResponse(payload=payload)

        def get(self, url, **kwargs):
            self.calls.append(("GET", url, kwargs))
            if "dayforcehcm.com" in url:
                return FakeResponse(text=DAYFORCE_HTML)
            return FakeResponse(payload={
                "result": [{
                    "SalarySummary": "$65,600 - $82,000 annually",
                    "HoursOfWork": {"Description": ["Full-time"]},
                    "NocGroup": "Human resources managers (10011)",
                }]
            })

    rows = scrape_workbc("benefits specialist", "Surrey, BC", results_wanted=5, session=DayforceWorkBCSession())

    assert "5+ years of progressive experience" in rows[0]["description"]
    assert "Own end-to-end administration" in rows[0]["description"]
    assert "Human resources managers" not in rows[0]["description"]
    assert len(rows[0]["description"].split()) > 50


def test_scrape_workbc_warns_when_result_shape_changes(caplog):
    class EmptyWorkBCSession(FakeWorkBCSession):
        def post(self, url, **kwargs):
            self.calls.append(("POST", url, kwargs))
            return FakeResponse(payload={"unexpected": {"records": []}})

    caplog.set_level(logging.WARNING, logger="scraper.workbc")
    rows = scrape_workbc("records", "Surrey, BC", results_wanted=5, session=EmptyWorkBCSession())

    assert rows == []
    assert "WorkBC search response shape may have changed" in caplog.text


# ── Runner routing tests ───────────────────────────────────────────────────────

def test_runner_routes_jobbank_board(monkeypatch):
    """runner._scrape_board routes 'jobbank' to scrape_jobbank."""
    monkeypatch.setattr(
        "scraper.workbc.scrape_jobbank",
        lambda **kwargs: [{"title": "Job Bank Job"}],
    )
    rows = runner._scrape_board("jobbank", "office", "Vancouver, BC", 5, 50, None, False)
    assert rows == [{"title": "Job Bank Job"}]
    assert "jobbank" in runner.SUPPORTED_BOARDS


def test_runner_routes_workbc_board(monkeypatch):
    """runner._scrape_board routes 'workbc' to scrape_workbc."""
    monkeypatch.setattr(
        "scraper.workbc.scrape_workbc",
        lambda **kwargs: [{"title": "WorkBC Job"}],
    )
    rows = runner._scrape_board("workbc", "office", "Vancouver, BC", 5, 50, None, False)
    assert rows == [{"title": "WorkBC Job"}]
    assert "workbc" in runner.SUPPORTED_BOARDS


# ── Trust source / scam scoring tests ─────────────────────────────────────────

def test_government_trust_lowers_rule_prior():
    """Government-sourced jobs get a -0.1 prior deduction in the rule scorer."""
    commercial = {"title": "Clerk", "company": "", "location": "Vancouver, BC", "description_len": 10}
    government = {**commercial, "trust_source": "government"}

    assert score_job(government)["score"] < score_job(commercial)["score"]
