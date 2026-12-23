"""Read public Blind company topic pages with conservative request handling."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlparse, urlsplit
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

from client.browser_auth import (
    BrowserAuthError, BrowserAuthPolicy, access_page_kind, classify_auth_response, read_authenticated,
    read_preferred_authenticated,
)

from client.source_permissions import source_permitted

BASE_URL = "https://www.teamblind.com"
BLIND_BROWSER_POLICY = BrowserAuthPolicy(
    "Blind", "www.teamblind.com", r"(?:/company/[^/]+/posts(?:/[^/]+)?|/post/[^/]+)/?", ("Teamblind",),
)
BLIND_PERMISSION_ENV = "JOB_INSIGHTS_BLIND_PERMISSION"
USER_AGENT = "job-insights-mcp/0.1 (public company research)"
CACHE_TTL_SECONDS = 6 * 60 * 60
REQUEST_INTERVAL_SECONDS = 1.5
MAX_POST_CHARS = 6_000
MAX_HTML_BYTES = 2_000_000
MAX_REDIRECTS = 3
TOKEN_STOPWORDS = {
    "and", "the", "for", "from", "with", "what", "does", "how", "who",
    "are", "any", "about", "into", "of", "was", "has", "have", "company",
    "corp", "corporation", "inc", "limited", "ltd",
}
DEFAULT_CACHE_DIR = Path(
    os.environ.get(
        "JOB_INSIGHTS_CACHE_DIR",
        str(Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "job-insights"),
    )
)
BLOCKED_MESSAGE = (
    "Blind blocked this public request. No workaround was attempted; "
    "retry manually in a browser if appropriate."
)
PERMISSION_MESSAGE = (
    f"Blind access requires Teamblind permission. Confirm prior written permission in the local "
    f"browser prompt, or set {BLIND_PERMISSION_ENV}=1 only if authorized. "
    "For native local authentication, register make run in your MCP client and use check_browser_handoff. "
    "Use get_company_topics for offline browser links."
)
TOPIC_POST_LINKS = "article a[href^='/post/']"
TOPIC_EMPTY_LABELS = {"no posts", "no posts yet", "no posts found", "no discussions yet"}
ACCESS_PAGE_LABEL = re.compile(
    r"(?:(?:sign in|log in|login)(?: to continue|required)?|access denied|"
    r"verify you are human|just a moment)(?: blind| teamblind)?"
)


def blind_requests_enabled() -> bool:
    """Return whether the operator has confirmed permission for Blind requests."""
    try:
        return source_permitted(BLIND_PERMISSION_ENV, "Teamblind")
    except BrowserAuthError as exc:
        raise BlindAuthenticationRequired(f"Blind permission prompt failed: {exc}") from exc


def _significant_tokens(text: str) -> list[str]:
    """Normalize text to meaningful tokens while preserving acronym parts."""
    return [
        token for token in re.findall(r"[a-z0-9]+", text.lower())
        if token not in TOKEN_STOPWORDS
    ]


def _contains_token_sequence(text: str, phrase: str) -> bool:
    """Match a company phrase as a contiguous token sequence, not a substring."""
    phrase_tokens = _significant_tokens(phrase)
    text_tokens = _significant_tokens(text)
    if not phrase_tokens or len("".join(phrase_tokens)) < 2:
        return False
    token_count = len(phrase_tokens)
    return any(
        text_tokens[index:index + token_count] == phrase_tokens
        for index in range(len(text_tokens) - token_count + 1)
    )


class BlindError(RuntimeError):
    """Base error for public Blind access failures."""


class BlindPermissionRequired(BlindError):
    """The operator has not confirmed Teamblind permission."""


class BlindBlocked(BlindError):
    """Blind denied the request or robots.txt disallowed it."""


class BlindAuthenticationRequired(BlindBlocked):
    """A genuine sign-in barrier, eligible for the opt-in human handoff."""


class BlindUnavailable(BlindError):
    """Blind's access policy could not be checked or the site was unavailable."""


