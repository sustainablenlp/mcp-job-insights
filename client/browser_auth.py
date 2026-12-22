"""Opt-in, human-controlled authentication for permitted research pages.

No terminal reads (stdin is MCP transport), credential handling, cookie export,
persistent profile, or authenticated HTML cache. A normal scope owns temporary
contexts for one research call; explicit authentication may transfer a short-lived
in-memory context to one subsequent research call on the same browser worker.
"""

from __future__ import annotations

from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass
from html import escape
import os
import re
import threading
import sys
import time
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup

BROWSER_AUTH_ENV = "JOB_INSIGHTS_BROWSER_AUTH"
BROWSER_CHANNEL_ENV = "JOB_INSIGHTS_BROWSER_CHANNEL"
DEFAULT_BROWSER_CHANNEL = "chrome"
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


def launch_browser(playwright, *, headless: bool):
    """Use installed stable Chrome unless bundled Chromium is explicitly selected."""
    from playwright.sync_api import Error

    channel = os.getenv(BROWSER_CHANNEL_ENV, DEFAULT_BROWSER_CHANNEL)
    if channel not in {"chrome", "chromium"}:
        raise BrowserAuthError(f"{BROWSER_CHANNEL_ENV} must be chrome or chromium.")
    try:
        if channel == "chrome":
            return playwright.chromium.launch(channel="chrome", headless=headless)
        return playwright.chromium.launch(headless=headless)
    except Error:
        if channel == "chrome":
            raise BrowserAuthError(
                "Could not launch installed Google Chrome. Install/update Chrome on the local "
                f"desktop, or explicitly choose {BROWSER_CHANNEL_ENV}=chromium and use "
                "make install-browser. No browser fallback was attempted."
            ) from None
        raise BrowserAuthError(
            "Could not launch bundled Chromium. Run make install-browser "
            f"with {BROWSER_CHANNEL_ENV}=chromium on the local desktop."
        ) from None


