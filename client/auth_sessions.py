"""One-use authentication handoff broker with a thread-affine browser worker."""

from __future__ import annotations

import asyncio
import logging
import os
import secrets
import threading
import time
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

from client.auth_registry import AUTH_PROVIDERS, AuthProvider
from client.blind_client import BlindError
from client.browser_auth import (
    BROWSER_AUTH_ENV, BrowserAuthError, BrowserHandoff, bind_browser_handoff, browser_auth_scope,
)
from client.layoff_http import SourceAccessError
from client.myvisajobs_client import MyVisaJobsError

LEASE_SECONDS = 300
MAX_PENDING_SESSIONS = 4
logger = logging.getLogger(__name__)


@dataclass
class _Lease:
    provider: str
    session: BrowserHandoff
    expires_at: float
    timer: threading.Timer


class AuthenticationBroker:
    """Own browser contexts on a single worker for the lifetime of the MCP server.

    Ordinary research keeps a call-local context. Explicit authentication can
    retain a provider context offline for a single matching research call.
    All session state stays in Playwright memory; the opaque ID contains no
    cookies or credentials and is useless outside this MCP process.
    """

    def __init__(
        self, providers: Mapping[str, AuthProvider] = AUTH_PROVIDERS,
        *, lease_seconds: float = LEASE_SECONDS,
    ) -> None:
        self._providers = dict(providers)
        self._lease_seconds = lease_seconds
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="job-insights-browser")
        self._leases: dict[str, _Lease] = {}
        self._closed = False

    def list_providers(self) -> list[dict[str, Any]]:
        return [
            {"provider": key, "name": spec.policy.name, "requires_company": spec.requires_company,
             "research_tools": list(spec.research_tools)}
            for key, spec in self._providers.items()
        ]

    async def _submit(self, function, *args, **kwargs):
        cancelled = threading.Event()
        future = self._worker.submit(function, cancelled, *args, **kwargs)
        try:
            return await asyncio.wrap_future(future)
        except asyncio.CancelledError:
            cancelled.set()
            if function == self._authenticate:
                # If cancellation races with a successful preparation, revoke
                # the unclaimed handle and dispose of its browser on the worker.
                def revoke_unclaimed(completed):
                    if completed.cancelled():
                        return
                    try:
                        result = completed.result()
                    except Exception:
                        return
                    if token := result.get("auth_session_id"):
                        self._queue_expiration(token)
                future.add_done_callback(revoke_unclaimed)
            raise

    async def authenticate(self, provider: str | None, company: str | None) -> dict[str, Any]:
        if provider is None:
            return {"status": "providers", "providers": self.list_providers()}
        return await self._submit(self._authenticate, provider, company)

    def _authenticate(
        self, cancelled: threading.Event, provider: str, company: str | None,
    ) -> dict[str, Any]:
        self._purge_expired()
        key = provider.strip().lower()
        spec = self._providers.get(key)
        if spec is None:
            raise ValueError("Unsupported authentication provider; call authenticate_source() to list registered providers.")
        company = company.strip() if company is not None else None
        if spec.requires_company and not company:
            raise ValueError(f"{spec.policy.name} authentication requires a company name.")
        if os.getenv(BROWSER_AUTH_ENV) != "1":
            return {"provider": key, "status": "unavailable", "note": "Native desktop browser authentication is disabled. Use local make run."}
        if cancelled.is_set():
            raise BrowserAuthError("MCP tool call cancelled.")
        # Only one pending context per provider. Starting another login revokes it.
        for token, lease in list(self._leases.items()):
            if lease.provider == key:
                self._discard(token)
        if len(self._leases) >= MAX_PENDING_SESSIONS:
            return {
                "provider": key, "status": "unavailable",
                "note": "Too many pending authentication sessions; release or use one before requesting another.",
            }
        session = BrowserHandoff(cancelled)
        session.prepare_for_transfer()
        transferred = False
        try:
            with bind_browser_handoff(session):
                url = spec.prepare_url(company)
                spec.policy.validate(url)
                # The provider page is human-confirmed with the same safe browser
                # boundary used by ordinary research. Do not expose or retain HTML.
                rendered = session.prefer_authenticated(url, spec.policy)
                del rendered
            if cancelled.is_set():
                raise BrowserAuthError("MCP tool call cancelled.")
            public = session.public_only(spec.policy)
            if public:
                # No authenticated context exists; close the choice window's browser.
                session.close()
            token = secrets.token_urlsafe(24)
            timer = threading.Timer(self._lease_seconds, self._queue_expiration, args=(token,))
            timer.daemon = True
            self._leases[token] = _Lease(key, session, time.monotonic() + self._lease_seconds, timer)
            try:
                timer.start()
            except RuntimeError as exc:
                self._leases.pop(token, None)
                raise BrowserAuthError("Could not schedule authentication session expiry.") from exc
            transferred = True
            return {
                "provider": key,
                "status": "public_only" if public else "browser_ready",
                "auth_session_id": token,
                "expires_in_seconds": self._lease_seconds,
                "research_tools": list(spec.research_tools),
                "note": (
                    "Use auth_session_id for one matching research call. The operator selected public evidence only."
                    if public else
                    "The operator confirmed the permitted page. Pass auth_session_id to one matching research call; "
                    "the source may still require a page confirmation or renewed login. This does not independently verify account sign-in."
                ),
            }
        except (BrowserAuthError, BlindError, MyVisaJobsError, SourceAccessError) as exc:
            return {"provider": key, "status": "unavailable", "note": str(exc)}
        finally:
            if not transferred:
                session.close()

    async def research(self, operation: Callable, *args, auth_session_id: str | None = None, **kwargs):
        return await self._submit(self._research, operation, auth_session_id, *args, **kwargs)

    def _research(self, cancelled: threading.Event, operation: Callable, token: str | None, *args, **kwargs):
        self._purge_expired()
        if cancelled.is_set():
            raise BrowserAuthError("MCP tool call cancelled.")
        logger.info("Job Insights MCP tool: %s (local browser handoff enabled: %s)",
                    operation.__name__, os.getenv(BROWSER_AUTH_ENV) == "1")
        if token is None:
            with browser_auth_scope(cancelled):
                return operation(*args, **kwargs)
        lease = self._leases.get(token)
        if lease is None:
            raise BrowserAuthError("Authentication session expired, was released, or has already been used; request a fresh handoff.")
        if os.getenv(BROWSER_AUTH_ENV) != "1":
            self._discard(token)
            raise BrowserAuthError("Native desktop browser authentication is disabled.")
        if operation.__name__ not in self._providers[lease.provider].research_tools:
            raise BrowserAuthError("Authentication session does not match this research tool.")
        # Consume before calling the research adapter. No automatic retry or
        # silent public fallback if the prepared browser session has failed.
        self._leases.pop(token)
        lease.timer.cancel()
        try:
            lease.session.resume_for_research(cancelled)
            with bind_browser_handoff(lease.session):
                return operation(*args, **kwargs)
        finally:
            lease.session.close()

    async def release(self, token: str) -> dict[str, str]:
        return await self._submit(self._release, token)

    def _release(self, cancelled: threading.Event, token: str) -> dict[str, str]:
        self._purge_expired()
        return {"status": "closed" if self._discard(token) else "not_found"}

    def _queue_expiration(self, token: str) -> None:
        # Timers never operate Playwright themselves.
        try:
            self._worker.submit(self._discard, token)
        except RuntimeError:
            pass  # Worker shutdown already closes pending contexts.

    def _purge_expired(self) -> None:
        for token, lease in list(self._leases.items()):
            if lease.expires_at <= time.monotonic():
                self._discard(token)

    def _discard(self, token: str) -> bool:
        lease = self._leases.pop(token, None)
        if lease is None:
            return False
        lease.timer.cancel()
        lease.session.close()
        return True

    def _close_all(self) -> None:
        for token in list(self._leases):
            self._discard(token)

    def close(self) -> None:
        """Close all pending contexts on their owning worker, then stop it."""
        if not self._closed:
            self._closed = True
            try:
                self._worker.submit(self._close_all).result()
            finally:
                self._worker.shutdown(wait=True)