@dataclass(frozen=True)
class BlindPost:
    """A public post summary and its source URL."""

    title: str
    url: str
    text: str
    date: str | None = None
    score: int = 0


class BlindClient:
    """Fetch allowed public company pages, honoring robots.txt and request limits."""

    def __init__(self, cache_dir: Path = DEFAULT_CACHE_DIR) -> None:
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._last_request_at = 0.0
        self._robots: RobotFileParser | None = None
        # httpx honors proxy environment settings. Remove malformed NO_PROXY
        # entries in-process without changing the user's shell environment.
        no_proxy = os.environ.get("NO_PROXY") or os.environ.get("no_proxy")
        if no_proxy:
            sanitized_no_proxy = ",".join(
                item.strip() for item in no_proxy.split(",")
                if item.strip() and not item.strip().startswith("[")
            )
            # httpx reads proxy settings from os.environ, so update only this
            # process. The user's shell and other applications are untouched.
            os.environ["NO_PROXY"] = sanitized_no_proxy
        self._client = httpx.Client(
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*;q=0.8"},
            timeout=20.0,
            follow_redirects=False,
            trust_env=True,
        )

    def close(self) -> None:
        """Close the underlying HTTP session."""
        self._client.close()

    def _cache_path(self, url: str) -> Path:
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
        return self.cache_dir / f"{digest}.json"

    def _read_cache(self, url: str) -> str | None:
        path = self._cache_path(url)
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if time.time() - payload["fetched_at"] < CACHE_TTL_SECONDS:
                return payload["body"]
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return None

    def _write_cache(self, url: str, body: str) -> None:
        path = self._cache_path(url)
        content = json.dumps({"fetched_at": time.time(), "body": body})
        fd, temporary_path = tempfile.mkstemp(dir=self.cache_dir, prefix=".cache-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as cache_file:
                cache_file.write(content)
            os.replace(temporary_path, path)
        finally:
            if os.path.exists(temporary_path):
                os.unlink(temporary_path)

    def _request(self, url: str) -> str:
        cached = self._read_cache(url)
        if cached is not None:
            return cached
        request_url = url
        response = None
        for redirect_count in range(MAX_REDIRECTS + 1):
            delay = REQUEST_INTERVAL_SECONDS - (time.monotonic() - self._last_request_at)
            if delay > 0:
                time.sleep(delay)
            try:
                response = self._client.get(request_url)
            except httpx.HTTPError as exc:
                raise BlindUnavailable(f"Could not reach Blind: {exc}") from exc
            self._last_request_at = time.monotonic()
            if response.status_code not in (301, 302, 303, 307, 308):
                break
            location = response.headers.get("Location")
            if not location or redirect_count == MAX_REDIRECTS:
                raise BlindUnavailable("Blind redirect limit exceeded or location was missing.")
            redirect_url = urljoin(request_url, location)
            if classify_auth_response(response.status_code, location=redirect_url, policy=BLIND_BROWSER_POLICY) == "sign_in":
                raise BlindAuthenticationRequired("Blind requires sign-in for this page.")
            parsed_redirect = urlparse(redirect_url)
            if parsed_redirect.scheme != "https" or parsed_redirect.netloc != "www.teamblind.com":
                raise BlindBlocked("Blind redirected outside its public HTTPS host; request refused.")
            if parsed_redirect.path.startswith("/search/"):
                raise BlindBlocked("Blind redirected to a disallowed /search/ route; request refused.")
            if (self._robots is not None
                    and not self._robots.can_fetch(USER_AGENT, redirect_url)):
                raise BlindBlocked("Blind robots.txt disallows the redirect destination; request refused.")
            request_url = redirect_url
        assert response is not None
        if response.status_code == 401 and classify_auth_response(401, response.text, policy=BLIND_BROWSER_POLICY) == "sign_in":
            raise BlindAuthenticationRequired("Blind requires sign-in (HTTP 401).")
        if response.status_code in (401, 403, 429):
            raise BlindBlocked(f"{BLOCKED_MESSAGE} (HTTP {response.status_code})")
        if response.status_code >= 400:
            raise BlindUnavailable(f"Blind returned HTTP {response.status_code} for {url}")
        if len(response.content) > MAX_HTML_BYTES:
            raise BlindUnavailable("Blind response exceeded the 2 MB safety limit.")
        body = response.text
        kind = classify_auth_response(200, body, policy=BLIND_BROWSER_POLICY)
        if kind == "sign_in":
            raise BlindAuthenticationRequired("Blind requires sign-in for this page.")
        if kind == "challenge":
            raise BlindBlocked(BLOCKED_MESSAGE)
        self._write_cache(url, body)
        return body

    def _load_robots(self) -> RobotFileParser:
        if self._robots is not None:
            return self._robots
        robots_url = f"{BASE_URL}/robots.txt"
        try:
            body = self._request(robots_url)
        except BlindError as exc:
            raise BlindUnavailable(f"Could not verify Blind robots.txt; refusing access: {exc}") from exc
        if body.lstrip().startswith("<") or not re.search(r"^\s*User-agent\s*:", body, re.I | re.M):
            raise BlindUnavailable("Could not verify Blind robots.txt; refusing access.")
        parser = RobotFileParser(robots_url)
        parser.parse(body.splitlines())
        self._robots = parser
        return parser

    def check_research_url(self, url: str) -> None:
        """Verify permission and robots without retrieving research evidence."""
        if not blind_requests_enabled():
            raise BlindPermissionRequired(PERMISSION_MESSAGE)
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.netloc != "www.teamblind.com":
            raise BlindError("Only https://www.teamblind.com URLs are accepted.")
        if parsed.path.startswith("/search/"):
            raise BlindBlocked("Blind /search/ is disallowed; this server never fetches it.")
        robots = self._load_robots()
        if not robots.can_fetch(USER_AGENT, url):
            raise BlindBlocked(f"Blind robots.txt disallows {parsed.path}; request refused.")
    def _get_allowed(self, url: str) -> str:
        self.check_research_url(url)
        # Offer authenticated research before any anonymous evidence request
        # or cache read, but only for permission- and robots-checked URLs.
        try:
            rendered = read_preferred_authenticated(url, BLIND_BROWSER_POLICY)
        except BrowserAuthError as exc:
            raise BlindAuthenticationRequired(str(exc)) from exc
        if rendered is not None:
            return rendered
        try:
            body = self._request(url)
            # Old caches may contain a sign-in interstitial; never parse it as evidence.
            kind = classify_auth_response(200, body, policy=BLIND_BROWSER_POLICY)
            if kind == "sign_in":
                raise BlindAuthenticationRequired("Blind requires sign-in for this page.")
            if kind == "challenge":
                raise BlindBlocked(BLOCKED_MESSAGE)
            return body
        except BlindAuthenticationRequired as exc:
            try:
                return read_authenticated(url, BLIND_BROWSER_POLICY)
            except BrowserAuthError as error:
                raise BlindAuthenticationRequired(str(error)) from exc

    @staticmethod
    def _company_slug(company: str) -> str:
        slug = re.sub(r"[^A-Za-z0-9]+", "-", company.strip()).strip("-")
        if not slug:
            raise ValueError("company must contain at least one letter or number")
        return quote(slug, safe="-")

    def topic_url(self, company: str, topic: str) -> str:
        topic_slug = re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")
        if topic_slug not in TOPIC_SLUGS:
            raise ValueError(f"Unknown Blind topic: {topic}")
        company_slug = self._company_slug(company)
        return f"{BASE_URL}/company/{company_slug}/posts/{company_slug.lower()}-{topic_slug}"

    def get_company_topics(self, company: str) -> list[dict[str, str]]:
        """Return the known topic pages for a company without making requests."""
        return [
            {"topic": topic, "url": self.topic_url(company, topic)}
            for topic in TOPIC_SLUGS
        ]

    def search_blind(self, company: str, topic: str, limit: int = 10,
                     query: str = "") -> list[BlindPost]:
        """Filter topic-page posts locally; never use Blind's search endpoint."""
        if not 1 <= limit <= 50:
            raise ValueError("limit must be between 1 and 50")
        topic_url = self.topic_url(company, topic)
        html = self._get_allowed(topic_url)
        soup = BeautifulSoup(html, "html.parser")
        links = soup.select(TOPIC_POST_LINKS)
        _validate_topic_page(soup, company, topic, topic_url, has_posts=bool(links))
        posts: list[BlindPost] = []
        terms = _terms(query) or list(QUESTION_TOPICS.get(topic, ()))
        seen_urls: set[str] = set()
        for link in links:
            article = link.find_parent("article")
            if article is None:
                continue
            url = f"{BASE_URL}{link['href']}"
            if url in seen_urls:
                continue
            seen_urls.add(url)
            title = link.get_text(" ", strip=True)
            text = article.get_text(" ", strip=True)
            # Topic pages contain global recommendations as well as company
            # posts. Require the company name in the card to exclude those.
            if not _contains_token_sequence(text, company):
                continue
            score = _score(f"{title} {text}", terms)
            # If a topic page is reused for another topic, avoid returning
            # unrelated posts. Query-specific matching also improves ranking.
            if terms and score == 0:
                continue
            time_node = article.find("time")
            date = (time_node.get("datetime") or time_node.get_text(" ", strip=True)) if time_node else None
            posts.append(BlindPost(title, url, text[:MAX_POST_CHARS], date, score))
        posts.sort(key=lambda post: post.score, reverse=True)
        return posts[:limit]

    def read_blind_post(self, url: str) -> dict[str, str]:
        """Return public post text and comments, capped to a bounded length."""
        raw_path = urlsplit(url).path
        match = re.fullmatch(r"/post/([^/]+)/?", raw_path)
        slug = unquote(match.group(1)) if match else ""
        if not slug or slug in {".", ".."} or any(c in slug for c in "/\\%;?#"):
            raise BlindError("Only Blind public /post/ URLs are accepted.")
        html = self._get_allowed(url)
        soup = BeautifulSoup(html, "html.parser")
        if access_page_kind(html, BLIND_BROWSER_POLICY):
            raise BlindBlocked("Blind returned a sign-in or access check for this post.")
        title_node = soup.find("h1")
        if title_node is None:
            raise BlindUnavailable("No public post article was found at this URL.")
        title = title_node.get_text(" ", strip=True)
        post_section = title_node.find_parent("section")
        content_root = title_node.find_parent("main") or post_section
        if content_root is None:
            raise BlindUnavailable("Could not identify the public post content.")
        parts = [content_root.get_text("\n", strip=True)]
        if post_section is not None:
            sections = soup.find_all("section")
            post_index = sections.index(post_section)
            for section in sections[post_index + 1:]:
                section_text = section.get_text("\n", strip=True)
                if section is post_section or not section_text:
                    continue
                # Blind renders comments in a separate section following the
                # post card. Keep that discussion and ignore unrelated sidebars.
                if "Reply" in section_text or "Sort by" in section_text:
                    parts.append(section_text)
                    break
        text = "\n\n".join(parts)
        return {"title": title, "url": url, "text": text[:MAX_POST_CHARS]}


def _validate_topic_page(
    soup: BeautifulSoup, company: str, topic: str, topic_url: str, *, has_posts: bool
) -> None:
    """Verify topic identity and distinguish a rendered empty page from an interstitial."""
    heading = soup.find("h1")
    for label in (soup.title, heading):
        if label is not None and ACCESS_PAGE_LABEL.fullmatch(
            " ".join(re.findall(r"[a-z0-9]+", label.get_text(" ", strip=True).casefold()))
        ):
            raise BlindBlocked("Blind returned a sign-in or access check for this topic.")

    expected = _significant_tokens(f"{company} {topic} Discussions")
    if heading is None or _significant_tokens(heading.get_text(" ", strip=True)) != expected:
        raise BlindUnavailable("Blind returned an unrecognized company topic page.")
    if has_posts or any(
        " ".join(re.findall(r"[a-z0-9]+", label.get_text(" ", strip=True).casefold()))
        in TOPIC_EMPTY_LABELS for label in soup.select("h2, p, [role=status]")
    ):
        return

    # Blind can render a normal empty topic with its title, canonical company
    # page and topic navigation but without an empty-state message.
    canonical = soup.find("link", rel="canonical", href=True)
    company_posts_url = topic_url.rsplit("/", 1)[0]
    topic_path_prefix = f"{urlparse(company_posts_url).path.casefold()}/"
    if (
        soup.title is not None
        and _significant_tokens(soup.title.get_text(" ", strip=True)) == [*expected, "blind"]
        and canonical is not None
        and canonical["href"].rstrip("/").casefold()
        in {company_posts_url.casefold(), topic_url.casefold()}
        and heading.parent is not None
        and any(
            link["href"].casefold().startswith(topic_path_prefix)
            for link in heading.parent.find_all("a", href=True)
        )
    ):
        return
    raise BlindUnavailable("Blind topic page contained neither posts nor a recognized empty state.")


TOPIC_SLUGS = {
    "immigration-sponsorship": "immigration-sponsorship",
    "work-authorization": "work-authorization",
    "layoffs": "layoffs",
    "culture": "culture",
    "company-type": "company-type",
    "compensation": "compensation",
    "benefits": "benefits",
    "location-remote": "location-remote",
    "work-life-balance": "work-life-balance",
    "red-flags": "red-flags",
}

QUESTION_TOPICS = {
    "immigration-sponsorship": ("immigration", "sponsor", "green card", "perm", "i-140", "eb-"),
    "work-authorization": ("h-1b", "h1b", "visa", "work authorization", "l-1", "o-1"),
    "layoffs": ("layoff", "layoffs", "laid off", "fired", "restructur", "rumor"),
    "culture": ("culture", "manager", "management", "team", "toxic"),
    "company-type": ("startup", "public company", "private company", "stage", "ipo"),
    "compensation": ("comp", "salary", "pay", "base", "bonus", "equity", "stock", "rsu"),
    "benefits": ("benefit", "insurance", "healthcare", "health insurance", "hsa", "pto"),
    "location-remote": ("remote", "hybrid", "location", "rto", "office"),
    "work-life-balance": ("work life", "work-life", "wlb", "hours", "overtime", "balance"),
    "red-flags": ("red flag", "pip", "micromanage", "gaslight", "retaliation", "warning"),
}


def _terms(text: str) -> list[str]:
    return [
        term for term in re.findall(r"[a-z0-9][a-z0-9-]+", text.lower())
        if len(term) > 2 and term not in TOKEN_STOPWORDS
    ]


def _score(text: str, terms: list[str]) -> int:
    lowered = text.lower()
    return sum(lowered.count(term) for term in set(terms))


def topics_for_question(question: str) -> list[str]:
    """Map a question to relevant known topics, falling back to culture."""
    lowered = question.lower()
    selected = [topic for topic, keywords in QUESTION_TOPICS.items()
                if any(keyword in lowered for keyword in keywords)]
    return selected or ["culture"]


def post_to_dict(post: BlindPost) -> dict[str, object]:
    """Convert a post dataclass into the JSON-shaped MCP response form."""
    return asdict(post)