def check_browser() -> None:
    """Preflight the selected browser without opening a visible window or visiting a site."""
    from playwright.sync_api import Error, sync_playwright

    try:
        with sync_playwright() as playwright:
            browser = launch_browser(playwright, headless=True)
            browser.close()
    except Error:
        raise BrowserAuthError("Could not initialize Playwright for browser authentication.") from None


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
    """Lazy temporary Chrome/Chromium session with a separate, local control tab."""

    def __init__(self, cancelled: threading.Event | None = None) -> None:
        self._cancelled = cancelled or threading.Event()
        self._playwright = None
        self._browser = None
        self._contexts = {}
        self._failed_hosts = set()
        self._sign_in_choices: dict[str, bool] = {}
        self._permission_failures: dict[str, str] = {}
        self._deadline = None
        self._transfer_requested = False

    def prepare_for_transfer(self) -> None:
        """Tell the human that the access choice will be used in the next research call."""
        self._transfer_requested = True

    def resume_for_research(self, cancelled: threading.Event) -> None:
        """Reset call-local state, preserving only the chosen access and live context."""
        self._cancelled = cancelled
        self._deadline = None
        self._permission_failures.clear()
        self._failed_hosts.clear()
        self._transfer_requested = False

    def _start_browser(self, sync_playwright) -> None:
        if self._browser is None:
            self._playwright = sync_playwright().start()
            try:
                self._browser = launch_browser(self._playwright, headless=False)
            except BrowserAuthError:
                self._playwright.stop()
                self._playwright = None
                raise

    def _offline_choice(self, markup: str, choices: set[str]) -> str:
        """Wait for an explicit local human choice without provider traffic."""
        if self._cancelled.is_set():
            raise BrowserAuthError("MCP tool call cancelled.")
        deadline = time.monotonic() + HANDOFF_TIMEOUT_SECONDS
        try:
            from playwright.sync_api import Error, sync_playwright
        except ImportError:
            raise BrowserAuthError("Playwright is unavailable; use a local desktop.") from None
        try:
            self._start_browser(sync_playwright)
            context = self._browser.new_context(
                offline=True, accept_downloads=False, service_workers="block",
            )
            try:
                page = context.new_page()
                page.set_content(markup)
                page.bring_to_front()
                while time.monotonic() < deadline:
                    if self._cancelled.is_set():
                        raise BrowserAuthError("MCP tool call cancelled.")
                    if page.is_closed():
                        raise BrowserAuthError("Human prompt closed; handoff cancelled.")
                    decision = page.evaluate("document.body.dataset.decision || ''")
                    if decision in choices:
                        return decision
                    page.wait_for_timeout(250)
                raise BrowserAuthError("Human prompt timed out; no evidence was read.")
            finally:
                with suppress(Error):
                    context.close()
        except Error:
            raise BrowserAuthError("Could not display the local human prompt.") from None

    def confirm_permission(self, provider: str) -> bool:
        """Ask for prior provider authorization in an offline local window."""
        if provider in self._permission_failures:
            raise BrowserAuthError(self._permission_failures[provider])
        try:
            return self._offline_choice(
                '<title>Job Insights — source permission</title>'
                '<main style="font:18px system-ui;max-width:720px;margin:60px auto">'
                f'<h1>Confirm {escape(provider)} permission</h1>'
                '<p>This window is offline. No request has been sent to this provider.'
                '</p><p>Only continue if you have prior written permission from the provider '
                'covering automated access, collection and use of the evidence. '
                'Having an account or being able to sign in is not sufficient.</p>'
                '<p>Your choice applies for this MCP server process. '
                'If you do not have permission, choose Skip.</p>'
                '<button onclick="document.body.dataset.decision=\'confirm\'">I have permission</button> '
                '<button onclick="document.body.dataset.decision=\'cancel\'">Skip source</button></main>',
                {"confirm", "cancel"},
            ) == "confirm"
        except BrowserAuthError as exc:
            # A failed or closed window is not a human permission decision.
            # Fail closed for this tool call but do not persist a denial.
            self._permission_failures[provider] = str(exc)
            raise

    def check_prompt(self) -> None:
        """Verify the local desktop prompt without requesting source permission."""
        decision = self._offline_choice(
            '<title>Job Insights — browser diagnostic</title>'
            '<main style="font:18px system-ui;max-width:720px;margin:60px auto">'
            '<h1>Local browser handoff test</h1>'
            '<p>This offline diagnostic does not visit any website, sign in, or grant source permission. '
            'Click Continue if you can see this window.</p>'
            '<button onclick="document.body.dataset.decision=\'continue\'">Continue</button> '
            '<button onclick="document.body.dataset.decision=\'cancel\'">Cancel</button></main>',
            {"continue", "cancel"},
        )
        if decision != "continue":
            raise BrowserAuthError("Local browser diagnostic cancelled.")

    def offer_sign_in(self, policy: BrowserAuthPolicy) -> bool:
        """Offer authenticated research before opening the source's evidence page."""
        choice = self._offline_choice(
            '<title>Job Insights — choose research access</title>'
            '<main style="font:18px system-ui;max-width:720px;margin:60px auto">'
            f'<h1>Sign in to {escape(policy.name)}?</h1>'
            '<p>Sign in yourself in an isolated browser window to research permitted pages, '
            'or decline sign-in and use only public evidence. '
            + ('This choice and any authenticated browser session can be used for one subsequent research call within five minutes. '
               if self._transfer_requested else 'This choice applies to the current tool call. ')
            + 'Your credentials will not be collected by the server.</p>'
            '<button onclick="document.body.dataset.decision=\'sign_in\'">Sign in</button> '
            '<button onclick="document.body.dataset.decision=\'public\'">Use public evidence only</button> '
            '<button onclick="document.body.dataset.decision=\'cancel\'">Cancel research</button></main>',
            {"sign_in", "public", "cancel"},
        )
        if choice == "cancel":
            raise BrowserAuthError("Human authentication prompt cancelled.")
        return choice == "sign_in"

    def public_only(self, policy: BrowserAuthPolicy) -> bool:
        return self._sign_in_choices.get(policy.host) is False

    def prefer_authenticated(self, url: str, policy: BrowserAuthPolicy) -> str | None:
        """Choose access once per provider per call; None means explicitly declined."""
        policy.validate(url)
        host = policy.host
        if host in self._failed_hosts:
            raise BrowserAuthError("Earlier authentication handoff stopped; no automatic retry.")
        if host not in self._sign_in_choices:
            try:
                self._sign_in_choices[host] = self.offer_sign_in(policy)
            except BrowserAuthError:
                self._failed_hosts.add(host)
                raise
        if self.public_only(policy):
            return None
        return self.read(url, policy)

    def read(self, url: str, policy: BrowserAuthPolicy) -> str:
        policy.validate(url)
        host = policy.host
        if self.public_only(policy):
            raise BrowserAuthError("You selected public evidence only; sign-in was not attempted.")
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
            self._start_browser(sync_playwright)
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
                    'using the site’s normal authentication (even if the page is already publicly visible, '
                    'if you opted for sign-in), then return to the requested page (copy the URL above if necessary). '
                    'Do not send credentials to your agent. Return here and select Continue '
                    + ('when the research page is visible to prepare the browser for one subsequent research call. No evidence is returned yet. '
                       if self._transfer_requested else 'when the research page is visible to return parsed evidence to your MCP client. ')
                    + 'If blocked, cancel.</p>'
                    '<button id="continue" onclick="document.body.dataset.decision=\'continue\'">Continue</button> '
                    '<button id="cancel" onclick="document.body.dataset.decision=\'cancel\'">Cancel</button></main>'
                )
                try:
                    response = page.goto(url, wait_until="domcontentloaded", timeout=15_000)
                    if response is not None and response.status in (403, 429):
                        raise BrowserAuthError(f"Research page denied access (HTTP {response.status}); no retry.")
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
                "Browser handoff could not complete. Use a local graphical desktop and "
                "make install-browser; sign-in must be completed manually."
            ) from None

    def close(self) -> None:
        browser, playwright = self._browser, self._playwright
        self._browser = self._playwright = None
        self._contexts.clear()
        try:
            if browser is not None:
                from playwright.sync_api import Error
                with suppress(Error):
                    browser.close()
        finally:
            if playwright is not None:
                from playwright.sync_api import Error
                with suppress(Error):
                    playwright.stop()


