"""Read public MyVisaJobs employer search pages conservatively."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import quote_plus, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

from client.browser_auth import (
    BrowserAuthError, BrowserAuthPolicy, classify_auth_response, read_authenticated,
    read_preferred_authenticated,
)

BASE_URL = "https://www.myvisajobs.com"
SEARCH_URL = f"{BASE_URL}/employers/search.aspx"
VISA_BROWSER_POLICY = BrowserAuthPolicy(
    "MyVisaJobs", "www.myvisajobs.com", r"/employers/search\.aspx",
)
USER_AGENT = "job-insights-mcp/0.1 (public company research)"
CACHE_TTL_SECONDS = 6 * 60 * 60
REQUEST_INTERVAL_SECONDS = 1.5
MAX_HTML_BYTES = 2_000_000
DEFAULT_CACHE_DIR = Path(
    os.environ.get(
        "JOB_INSIGHTS_CACHE_DIR",
        str(Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "job-insights"),
    )
)
SPONSORSHIP_NOTE = (
    "These are historical filing counts, not employee headcounts, visa approvals, "
    "or a promise that a particular job will be sponsored. H-1B LCA counts may "
    "include new employment, transfers, renewals, amendments, and worksite changes."
)
LIMITATION_NOTE = (
    "L-1 and O-1 have no comparable public employer filing database in this tool. "
    "Confirm current role and location policies with the employer."
)
NO_RESULTS_MESSAGES = {
    "no employers found",
    "no matching employers were found",
    "no records found",
}
SIGN_IN_HEADING = re.compile(
    r"(?:myvisajobs )?(?:sign in|log in|login)"
    r"(?: required| to continue| to myvisajobs)?(?: myvisajobs)?"
)


class MyVisaJobsError(RuntimeError):
    """Base error for MyVisaJobs source failures."""


class MyVisaJobsBlocked(MyVisaJobsError):
    """The source denied access or robots.txt disallowed the request."""


class MyVisaJobsAuthenticationRequired(MyVisaJobsBlocked):
    """A genuine sign-in barrier, eligible for the opt-in human handoff."""


class MyVisaJobsUnavailable(MyVisaJobsError):
    """The source policy could not be verified or the page was unavailable."""


class MyVisaJobsSource(Protocol):
    """Interface used by the library API and offline tests."""

    def visa_sponsorship(self, company: str) -> dict[str, Any]: ...


class MyVisaJobsClient:
    """Fetch allowed public employer search pages with cache and request spacing."""

    def __init__(self, cache_dir: Path = DEFAULT_CACHE_DIR) -> None:
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._last_request_at = 0.0
        self._robots: RobotFileParser | None = None
        self._client = httpx.Client(
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*;q=0.8"},
            timeout=20.0,
            follow_redirects=False,
        )

    def close(self) -> None:
        """Close the underlying HTTP session."""
        self._client.close()

    @staticmethod
    def _search_url(company: str) -> str:
        return f"{SEARCH_URL}?CompanyName={quote_plus(company)}"

    def _cache_path(self, url: str) -> Path:
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
        return self.cache_dir / f"{digest}.json"

    def _read_cache(self, url: str) -> str | None:
        try:
            entry = json.loads(self._cache_path(url).read_text(encoding="utf-8"))
            if time.time() - entry["fetched_at"] < CACHE_TTL_SECONDS:
                return entry["body"]
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return None

    def _write_cache(self, url: str, body: str) -> None:
        path = self._cache_path(url)
        fd, temporary = tempfile.mkstemp(dir=self.cache_dir, prefix=".cache-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as cache_file:
                json.dump({"fetched_at": time.time(), "body": body}, cache_file)
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def _request(self, url: str) -> str:
        cached = self._read_cache(url)
        if cached is not None:
            return cached
        if self._last_request_at:
            delay = REQUEST_INTERVAL_SECONDS - (time.monotonic() - self._last_request_at)
            if delay > 0:
                time.sleep(delay)
        try:
            response = self._client.get(url)
        except httpx.HTTPError as exc:
            raise MyVisaJobsUnavailable(f"Could not reach MyVisaJobs: {exc}") from exc
        self._last_request_at = time.monotonic()
        if response.status_code in (301, 302, 303, 307, 308):
            location = response.headers.get("Location", "")
            redirect = urljoin(url, location)
            if classify_auth_response(response.status_code, location=redirect, policy=VISA_BROWSER_POLICY) == "sign_in":
                raise MyVisaJobsAuthenticationRequired("MyVisaJobs requires sign-in for this page.")
            target = urlparse(redirect)
            if target.scheme != "https" or target.netloc != "www.myvisajobs.com":
                raise MyVisaJobsBlocked("MyVisaJobs redirected outside its public HTTPS host.")
            raise MyVisaJobsUnavailable("MyVisaJobs redirected the request; retry in a browser.")
        if response.status_code == 401 and classify_auth_response(401, response.text, policy=VISA_BROWSER_POLICY) == "sign_in":
            raise MyVisaJobsAuthenticationRequired("MyVisaJobs requires sign-in (HTTP 401).")
        if response.status_code in (401, 403, 429):
            raise MyVisaJobsBlocked(
                f"MyVisaJobs denied automated access (HTTP {response.status_code}); "
                "use the browser fallback."
            )
        if response.status_code >= 400:
            raise MyVisaJobsUnavailable(
                f"MyVisaJobs returned HTTP {response.status_code}; use the browser fallback."
            )
        if len(response.content) > MAX_HTML_BYTES:
            raise MyVisaJobsUnavailable("MyVisaJobs response exceeded the 2 MB safety limit.")
        body = response.text
        kind = classify_auth_response(200, body, policy=VISA_BROWSER_POLICY)
        if kind == "sign_in":
            raise MyVisaJobsAuthenticationRequired("MyVisaJobs requires sign-in for this page.")
        if kind == "challenge":
            raise MyVisaJobsBlocked("MyVisaJobs returned an access challenge; no workaround attempted.")
        self._write_cache(url, body)
        return body

    def _load_robots(self) -> RobotFileParser:
        if self._robots is not None:
            return self._robots
        robots_url = f"{BASE_URL}/robots.txt"
        try:
            body = self._request(robots_url)
        except MyVisaJobsError as exc:
            raise MyVisaJobsUnavailable(
                f"Could not verify MyVisaJobs robots.txt; refusing automated access: {exc}"
            ) from exc
        if body.lstrip().startswith("<") or not re.search(r"^\s*User-agent\s*:", body, re.I | re.M):
            raise MyVisaJobsUnavailable("Could not verify MyVisaJobs robots.txt; refusing access.")
        parser = RobotFileParser(robots_url)
        parser.parse(body.splitlines())
        self._robots = parser
        return parser

    def check_research_url(self, url: str) -> None:
        """Verify robots without retrieving research evidence."""
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.netloc != "www.myvisajobs.com":
            raise MyVisaJobsError("Only public https://www.myvisajobs.com pages are accepted.")
        if not self._load_robots().can_fetch(USER_AGENT, url):
            raise MyVisaJobsBlocked(
                "MyVisaJobs robots.txt disallows this request; use the browser fallback."
            )

    def _get_allowed(self, url: str) -> str:
        self.check_research_url(url)
        try:
            rendered = read_preferred_authenticated(url, VISA_BROWSER_POLICY)
        except BrowserAuthError as exc:
            raise MyVisaJobsAuthenticationRequired(str(exc)) from exc
        if rendered is not None:
            return rendered
        try:
            body = self._request(url)
            kind = classify_auth_response(200, body, policy=VISA_BROWSER_POLICY)
            if kind == "sign_in":
                raise MyVisaJobsAuthenticationRequired("MyVisaJobs requires sign-in for this page.")
            if kind == "challenge":
                raise MyVisaJobsBlocked("MyVisaJobs returned an access challenge; no workaround attempted.")
            return body
        except MyVisaJobsAuthenticationRequired as exc:
            try:
                return read_authenticated(url, VISA_BROWSER_POLICY)
            except BrowserAuthError as error:
                raise MyVisaJobsAuthenticationRequired(str(error)) from exc

    @staticmethod
    def _parse_employers(html: str, company: str) -> list[dict[str, Any]]:
        soup = BeautifulSoup(html, "html.parser")
        rows = []
        for row in soup.select("tr"):
            cells = [cell.get_text(" ", strip=True) for cell in row.find_all(["th", "td"])]
            if len(cells) < 3:
                continue
            joined = " ".join(cells).lower()
            if "h1b" in joined and ("green card" in joined or "visa rank" in joined):
                continue
            link = row.find("a", href=True)
            if not link:
                continue
            name = link.get_text(" ", strip=True)
            if not name:
                continue
            row_text = " ".join(cells)
            # Search pages show filing totals as denied/withdrawn followed by total.
            match = re.search(
                r"(?P<h1b_denied>[\d,]+)\s*/\s*(?P<h1b_total>[\d,]+).*?"
                r"(?P<gc_denied>[\d,]+)\s*/\s*(?P<gc_total>[\d,]+)",
                row_text,
            )
            if not match:
                continue
            profile_url = urljoin(BASE_URL, link["href"])
            profile = urlparse(profile_url)
            if profile.scheme != "https" or profile.netloc != "www.myvisajobs.com":
                continue
            rows.append(
                {
                    "employer": name,
                    "visa_rank": _first_integer(cells),
                    "h1b_lca": {
                        "denied_or_withdrawn": _number(match["h1b_denied"]),
                        "total_filed": _number(match["h1b_total"]),
                    },
                    "green_card_lc": {
                        "denied_or_withdrawn": _number(match["gc_denied"]),
                        "total_filed": _number(match["gc_total"]),
                    },
                    "source_url": profile_url,
                }
            )
        return rows

    def visa_sponsorship(self, company: str) -> dict[str, Any]:
        """Search public employer results and return filing counts with provenance."""
        url = self._search_url(company)
        evidence = {
            "company": company,
            "source": "MyVisaJobs public employer search",
            "source_url": url,
            "employers": [],
            "l1_o1": {"available": False, "note": LIMITATION_NOTE},
            "evidence_note": SPONSORSHIP_NOTE,
            "browser_fallback_url": url,
        }
        try:
            html = self._get_allowed(url)
        except MyVisaJobsBlocked as exc:
            return {**evidence, "status": "blocked", "access_note": str(exc)}
        except MyVisaJobsError as exc:
            return {**evidence, "status": "unavailable", "access_note": str(exc)}

        employers = self._parse_employers(html, company)
        if employers:
            return {
                **evidence,
                "status": "searched",
                "employers": employers,
                "access_note": "Research page access was permitted by robots.txt; evidence is from the requested source.",
            }
        soup = BeautifulSoup(html, "html.parser")
        for node in soup.select("title, h1"):
            heading = " ".join(re.findall(r"[a-z0-9]+", node.get_text(" ", strip=True).casefold()))
            if SIGN_IN_HEADING.fullmatch(heading):
                return {
                    **evidence,
                    "status": "blocked",
                    "access_note": "MyVisaJobs requires sign-in for this search.",
                }
        if _explicit_no_results(soup):
            return {**evidence, "status": "no_match", "access_note": "Search reported no results."}
        return {
            **evidence,
            "status": "unavailable",
            "access_note": "MyVisaJobs page layout did not contain recognizable employer filing rows.",
        }


def _explicit_no_results(soup: BeautifulSoup) -> bool:
    """Recognize an explicit empty message inside an employer results table."""
    for table in soup.find_all("table"):
        heading = re.sub(r"[^a-z0-9]+", " ", " ".join(
            cell.get_text(" ", strip=True).lower() for cell in table.find_all("th")
        ))
        if "employer" in heading and "green card" in heading and re.search(r"\bh\s*1b\b", heading):
            for cell in table.select("td[colspan]"):
                message = " ".join(cell.get_text(" ", strip=True).casefold().split()).rstrip(".")
                if message in NO_RESULTS_MESSAGES:
                    return True
    return False


def _number(value: str) -> int:
    return int(value.replace(",", ""))


def _first_integer(cells: list[str]) -> int | None:
    for cell in cells:
        match = re.search(r"\d[\d,]*", cell)
        if match:
            return _number(match.group())
    return None
