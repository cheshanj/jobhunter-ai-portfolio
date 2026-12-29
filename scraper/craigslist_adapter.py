"""Optional Craigslist scraper using pycraigslist."""

import html
import json
import logging
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from config import get_settings

logger = logging.getLogger(__name__)

# Full browser-like headers — Cloudflare drops requests missing these.
_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-CA,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Cache-Control": "no-cache",
}


LOCATION_SITE_MAP = {
    "abbotsford": "abbotsford",
    "burnaby": "vancouver",
    "coquitlam": "vancouver",
    "delta": "vancouver",
    "langley": "vancouver",
    "maple ridge": "vancouver",
    "mission": "abbotsford",
    "new westminster": "vancouver",
    "richmond": "vancouver",
    "surrey": "vancouver",
    "vancouver": "vancouver",
}


def craigslist_site_for_location(location: str) -> str:
    """Map a Canadian search location to a Craigslist site key."""
    city = (location or "").split(",", 1)[0].strip().lower()
    return LOCATION_SITE_MAP.get(city, "vancouver")


def _normalize_row(row: dict, fallback_location: str) -> dict:
    """Convert a pycraigslist row into a JobSpy-like dict for the normalizer."""
    body = row.get("body") or row.get("description") or ""
    neighborhood = row.get("neighborhood") or ""
    location = neighborhood or fallback_location
    return {
        "title": row.get("title"),
        "company": None,
        "location": location,
        "description": body,
        "date_posted": row.get("last_updated"),
        "job_url": row.get("url"),
        "id": row.get("id"),
        "is_remote": "remote" in f"{row.get('title', '')} {body}".lower(),
    }


def _json_search_url(site: str, keywords: str) -> str:
    """Build a Craigslist jobs JSON search URL."""
    query = urllib.parse.urlencode({"query": keywords})
    return f"https://{site}.craigslist.org/jsonsearch/jjj/?{query}"


def _craigslist_proxy_url() -> str:
    """Return optional Craigslist proxy URL from env."""
    return get_settings().craigslist_proxy_url.strip()


def _flaresolverr_url() -> str:
    """Return optional FlareSolverr endpoint from env."""
    return get_settings().craigslist_flaresolverr_url.strip().rstrip("/")


def _open_url(request: urllib.request.Request, timeout: int):
    """Open a request, optionally routing Craigslist traffic through a proxy."""
    proxy_url = _craigslist_proxy_url()
    if not proxy_url:
        return urllib.request.urlopen(request, timeout=timeout)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({
        "http": proxy_url,
        "https": proxy_url,
    }))
    return opener.open(request, timeout=timeout)


def _fetch_via_flaresolverr(url: str) -> bytes:
    """Fetch a URL through an optional FlareSolverr instance."""
    endpoint = _flaresolverr_url()
    if not endpoint:
        raise RuntimeError("CRAIGSLIST_FLARESOLVERR_URL is not configured")

    payload: dict = {
        "cmd": "request.get",
        "url": url,
        "maxTimeout": get_settings().craigslist_flaresolverr_timeout_ms,
    }
    proxy_url = _craigslist_proxy_url()
    if proxy_url:
        payload["proxy"] = {"url": proxy_url}

    req = urllib.request.Request(
        f"{endpoint}/v1",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=70) as resp:
        data = json.loads(resp.read())

    solution = data.get("solution") or {}
    response_text = solution.get("response")
    if not response_text:
        raise RuntimeError(data.get("message") or "FlareSolverr returned no response body")
    return response_text.encode("utf-8")


def _fetch_with_retry(url: str, retries: int = 3, backoff: float = 4.0) -> bytes:
    """GET a URL with browser-like headers and simple exponential backoff."""
    if _flaresolverr_url():
        logger.info("Fetching Craigslist through FlareSolverr at %s", _flaresolverr_url())
        return _fetch_via_flaresolverr(url)

    last_exc: Exception | None = None
    for attempt in range(retries):
        if attempt:
            time.sleep(backoff * attempt)
        try:
            req = urllib.request.Request(url, headers=_BROWSER_HEADERS)
            with _open_url(req, timeout=20) as resp:
                data = resp.read()
                headers = getattr(resp, "headers", {})
            # Decompress if the server honoured Accept-Encoding
            encoding = headers.get("Content-Encoding", "")
            if encoding == "gzip":
                import gzip
                data = gzip.decompress(data)
            elif encoding == "br":
                try:
                    import brotli
                    data = brotli.decompress(data)
                except ImportError:
                    pass  # brotli not installed — data already raw
            return data
        except urllib.error.HTTPError as exc:
            last_exc = exc
            logger.warning("Craigslist RSS HTTP %s on attempt %d: %s", exc.code, attempt + 1, url)
            if exc.code in (403, 429):
                # Cloudflare / rate-limit — back off longer
                time.sleep(backoff * (attempt + 2))
        except Exception as exc:
            last_exc = exc
            logger.warning("Craigslist RSS request failed (attempt %d): %s", attempt + 1, exc)
    raise last_exc or RuntimeError("All retries exhausted")


