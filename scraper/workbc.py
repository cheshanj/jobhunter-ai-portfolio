"""Custom government job board adapters for Canada Job Bank and WorkBC."""
import logging
import json
import re
from html import unescape
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

JOBBANK_URL = "https://www.jobbank.gc.ca/jobsearch/jobsearch"
WORKBC_SEARCH_URL = "https://workbc-jb.a55eb5-prod.stratus.cloud.gov.bc.ca/api/Search/JobSearch"
WORKBC_DETAIL_URL = "https://workbc-jb.a55eb5-prod.stratus.cloud.gov.bc.ca/api/Search/GetJobDetail"
HEADERS = {"User-Agent": "JobHunterAI/1.0 (+local personal job search)"}
MIN_RELIABLE_DESCRIPTION_WORDS = 50
_HTML_PARSER = "html.parser"
_JOBBANK_SOURCE = "Job Bank search"


def _clean_text(value) -> str:
    """Return whitespace-normalized text with HTML tags stripped."""
    text = re.sub(r"<br\s*/?>", "\n", str(value or ""), flags=re.IGNORECASE)
    text = re.sub(r"</(p|div|li|h[1-6]|ul|ol)>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", unescape(text)).strip()


def _word_count(text: str) -> int:
    """Return a rough word count used to decide whether detail text is reliable."""
    return len((text or "").split())


def _is_supported_external_detail_url(url: str) -> bool:
    """Return True for external ATS pages we can parse without browser automation."""
    host = urlparse(url or "").netloc.lower()
    return host.endswith("dayforcehcm.com")


def _find_nested_values(data, keys: set[str]) -> list[str]:
    """Collect string values for matching keys from nested JSON-like data."""
    values: list[str] = []
    if isinstance(data, dict):
        for key, value in data.items():
            if key in keys and isinstance(value, str):
                values.append(value)
            else:
                values.extend(_find_nested_values(value, keys))
    elif isinstance(data, list):
        for item in data:
            values.extend(_find_nested_values(item, keys))
    return values


def _extract_dayforce_description(html: str) -> str:
    """Extract Dayforce description fields from the server-rendered Next.js payload."""
    soup = BeautifulSoup(html, _HTML_PARSER)
    data_el = soup.find("script", id="__NEXT_DATA__")
    if not data_el or not data_el.string:
        return ""
    try:
        payload = json.loads(data_el.string)
    except json.JSONDecodeError:
        return ""
    parts = _find_nested_values(payload, {"jobDescription", "jobDescriptionFooter"})
    return "\n\n".join(_clean_text(part) for part in parts if _clean_text(part))


def _fetch_external_description(url: str, session) -> str:
    """Fetch a supported external posting page and extract its full description."""
    if not _is_supported_external_detail_url(url):
        return ""
    try:
        resp = session.get(url, headers=HEADERS, timeout=10)
        if resp.status_code != 200:
            return ""
        description = _extract_dayforce_description(resp.text)
        if not description:
            _warn_shape_change("External detail", f"missing Dayforce description payload for {url}")
        return description
    except Exception as exc:
        logger.warning("Failed to fetch external description for %s: %s", url, exc)
    return ""


def _first_value(data: dict, keys: tuple[str, ...], default=""):
    """Return the first non-empty value from possible upstream field names."""
    for key in keys:
        value = data.get(key)
        if value not in (None, "", []):
            return value
    return default


def _result_items(payload) -> list:
    """Normalize common API result shapes to a list."""
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("result", "results", "items", "Jobs", "jobs", "data"):
            value = payload.get(key)
            if isinstance(value, list):
                return value
            if isinstance(value, dict):
                nested = _result_items(value)
                if nested:
                    return nested
                if key.lower() == "result":
                    return [value]
    return []


def _warn_shape_change(source: str, detail: str) -> None:
    """Log a consistent warning when an upstream board shape drifts."""
    logger.warning("%s response shape may have changed: %s", source, detail)


# ── Canada Job Bank ────────────────────────────────────────────────────────────

