"""Opt-in, human-controlled authentication for permitted research pages.

No terminal reads (stdin is MCP transport), credential handling, cookie export,
persistent profile, or authenticated HTML cache. A scope owns one temporary
browser context per provider for the duration of one research call.
"""

from __future__ import annotations

from contextlib import contextmanager, suppress
from contextvars import ContextVar
from html import escape
import os
import re
import threading
import time
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

BROWSER_AUTH_ENV = "JOB_INSIGHTS_BROWSER_AUTH"
AUTH_HOSTS = {"www.teamblind.com", "www.myvisajobs.com"}
HANDOFF_TIMEOUT_SECONDS = 120
MAX_HTML_BYTES = 2_000_000
AUTH_HEADING = re.compile(
    r"(?:myvisajobs |blind |teamblind )?(?:sign in|log in|login)"
    r"(?: required| to continue| to myvisajobs| to blind| to teamblind)?"
    r"(?: myvisajobs| blind| teamblind)?"
)
CHALLENGE_HEADING = re.compile(
    r"(?:access denied|verify you are human|just a moment|security check|"
    r"attention required|too many requests)(?: .*)?"
)
AUTH_PATH = re.compile(r"(?:^|/)(?:login|log-in|signin|sign-in|sso|oauth2?|authorize|auth|account/login)(?:[/.]|$)", re.I)


class BrowserAuthError(RuntimeError):
    """An authentication attempt could not safely resume."""


def access_page_kind(html: str) -> str | None:
    """Distinguish sign-in interstitials from explicit access challenges."""
    soup = BeautifulSoup(html, "html.parser")
    headings = [" ".join(re.findall(r"[a-z0-9]+", node.get_text(" ", strip=True).casefold()))
                for node in soup.select("title, h1")]
    if any(CHALLENGE_HEADING.fullmatch(heading) for heading in headings) or soup.select_one(
        "iframe[src*='captcha'], iframe[title*='captcha' i], #challenge-form"
    ):
        return "challenge"
    if any(AUTH_HEADING.fullmatch(heading) for heading in headings) or soup.select_one(
        "form input[type=password]"
    ):
        return "sign_in"
    return None


def is_auth_redirect(url: str) -> bool:
    """Only an explicit login/SSO destination qualifies; arbitrary redirects do not."""
    parsed = urlsplit(url)
    return parsed.scheme == "https" and bool(parsed.hostname) and bool(AUTH_PATH.search(parsed.path))


def verify_destination(expected: str, actual: str) -> None:
    """Never read from an identity provider, different page, or tokenized redirect."""
    try:
        a, b = urlsplit(expected), urlsplit(actual)
        if (a.scheme == b.scheme == "https" and a.netloc == b.netloc
                and a.netloc in AUTH_HOSTS and a.path.rstrip("/") == b.path.rstrip("/")
                and a.query == b.query and not b.fragment):
            return
    except ValueError:
        pass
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

    def read(self, url: str) -> str:
        host = urlsplit(url).netloc
        if host in self._failed_hosts:
            raise BrowserAuthError("Earlier authentication handoff stopped; no automatic retry.")
        try:
            return self._read(url)
        except BrowserAuthError:
            self._failed_hosts.add(host)
            raise

    def _read(self, url: str) -> str:
        verify_destination(url, url)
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
            host = urlsplit(url).netloc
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
                    f'<p>Source: {escape(host)}</p><p>Requested page: <code>{escape(url)}</code></p>'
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
                        verify_destination(url, page.url)
                        if page.locator("input[type=password]:visible, iframe[title*='captcha' i]:visible, iframe[src*='captcha' i]:visible, #challenge-form:visible").count():
                            raise BrowserAuthError("Sign-in or verification is still visible; no evidence was read.")
                        body = page.evaluate(SNAPSHOT)
                        if len(body.encode("utf-8")) > MAX_HTML_BYTES:
                            raise BrowserAuthError("Rendered research page exceeded the safety limit.")
                        if access_page_kind(body):
                            raise BrowserAuthError("Authentication or access challenge remains; no evidence was read.")
                        verify_destination(url, page.url)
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


def read_authenticated(url: str) -> str:
    session = _active.get()
    if session is None:
        raise BrowserAuthError(
            f"Sign-in required. Enable {BROWSER_AUTH_ENV}=1 on a local graphical desktop "
            "and use make install-browser, or review the source manually."
        )
    return session.read(url)
