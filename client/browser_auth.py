"""Opt-in, human-controlled authentication for permitted research pages.

No terminal reads (stdin is MCP transport), credential handling, cookie export,
persistent profile, or authenticated HTML cache. A scope owns one temporary
browser context per provider for the duration of one research call.
"""

from __future__ import annotations

from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass
from html import escape
import os
import re
import threading
import time
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup

BROWSER_AUTH_ENV = "JOB_INSIGHTS_BROWSER_AUTH"
HANDOFF_TIMEOUT_SECONDS = 120
MAX_HTML_BYTES = 2_000_000
AUTH_HEADING = re.compile(r"(?:sign in|log in|login)(?: required| to continue)?")
CHALLENGE_HEADING = re.compile(
    r"(?:access denied|verify you are human|just a moment|security check|"
    r"attention required|too many requests)(?: .*)?"
)
AUTH_PATH = re.compile(r"(?:^|/)(?:login|log-in|signin|sign-in|sso|oauth2?|authorize|auth|account/login)(?:[/.]|$)", re.I)


class BrowserAuthError(RuntimeError):
    """An authentication attempt could not safely resume."""


@dataclass(frozen=True)
class BrowserAuthPolicy:
    """Trusted source-adapter registration, never a tool/model-supplied policy.

    A client validates the requested page and its provider permission/robots
    policy before asking for handoff. This policy restricts that handoff further
    to the adapter's declared host and research paths.
    """

    name: str
    host: str
    path_pattern: str
    login_aliases: tuple[str, ...] = ()

    def validate(self, url: str) -> None:
        try:
            parsed = urlsplit(url)
            if (
                parsed.scheme == "https" and parsed.netloc == parsed.hostname == self.host
                and not parsed.fragment and not any(ord(c) <= 32 for c in url)
                and re.fullmatch(self.path_pattern, parsed.path)
            ):
                segments = [unquote(segment) for segment in parsed.path.split("/")]
                if all(segment not in {".", ".."} and not any(
                    c in segment for c in "/\\%;?#"
                ) for segment in segments):
                    return
        except ValueError:
            pass
        raise BrowserAuthError("Requested page is outside the source's registered research policy.")