def _fetch_jobbank_description(job_id: str, session) -> str:
    """
    Fetch the full job detail page for a Job Bank posting and extract
    the requirements/description section.

    Returns an empty string on any failure.
    """
    url = f"https://www.jobbank.gc.ca/jobsearch/jobposting/{job_id}"
    try:
        resp = session.get(url, headers=HEADERS, timeout=10)
        if resp.status_code != 200:
            return ""
        soup = BeautifulSoup(resp.text, _HTML_PARSER)
        # Primary section: Requirements panel contains Tasks, Education, etc.
        req_el = soup.select_one(".job-posting-detail-requirements")
        if req_el:
            return _clean_text(req_el.get_text(" "))
        # Fallback: broader body element
        body_el = soup.select_one(".job-posting-details-body")
        if body_el:
            return _clean_text(body_el.get_text(" "))
        _warn_shape_change("Job Bank detail", f"missing description selectors for job {job_id}")
    except Exception as exc:
        logger.warning("Failed to fetch Job Bank description for %s: %s", job_id, exc)
    return ""


def scrape_jobbank(
    keywords: str,
    location: str,
    results_wanted: int = 50,
    radius_km: int = 50,
    session=None,
) -> list[dict]:
    """
    Fetch Canada Job Bank jobs by parsing the HTML search results page.

    The search endpoint returns HTML (not JSON), so we scrape article cards
    and do a second-stage detail fetch per job to obtain full descriptions.
    """
    client = session or requests
    response = client.get(
        JOBBANK_URL,
        params={
            "searchstring": keywords,
            "locationstring": location,
            "distance": radius_km,
            "filt_lang": "E",
        },
        headers=HEADERS,
        timeout=20,
    )
    response.raise_for_status()

    soup = BeautifulSoup(response.text, _HTML_PARSER)
    articles = soup.select("article.action-buttons")
    if not articles:
        articles = [
            article for article in soup.select("article, .resultJobItem")
            if article.select_one("a[href*='/jobposting/']") or article.name == "a"
        ]
    if not articles:
        _warn_shape_change(_JOBBANK_SOURCE, "no job cards found with known selectors")

    rows = []
    missing_field_warnings = set()
    for art in articles[:results_wanted]:
        link_el = art.select_one("a.resultJobItem") or art.select_one("a[href*='/jobposting/']")
        if art.name == "a" and "/jobposting/" in (art.get("href") or ""):
            link_el = art
        if not link_el:
            _warn_shape_change(_JOBBANK_SOURCE, "job card missing posting link")
            continue

        href = link_el.get("href", "")
        job_id_match = re.search(r"/jobposting/(\d+)", href)
        job_id = job_id_match.group(1) if job_id_match else ""
        url = (
            f"https://www.jobbank.gc.ca/jobsearch/jobposting/{job_id}"
            if job_id
            else urljoin(JOBBANK_URL, href)
        )

        title_el = link_el.select_one(".noctitle, [data-job-title], h3, h2")
        title = _clean_text(title_el.get_text(" ")) if title_el else _clean_text(link_el.get_text(" "))
        if not title and "title" not in missing_field_warnings:
            missing_field_warnings.add("title")
            _warn_shape_change(_JOBBANK_SOURCE, "job card missing title")

        business_el = link_el.select_one("li.business, .business, [data-employer]")
        company = _clean_text(business_el.get_text(" ")) if business_el else ""
        if not company and "company" not in missing_field_warnings:
            missing_field_warnings.add("company")
            _warn_shape_change(_JOBBANK_SOURCE, "job card missing employer/company")

        location_el = link_el.select_one("li.location, .location, [data-location]")
        loc_str = ""
        if location_el:
            loc_str = _clean_text(location_el.get_text(" ")).replace("Location", "").strip()
        elif "location" not in missing_field_warnings:
            missing_field_warnings.add("location")
            _warn_shape_change(_JOBBANK_SOURCE, "job card missing location")

        salary_el = link_el.select_one("li.salary, .salary, [data-salary]")
        salary_str = ""
        if salary_el:
            salary_str = _clean_text(salary_el.get_text(" ")).replace("Salary", "").strip()

        date_el = link_el.select_one("li.date, .date, time")
        date_str = _clean_text(date_el.get_text(" ")) if date_el else ""

        # Second-stage fetch: get full description from the job detail page
        description = _fetch_jobbank_description(job_id, client) if job_id else ""
        if description and salary_str:
            description = f"Salary: {salary_str}\n\n{description}"

        rows.append({
            "title": title,
            "company": company,
            "location": loc_str,
            "description": description,
            "date_posted": date_str,
            "job_url": url,
            "id": job_id,
            "trust_source": "government",
        })

    return [row for row in rows if row.get("title")]


