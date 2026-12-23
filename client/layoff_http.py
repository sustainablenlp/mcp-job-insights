"""Fetch public layoff evidence with bounded requests and explicit robots checks."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Mapping
from string import ascii_letters, digits
from urllib.parse import urljoin, urlsplit

import httpx

from client.browser_auth import (
    BrowserAuthError, BrowserAuthPolicy, classify_auth_response, read_authenticated,
    read_preferred_authenticated,
)
from client.myvisajobs_client import CACHE_TTL_SECONDS, REQUEST_INTERVAL_SECONDS, USER_AGENT

MAX_RESPONSE_BYTES = 10_000_000
MAX_CACHE_ENTRIES = 32
REQUEST_TIMEOUT_SECONDS = 10.0
_UNRESERVED = frozenset(ascii_letters + digits + "-._~")
_PERCENT_ESCAPE = re.compile(r"%([0-9A-Fa-f]{2})")
logger = logging.getLogger(__name__)


class SourceAccessError(RuntimeError):
    """A source could not safely be queried or its response interpreted."""


class SourceAuthenticationRequired(SourceAccessError):
    """A registered HTML source needs a human sign-in."""


def _check_auth(status: int, content: str, location: str, policy: BrowserAuthPolicy) -> None:
    kind = classify_auth_response(status, content, location, policy=policy)
    if kind == "sign_in":
        raise SourceAuthenticationRequired("Source requires sign-in.")
    if kind == "challenge":
        raise SourceAccessError("Source returned an access challenge; no handoff attempted.")


class LayoffHTTP:
    """Share request spacing and a six-hour in-memory cache across sources."""

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self._transport = transport
        self._cache: OrderedDict[tuple[str, str], tuple[float, str]] = OrderedDict()
        self._last_request: dict[str, float] = {}
        self._lock = threading.Lock()

    def fetch(
        self, url: str, user_agent: str = USER_AGENT, *, headers: Mapping[str, str] | None = None,
        browser_policy: BrowserAuthPolicy | None = None, cache_response: bool = True,
    ) -> str:
        """Fetch an allowed URL, optionally handing off a registered HTML sign-in.

        API request headers and browser policies cannot be combined. A source
        can disable response caching while still caching its robots policy.
        """
        if browser_policy is not None and headers is not None:
            raise SourceAccessError("API requests cannot use browser authentication.")
        robots_document = self.check_allowed(url, user_agent, browser_policy=browser_policy)
        if robots_document is not None:
            return robots_document
        # Offer access before touching public evidence (including its cache).
        # Do not hold the transport lock while the operator interacts with Chrome.
        if browser_policy is not None:
            try:
                rendered = read_preferred_authenticated(url, browser_policy)
            except BrowserAuthError as exc:
                raise SourceAccessError(str(exc)) from exc
            if rendered is not None:
                return rendered
        with self._lock:
            try:
                return self._read(url, user_agent, headers, browser_policy=browser_policy,
                                  cache_response=cache_response)
            except SourceAuthenticationRequired:
                if browser_policy is None:
                    raise
        # Public-only choices cannot reopen authentication. With no desktop
        # scope this reports the sign-in requirement without launching a browser.
        try:
            return read_authenticated(url, browser_policy)
        except BrowserAuthError as exc:
            raise SourceAccessError(str(exc)) from exc

    def check_allowed(
        self, url: str, user_agent: str = USER_AGENT, *,
        browser_policy: BrowserAuthPolicy | None = None,
    ) -> str | None:
        """Verify the destination and robots; fetch no evidence.

        Return the verified robots document only when it is the requested URL.
        """
        if browser_policy is not None:
            try:
                browser_policy.validate(url)
            except BrowserAuthError as exc:
                raise SourceAccessError(str(exc)) from exc
        target = urlsplit(url)
        if target.scheme != "https" or not target.hostname or target.netloc != target.hostname:
            raise SourceAccessError("Only public HTTPS source URLs are accepted.")
        robots_url = f"https://{target.hostname}/robots.txt"
        with self._lock:
            try:
                policy = self._read(robots_url, user_agent)
                if target.path == "/robots.txt":
                    return policy
                allowed = _robots_allows(policy, target.path, target.query, user_agent)
            except SourceAccessError as exc:
                raise SourceAccessError(f"Could not verify robots.txt: {exc}") from exc
            if not allowed:
                raise SourceAccessError("robots.txt disallows automated access to this page.")
        return None

    def _read(
        self, url: str, user_agent: str, headers: Mapping[str, str] | None = None, *,
        browser_policy: BrowserAuthPolicy | None = None, cache_response: bool = True,
    ) -> str:
        request_headers = {
            name: value for name, value in (headers or {}).items()
            if name.lower() != "user-agent"
        }
        request_headers["User-Agent"] = user_agent
        header_digest = hashlib.sha256(
            json.dumps(request_headers, sort_keys=True).encode("utf-8")
        ).hexdigest()
        cache_key = (url, header_digest)
        now = time.monotonic()
        cached = self._cache.get(cache_key) if cache_response else None
        if cached and now - cached[0] < CACHE_TTL_SECONDS:
            self._cache.move_to_end(cache_key)
            if browser_policy is not None:
                try:
                    _check_auth(200, cached[1], "", browser_policy)
                except SourceAccessError:
                    del self._cache[cache_key]
                    raise
            return cached[1]
        host = urlsplit(url).hostname or ""
        delay = self._last_request.get(host, 0) + REQUEST_INTERVAL_SECONDS - now
        if delay > 0:
            time.sleep(delay)
        logger.debug("Fetching research source on %s", host)
        try:
            with httpx.Client(
                headers=request_headers, timeout=REQUEST_TIMEOUT_SECONDS,
                follow_redirects=False, transport=self._transport,
            ) as client:
                with client.stream("GET", url) as response:
                    status = response.status_code
                    location = urljoin(url, response.headers.get("location", ""))
                    if status != 200 and not (browser_policy is not None and status == 401):
                        if browser_policy is not None:
                            _check_auth(status, "", location, browser_policy)
                        raise SourceAccessError(f"Source returned HTTP {status}.")
                    body = bytearray()
                    for chunk in response.iter_bytes(chunk_size=65_536):
                        body.extend(chunk)
                        if len(body) > MAX_RESPONSE_BYTES:
                            raise SourceAccessError("Source exceeded the response size limit.")
                    content = body.decode(response.encoding or "utf-8", errors="replace")
                    if browser_policy is not None:
                        _check_auth(status, content, location, browser_policy)
        except (httpx.HTTPError, LookupError, UnicodeError):
            raise SourceAccessError(f"Could not read source on {host}.") from None
        finally:
            self._last_request[host] = time.monotonic()
        if cache_response:
            self._cache[cache_key] = (time.monotonic(), content)
            self._cache.move_to_end(cache_key)
            if len(self._cache) > MAX_CACHE_ENTRIES:
                self._cache.popitem(last=False)
        return content


def _normalize_robots_escapes(value: str) -> str:
    """Decode unreserved octets and keep escapes for reserved characters."""
    def replace(match: re.Match[str]) -> str:
        octet = match[1]
        char = chr(int(octet, 16))
        return char if char in _UNRESERVED else f"%{octet.upper()}"

    return _PERCENT_ESCAPE.sub(replace, value)


def _robots_allows(policy: str, path: str, query: str, user_agent: str) -> bool:
    """Apply robots group selection and longest matching path, including wildcards."""
    if policy.lstrip("\ufeff \n\r\t").startswith("<"):
        raise SourceAccessError("The robots.txt endpoint returned markup.")
    groups: list[tuple[list[str], list[tuple[str, bool]]]] = []
    agents: list[str] = []
    rules: list[tuple[str, bool]] = []
    saw_rule = False
    for line in policy.lstrip("\ufeff").splitlines():
        field, _, value = line.split("#", 1)[0].partition(":")
        field, value = field.strip().lower(), value.strip()
        if field == "user-agent" and value:
            if saw_rule:
                groups.append((agents, rules))
                agents, rules = [], []
                saw_rule = False
            agents.append(value.lower())
        elif field in {"allow", "disallow"} and agents:
            saw_rule = True
            if value:
                rules.append((value, field == "allow"))
    if agents:
        groups.append((agents, rules))
    if not groups:
        raise SourceAccessError("No recognizable robots.txt policy was returned.")

    agent = user_agent.split("/", 1)[0].lower()
    target = _normalize_robots_escapes((path or "/") + (f"?{query}" if query else ""))
    matches = [
        (0 if name == "*" else len(name), group_rules)
        for names, group_rules in groups
        for name in names
        if name == "*" or name == agent
    ]
    if not matches:
        return True
    specificity = max(score for score, _ in matches)
    decisions = []
    for score, group_rules in matches:
        if score != specificity:
            continue
        for pattern, allow in group_rules:
            anchored = pattern.endswith("$")
            pattern = _normalize_robots_escapes(pattern.removesuffix("$"))
            regex = ".*".join(re.escape(piece) for piece in pattern.split("*"))
            if re.match(regex + (r"\Z" if anchored else ""), target):
                decisions.append((len(pattern.replace("*", "")), allow))
    return max(decisions, default=(0, True))[1]