def _normalized(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def access_page_kind(html: str, policy: BrowserAuthPolicy | None = None) -> str | None:
    """Distinguish explicit login headings/forms from access challenges."""
    soup = BeautifulSoup(html, "html.parser")
    headings = [_normalized(node.get_text(" ", strip=True)) for node in soup.select("title, h1")]
    if any(CHALLENGE_HEADING.fullmatch(heading) for heading in headings) or soup.select_one(
        "iframe[src*='captcha'], iframe[title*='captcha' i], #challenge-form"
    ):
        return "challenge"
    candidates = set(headings)
    if policy:
        for name in (policy.name, *policy.login_aliases):
            name = _normalized(name)
            for heading in headings:
                for prefix in (f"{name} ",):
                    if heading.startswith(prefix):
                        candidates.add(heading[len(prefix):])
                for suffix in (f" to {name}", f" for {name}", f" {name}"):
                    if heading.endswith(suffix):
                        candidates.add(heading[:-len(suffix)])
    if any(AUTH_HEADING.fullmatch(heading) for heading in candidates) or soup.select_one(
        "form input[type=password]"
    ):
        return "sign_in"
    return None


def is_auth_redirect(url: str) -> bool:
    """Only an explicit login/SSO destination qualifies; arbitrary redirects do not."""
    try:
        parsed = urlsplit(url)
        return parsed.scheme == "https" and bool(parsed.hostname) and bool(AUTH_PATH.search(parsed.path))
    except ValueError:
        return False


def classify_auth_response(status: int, html: str = "", location: str = "", *,
                           policy: BrowserAuthPolicy) -> str | None:
    """Provider-neutral authentication classifier, not a generic error retry."""
    if status in (301, 302, 303, 307, 308):
        return "sign_in" if is_auth_redirect(location) else None
    if status in (200, 401):
        kind = access_page_kind(html, policy)
        return kind or ("sign_in" if status == 401 else None)
    return None  # Generic denials, rate limits, and outages are never handoff triggers.


def verify_destination(expected: str, actual: str, policy: BrowserAuthPolicy) -> None:
    """Never read from an identity provider, different page, or tokenized redirect."""
    policy.validate(expected)
    policy.validate(actual)
    a, b = urlsplit(expected), urlsplit(actual)
    if a.path.rstrip("/") == b.path.rstrip("/") and a.query == b.query:
        return
    raise BrowserAuthError("Return to the exact requested research page before continuing; no page was read.")


# Only rendered evidence markup is handed to the existing source parser. Remove
# credential forms, scripts, hidden elements and embedded frames; never capture
# input values, cookies, storage state, headers or network logs.
SNAPSHOT = """() => {
    const clone = document.documentElement.cloneNode(true);
    // ASP.NET results may be inside a form; remove inputs, not its evidence rows.
    clone.querySelectorAll('script,style,input,textarea,select,iframe,object,embed,[hidden],[aria-hidden=true]').forEach(el => el.remove());
    clone.querySelectorAll('form').forEach(el => el.replaceWith(...el.childNodes));
    return clone.outerHTML;
}"""


class BrowserHandoff:
    """Lazy temporary Chromium session with a separate, local control tab."""

    def __init__(self, cancelled: threading.Event | None = None) -> None:
        self._cancelled = cancelled or threading.Event()
        self._playwright = None
        self._browser = None
        self._contexts = {}
        self._failed_hosts = set()
        self._deadline = None

    def read(self, url: str, policy: BrowserAuthPolicy) -> str:
        policy.validate(url)
        host = policy.host
        if host in self._failed_hosts:
            raise BrowserAuthError("Earlier authentication handoff stopped; no automatic retry.")
        try:
            return self._read(url, policy)
        except BrowserAuthError:
            self._failed_hosts.add(host)
            raise

    def _read(self, url: str, policy: BrowserAuthPolicy) -> str:
        policy.validate(url)
        if self._cancelled.is_set():
            raise BrowserAuthError("MCP tool call cancelled.")
        if self._deadline is None:
            self._deadline = time.monotonic() + HANDOFF_TIMEOUT_SECONDS
        if time.monotonic() >= self._deadline:
            raise BrowserAuthError("Authentication handoff timed out.")
        try:
            from playwright.sync_api import Error, TimeoutError, sync_playwright
        except ImportError:
            raise BrowserAuthError("Playwright is unavailable; use make install-browser on a local desktop.") from None
        try:
            if self._browser is None:
                self._playwright = sync_playwright().start()
                self._browser = self._playwright.chromium.launch(headless=False)
            host = policy.host
            if host not in self._contexts:
                self._contexts[host] = self._browser.new_context(
                    accept_downloads=False, service_workers="block",
                )
            context = self._contexts[host]
            context.set_offline(False)
            page = context.new_page()
            # Control tab has its own context so source pages cannot access it.
            control_context = self._browser.new_context(accept_downloads=False)
            try:
                control = control_context.new_page()
                control.set_content(
                    '<title>Job Insights — human sign-in</title>'
                    '<main style="font:18px system-ui;max-width:720px;margin:60px auto">'
                    '<h1>Sign in to continue research</h1>'
                    f'<p>Source: {escape(policy.name)} ({escape(host)})</p><p>Requested page: <code>{escape(url)}</code></p>'
                    '<p>Switch to the research browser window, sign in yourself '
                    'using the site’s normal authentication, then return to the requested page (copy the URL above if necessary). '
                    'Do not send credentials to your agent. Return here and select Continue '
                    'when the research page is visible to return parsed evidence to your MCP client. If blocked, cancel.</p>'
                    '<button id="continue" onclick="document.body.dataset.decision=\'continue\'">Continue</button> '
                    '<button id="cancel" onclick="document.body.dataset.decision=\'cancel\'">Cancel</button></main>'
                )
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=15_000)
                except TimeoutError:
                    pass  # The person may complete navigation themselves.
                control.bring_to_front()
                while time.monotonic() < self._deadline:
                    if self._cancelled.is_set():
                        raise BrowserAuthError("MCP tool call cancelled.")
                    if control.is_closed() or page.is_closed():
                        raise BrowserAuthError("Authentication browser was closed; handoff cancelled.")
                    decision = control.evaluate("document.body.dataset.decision || ''")
                    if decision == "cancel":
                        raise BrowserAuthError("Human handoff cancelled.")
                    if decision == "continue":
                        # Stop network traffic before reading; do not navigate or reload.
                        context.set_offline(True)
                        for other in list(context.pages):
                            if other != page:
                                other.close()
                        verify_destination(url, page.url, policy)
                        if page.locator("input[type=password]:visible, iframe[title*='captcha' i]:visible, iframe[src*='captcha' i]:visible, #challenge-form:visible").count():
                            raise BrowserAuthError("Sign-in or verification is still visible; no evidence was read.")
                        body = page.evaluate(SNAPSHOT)
                        if len(body.encode("utf-8")) > MAX_HTML_BYTES:
                            raise BrowserAuthError("Rendered research page exceeded the safety limit.")
                        if access_page_kind(body, policy):
                            raise BrowserAuthError("Authentication or access challenge remains; no evidence was read.")
                        verify_destination(url, page.url, policy)
                        return body
                    control.wait_for_timeout(250)
                raise BrowserAuthError("Authentication handoff timed out; no evidence was read.")
            finally:
                with suppress(Error):
                    context.set_offline(True)
                    for opened in list(context.pages):
                        opened.close()
                with suppress(Error):
                    control_context.close()
        except Error:
            raise BrowserAuthError(
                "Chromium handoff could not complete. Use a local graphical desktop and "
                "make install-browser; sign-in must be completed manually."
            ) from None

    def close(self) -> None:
        try:
            if self._browser is not None:
                from playwright.sync_api import Error
                with suppress(Error):
                    self._browser.close()
        finally:
            if self._playwright is not None:
                self._playwright.stop()


_active: ContextVar[BrowserHandoff | None] = ContextVar("browser_auth", default=None)


@contextmanager
def browser_auth_scope(cancelled: threading.Event | None = None):
    """Bind a temporary handoff to one research operation (not the server lifetime)."""
    session = BrowserHandoff(cancelled) if os.getenv(BROWSER_AUTH_ENV) == "1" else None
    token = _active.set(session)
    try:
        yield
    finally:
        _active.reset(token)
        if session is not None:
            session.close()


def read_authenticated(url: str, policy: BrowserAuthPolicy) -> str:
    policy.validate(url)
    session = _active.get()
    if session is None:
        raise BrowserAuthError(
            f"Sign-in required. Enable {BROWSER_AUTH_ENV}=1 on a local graphical desktop "
            "and use make install-browser, or review the source manually."
        )
    return session.read(url, policy)