# ── WorkBC ─────────────────────────────────────────────────────────────────────

def _build_workbc_payload(
    keywords: str,
    results_wanted: int,
    radius_km: int,
) -> dict:
    """
    Build the complete 60-field Elasticsearch search payload expected by the
    WorkBC .NET Core API (Kestrel / ASP.NET model binding).

    We discovered this payload by reverse-engineering the production Angular
    bundle at workbc-jb.a55eb5-prod.stratus.cloud.gov.bc.ca.
    """
    return {
        "Page": 1,
        "PageSize": results_wanted,
        "SalaryBracket1": False,
        "SalaryBracket2": False,
        "SalaryBracket3": False,
        "SalaryBracket4": False,
        "SalaryBracket5": False,
        "SalaryBracket6": False,
        "SalaryMin": "",
        "SalaryMax": "",
        "SearchSalaryUnknown": False,
        "Keyword": keywords,
        "StartDate": None,
        "EndDate": None,
        "SearchInField": "all",
        "SearchJobTypeFullTime": False,
        "SearchJobTypePartTime": False,
        "SearchJobTypeLeadingToFullTime": False,
        "SearchJobTypePermanent": False,
        "SearchJobTypeTemporary": False,
        "SearchJobTypeCasual": False,
        "SearchJobTypeSeasonal": False,
        "SearchJobTypeDay": False,
        "SearchJobTypeEarly": False,
        "SearchJobTypeEvening": False,
        "SearchJobTypeFlexible": False,
        "SearchJobTypeMorning": False,
        "SearchJobTypeNight": False,
        "SearchJobTypeOnCall": False,
        "SearchJobTypeOvertime": False,
        "SearchJobTypeShift": False,
        "SearchJobTypeTbd": False,
        "SearchJobTypeWeekend": False,
        "SearchJobTypeOnSite": False,
        "SearchJobTypeHybrid": False,
        "SearchJobTypeTravelling": False,
        "SearchJobTypeVirtual": False,
        "SearchDateSelection": 0,
        "SearchJobEducationLevel": [],
        "SalaryType": 4,
        "SearchLocationDistance": radius_km,
        "SearchLocations": [],
        "SearchSalaryConditions": [],
        "SortOrder": 11,
        "SearchIndustry": [],
        "SearchIsApprentice": False,
        "SearchIsVeterans": False,
        "SearchIsIndigenous": False,
        "SearchIsMatureWorkers": False,
        "SearchIsNewcomers": False,
        "SearchIsPeopleWithDisabilities": False,
        "SearchIsStudents": False,
        "SearchIsVisibleMinority": False,
        "SearchIsYouth": False,
        "SearchIsPostingsInEnglish": True,
        "SearchIsPostingsInEnglishAndFrench": False,
        "NocCode": "",
        "SearchNocField": "",
        "SearchJobSource": "0",
        "SearchExcludePlacementAgencyJobs": False,
    }


def _build_workbc_desc_parts(job_detail: dict) -> list[str]:
    """Assemble description lines from a WorkBC detail payload dict."""
    parts: list[str] = []

    salary_summary = job_detail.get("SalarySummary")
    if salary_summary:
        parts.append(f"Salary: {salary_summary}")

    wp_type = (job_detail.get("WorkplaceType") or {}).get("Description")
    if wp_type:
        parts.append(f"Workplace Type: {wp_type}")

    hours_of_work = (job_detail.get("HoursOfWork") or {}).get("Description") or []
    if hours_of_work:
        parts.append(f"Hours of Work: {', '.join(hours_of_work)}")

    period = (job_detail.get("PeriodOfEmployment") or {}).get("Description") or []
    if period:
        parts.append(f"Period of Employment: {', '.join(period)}")

    noc_group = job_detail.get("NocGroup")
    if noc_group:
        parts.append(f"NOC Group: {noc_group}")

    for cat in job_detail.get("SkillCategories") or []:
        cat_name = (cat.get("Category") or {}).get("Name")
        skills = cat.get("Skills") or []
        if cat_name and skills:
            parts.append(f"\n{cat_name}:")
            for skill in skills:
                parts.append(f" - {_clean_text(skill)}")

    return parts