_active: ContextVar[BrowserHandoff | None] = ContextVar("browser_auth", default=None)


@contextmanager
def bind_browser_handoff(session: BrowserHandoff | None):
    """Bind a caller-owned context without changing its lifetime."""
    token = _active.set(session)
    try:
        yield
    finally:
        _active.reset(token)


@contextmanager
def browser_auth_scope(cancelled: threading.Event | None = None):
    """Bind a temporary handoff to one research operation (not the server lifetime)."""
    session = BrowserHandoff(cancelled) if os.getenv(BROWSER_AUTH_ENV) == "1" else None
    try:
        with bind_browser_handoff(session):
            yield
    finally:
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
    if session.public_only(policy):
        raise BrowserAuthError("You selected public evidence only; sign-in was not attempted.")
    return session.read(url, policy)


def read_preferred_authenticated(url: str, policy: BrowserAuthPolicy) -> str | None:
    """Offer sign-in before evidence retrieval when a native browser scope exists."""
    policy.validate(url)
    session = _active.get()
    return session.prefer_authenticated(url, policy) if session is not None else None


def confirm_source_permission(provider: str) -> bool | None:
    """Request a human decision if a native local browser scope is available."""
    session = _active.get()
    return session.confirm_permission(provider) if session is not None else None



def handoff_status(*, interactive: bool = False) -> dict[str, object]:
    """Report the MCP process's real browser configuration, not the agent's browser."""
    enabled = os.getenv(BROWSER_AUTH_ENV) == "1"
    channel = os.getenv(BROWSER_CHANNEL_ENV, DEFAULT_BROWSER_CHANNEL)
    result: dict[str, object] = {
        "source": "job-insights local browser handoff",
        "enabled": enabled,
        "browser_channel": channel if channel in {"chrome", "chromium"} else "invalid",
        "platform": sys.platform,
        "status": "configured" if enabled else "disabled",
        "provider_requests": 0,
    }
    if not enabled:
        result["note"] = (
            "This MCP process is noninteractive. Use the native desktop Make launch "
            "(make run) instead of Docker/remote stdio, and restart your MCP client."
        )
    elif channel not in {"chrome", "chromium"}:
        result.update(status="unavailable", note=f"{BROWSER_CHANNEL_ENV} must be chrome or chromium.")
    elif interactive:
        scoped = _active.get()
        session = scoped if scoped is not None else BrowserHandoff()
        try:
            session.check_prompt()
        except BrowserAuthError as exc:
            result.update(status="unavailable", note=str(exc))
        else:
            result.update(status="ready", note="The operator confirmed the offline local browser prompt.")
        finally:
            if scoped is None:
                session.close()
    else:
        result["note"] = "Configured only; call check_browser_handoff(interactive=True) to verify the headed local window."
    return result


if __name__ == "__main__":
    if sys.argv[1:] == ["--check-browser"]:
        try:
            check_browser()
        except (BrowserAuthError, ImportError) as exc:
            raise SystemExit(str(exc)) from None
    elif sys.argv[1:] == ["--check-handoff"]:
        import json
        result = handoff_status(interactive=True)
        print(json.dumps(result, indent=2))
        if result["status"] != "ready":
            raise SystemExit(1)
    else:
        raise SystemExit("Usage: python -m client.browser_auth --check-browser | --check-handoff")