def _scrape_craigslist_json(keywords: str, location: str, results_wanted: int) -> list[dict]:
    """Fallback Craigslist scraper using the public JSON search endpoint."""
    site = craigslist_site_for_location(location)
    data = _fetch_with_retry(_json_search_url(site, keywords))

    # Response is [list_of_items, metadata_dict]
    payload = _decode_json_search_payload(data)
    items = payload[0] if payload and isinstance(payload[0], list) else []

    rows = []
    for item in items:
        # Skip geo-clusters — they have no direct title or URL
        if "GeoCluster" in item and "PostingTitle" not in item:
            continue
        url = item.get("PostingURL", "")
        posting_id = str(item.get("PostingID", "")) or url.rstrip("/").split("/")[-1].split(".")[0]
        rows.append(_normalize_row({
            "id": posting_id,
            "title": item.get("PostingTitle", ""),
            "url": url,
            "last_updated": str(item.get("PostedDate", "")),
            "body": "",
        }, location))
        if len(rows) >= results_wanted:
            break
    return rows


def _decode_json_search_payload(data: bytes) -> list:
    """Decode Craigslist JSON, including Chromium's HTML ``<pre>`` wrapper.

    FlareSolverr loads JSON endpoints in Chromium. Chromium renders a JSON response
    as a minimal HTML document containing the original body in a ``<pre>`` element,
    so accepting only raw JSON breaks an otherwise successful solver response.
    """
    text = data.decode("utf-8", errors="replace").strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError as raw_error:
        match = re.search(r"<pre[^>]*>(.*?)</pre>", text, flags=re.IGNORECASE | re.DOTALL)
        if not match:
            raise raw_error
        return json.loads(html.unescape(match.group(1)))


def scrape_craigslist(
    keywords: str,
    location: str,
    results_wanted: int,
    include_body: bool = True,
) -> list[dict]:
    """
    Scrape Craigslist jobs through pycraigslist.

    Returns JobSpy-like dictionaries. Missing package, Cloudflare blocks, or
    Craigslist errors are logged and returned as an empty result set.
    """
    try:
        import pycraigslist
    except ImportError:
        pycraigslist = None

    try:
        if pycraigslist is not None:
            site = craigslist_site_for_location(location)
            query = pycraigslist.jobs(site=site, query=keywords)
            if include_body and hasattr(query, "search_detail"):
                rows = query.search_detail(limit=results_wanted, include_body=True)
            else:
                rows = query.search(limit=results_wanted)
            return [_normalize_row(dict(row), location) for row in rows]
        return _scrape_craigslist_json(keywords, location, results_wanted)
    except Exception as exc:
        is_forbidden = (
            isinstance(exc, urllib.error.HTTPError) and exc.code == 403
            or "403" in str(exc)
            or "forbidden" in str(exc).lower()
            or "cloudflare" in str(exc).lower()
        )
        if pycraigslist is not None:
            if is_forbidden:
                logger.warning(
                    "pycraigslist blocked by Cloudflare (403). Trying JSON fallback..."
                )
            else:
                logger.warning("pycraigslist scrape failed (%s). Trying JSON fallback...", exc)
            try:
                return _scrape_craigslist_json(keywords, location, results_wanted)
            except urllib.error.HTTPError as json_exc:
                logger.warning(
                    "Craigslist JSON fallback also blocked (HTTP %s). "
                    "Craigslist is actively rate-limiting this IP. Try again later.",
                    json_exc.code,
                )
                return []
            except Exception as json_exc:
                logger.warning("Craigslist JSON fallback failed: %s", json_exc)
                return []
        else:
            if is_forbidden:
                logger.warning(
                    "Craigslist JSON search blocked (403 Forbidden). "
                    "Cloudflare is rate-limiting this IP — try again in a few minutes."
                )
            else:
                logger.warning("Craigslist JSON scrape failed: %s", exc)
            return []