def _fetch_workbc_description(job_id: str, session) -> str:
    """
    Fetch the WorkBC job detail API for a single job and reconstruct a
    structured description from the SkillCategories list.

    Returns an empty string on any failure.
    """
    try:
        resp = session.get(
            WORKBC_DETAIL_URL,
            headers=HEADERS,
            params={"jobId": job_id, "language": "en", "isToggle": "false"},
            timeout=10,
        )
        if resp.status_code != 200:
            return ""
        data = resp.json()
        details = _result_items(data)
        fallback = data if isinstance(data, dict) else {}
        job_detail = details[0] if details else fallback
        if not job_detail:
            _warn_shape_change("WorkBC detail", f"empty detail payload for job {job_id}")
            return ""
        desc_parts = _build_workbc_desc_parts(job_detail)
        if not desc_parts:
            _warn_shape_change("WorkBC detail", f"missing known detail fields for job {job_id}")
        return "\n".join(desc_parts)
    except Exception as exc:
        logger.warning("Failed to fetch WorkBC detail for %s: %s", job_id, exc)
    return ""


def scrape_workbc(
    keywords: str,
    location: str,
    results_wanted: int = 50,
    radius_km: int = 50,
    session=None,
) -> list[dict]:
    """
    Fetch WorkBC jobs via the internal .NET Core / Elasticsearch JSON API.

    WorkBC is an Angular SPA that does not render jobs in static HTML.
    We POST directly to the backend API and do a second-stage detail fetch
    per job to get full skill/requirement descriptions.
    """
    client = session or requests
    json_headers = {**HEADERS, "Content-Type": "application/json"}
    payload = _build_workbc_payload(keywords, results_wanted, radius_km)

    response = client.post(
        WORKBC_SEARCH_URL,
        headers=json_headers,
        json=payload,
        timeout=20,
    )
    response.raise_for_status()
    data = response.json()

    raw_results = _result_items(data)
    if not raw_results:
        _warn_shape_change("WorkBC search", f"no result list found in payload keys {list(data) if isinstance(data, dict) else type(data).__name__}")
    rows = []
    missing_field_warnings = set()

    for item in raw_results:
        job_id = str(_first_value(item, ("JobId", "jobId", "id", "ID")) or "")
        title = _first_value(item, ("Title", "title", "JobTitle", "jobTitle"))
        company = _first_value(item, ("EmployerName", "employerName", "Company", "company"))
        city = _first_value(item, ("City", "city", "Location", "location"))
        for field_name, value in (("id", job_id), ("title", title), ("company", company), ("city", city)):
            if not value and field_name not in missing_field_warnings:
                missing_field_warnings.add(field_name)
                _warn_shape_change("WorkBC search", f"result item missing {field_name}")

        # Prefer external source URL (from external job boards aggregated on WorkBC)
        url = f"https://www.workbc.ca/jobs-careers/find-jobs/jobs/{job_id}"
        ext_source = item.get("ExternalSource") or item.get("externalSource") or {}
        ext_links = ext_source.get("Source") or ext_source.get("source") or []
        if ext_links and ext_links[0].get("Url"):
            url = ext_links[0]["Url"]

        date_posted = _first_value(item, ("DatePosted", "datePosted", "PostedDate", "postedDate"))

        # Second-stage: fetch rich description from detail API
        description = _fetch_workbc_description(job_id, client) if job_id else ""
        # Fallback to salary summary if detail fetch returned nothing
        salary_summary = _first_value(item, ("SalarySummary", "salarySummary"))
        if _word_count(description) < MIN_RELIABLE_DESCRIPTION_WORDS:
            external_description = _fetch_external_description(url, client)
            if _word_count(external_description) > _word_count(description):
                description = external_description
                if salary_summary:
                    description = f"Salary: {salary_summary}\n\n{description}"
        if not description and salary_summary:
            description = f"Salary: {salary_summary}"

        rows.append({
            "title": _clean_text(title),
            "company": _clean_text(company),
            "location": f"{city}, BC" if city else "BC",
            "description": description,
            "date_posted": date_posted,
            "job_url": url,
            "id": job_id,
            "trust_source": "government",
        })

    return [row for row in rows if row.get("title")]
