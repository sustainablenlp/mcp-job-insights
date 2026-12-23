"""Offline tests for explicit site-agnostic authentication and session transfer."""

from __future__ import annotations

import asyncio
import threading
from unittest.mock import Mock

import httpx
import pytest

from client import auth_registry, browser_auth
from client.auth_registry import AuthProvider
from client.auth_sessions import AuthenticationBroker
from client.browser_auth import BrowserAuthError, BrowserAuthPolicy, read_preferred_authenticated
from client.layoff_http import LayoffHTTP, SourceAccessError

pytestmark = pytest.mark.unit
POLICY = BrowserAuthPolicy("Example", "example.test", r"/report/[a-z]+")
URL = "https://example.test/report/acme"


@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setenv("JOB_INSIGHTS_BROWSER_AUTH", "1")
    calls = []
    context = object()

    def prepare(company):
        calls.append(("preflight", threading.get_ident(), company))
        return URL

    def offer(self, policy):
        calls.append(("offer", threading.get_ident(), policy.name))
        return True

    def read(self, url, policy):
        calls.append(("read", threading.get_ident(), url))
        self._contexts.setdefault(policy.host, context)
        assert self._contexts[policy.host] is context
        return "<h1>Permitted evidence</h1>"

    def close(self):
        calls.append(("close", threading.get_ident(), None))
        self._contexts.clear()

    monkeypatch.setattr(browser_auth.BrowserHandoff, "offer_sign_in", offer)
    monkeypatch.setattr(browser_auth.BrowserHandoff, "_read", read)
    monkeypatch.setattr(browser_auth.BrowserHandoff, "close", close)
    providers = {"example": AuthProvider(POLICY, True, prepare, ("report",))}
    return providers, calls


def report():
    return read_preferred_authenticated(URL, POLICY)


def test_explicit_handoff_transfers_context_to_one_matching_tool(setup):
    providers, calls = setup
    broker = AuthenticationBroker(providers)
    async def run():
        assert (await broker.authenticate(None, None))["providers"][0]["provider"] == "example"
        result = await broker.authenticate("example", "Acme")
        assert result["status"] == "browser_ready"
        assert "Permitted evidence" not in str(result)
        token = result["auth_session_id"]
        assert len(token) >= 24
        assert [call[0] for call in calls] == ["preflight", "offer", "read"]
        # An unrelated operation must not see or consume the prepared context.
        with pytest.raises(BrowserAuthError, match="does not match"):
            await broker.research(lambda: pytest.fail("Unrelated operation ran"), auth_session_id=token)
        assert await broker.research(report, auth_session_id=token) == "<h1>Permitted evidence</h1>"
        with pytest.raises(BrowserAuthError, match="already been used"):
            await broker.research(report, auth_session_id=token)
        assert [call[0] for call in calls] == ["preflight", "offer", "read", "read", "close"]
        assert len({call[1] for call in calls}) == 1
    try:
        asyncio.run(run())
    finally:
        broker.close()


def test_public_only_decision_transfers_without_reprompt(setup, monkeypatch):
    providers, calls = setup
    offer = Mock(return_value=False)
    monkeypatch.setattr(browser_auth.BrowserHandoff, "offer_sign_in", offer)
    broker = AuthenticationBroker(providers)
    async def run():
        prepared = await broker.authenticate("example", "Acme")
        assert prepared["status"] == "public_only"
        assert await broker.research(report, auth_session_id=prepared["auth_session_id"]) is None
        assert offer.call_count == 1
        assert "read" not in [c[0] for c in calls]
    try:
        asyncio.run(run())
    finally:
        broker.close()


def test_ordinary_research_still_prompts_and_closes_per_call(setup):
    providers, calls = setup
    broker = AuthenticationBroker(providers)
    async def run():
        for _ in range(2):
            assert await broker.research(report) == "<h1>Permitted evidence</h1>"
        assert [c[0] for c in calls] == ["offer", "read", "close"] * 2
    try:
        asyncio.run(run())
    finally:
        broker.close()


@pytest.mark.parametrize("reason", ["Permission denied.", "robots.txt disallows access."])
def test_preflight_denials_never_open_provider_browser(setup, reason):
    providers, calls = setup
    def blocked(company):
        raise SourceAccessError(reason)
    broker = AuthenticationBroker({"example": AuthProvider(POLICY, True, blocked, ("report",))})
    try:
        result = asyncio.run(broker.authenticate("example", "Acme"))
        assert result["status"] == "unavailable"
        assert result["note"] == reason
        assert "auth_session_id" not in result
        assert [c[0] for c in calls] == ["close"]
    finally:
        broker.close()


def test_failed_human_handoff_has_no_reusable_session(setup, monkeypatch):
    providers, calls = setup
    monkeypatch.setattr(browser_auth.BrowserHandoff, "_read",
                        Mock(side_effect=BrowserAuthError("Human cancelled.")))
    broker = AuthenticationBroker(providers)
    try:
        result = asyncio.run(broker.authenticate("example", "Acme"))
        assert result["status"] == "unavailable"
        assert "cancelled" in result["note"]
        assert "auth_session_id" not in result
        assert calls[-1][0] == "close"
    finally:
        broker.close()


def test_headless_or_unregistered_provider_cannot_visit_web(setup, monkeypatch):
    providers, calls = setup
    monkeypatch.setenv("JOB_INSIGHTS_BROWSER_AUTH", "0")
    broker = AuthenticationBroker(providers)
    async def run():
        result = await broker.authenticate("example", "Acme")
        assert result["status"] == "unavailable"
        assert "auth_session_id" not in result
        with pytest.raises(ValueError, match="Unsupported"):
            await broker.authenticate("https://unknown.test/", None)
        with pytest.raises(ValueError, match="requires a company"):
            await broker.authenticate("example", "")
        assert calls == []
    try:
        asyncio.run(run())
    finally:
        broker.close()


def test_unused_explicit_session_expires_and_closes_on_worker(setup, monkeypatch):
    providers, calls = setup
    closed = threading.Event()
    original = browser_auth.BrowserHandoff.close
    def close(self):
        original(self)
        closed.set()
    monkeypatch.setattr(browser_auth.BrowserHandoff, "close", close)
    broker = AuthenticationBroker(providers, lease_seconds=0.05)
    async def run():
        prepared = await broker.authenticate("example", "Acme")
        assert await asyncio.to_thread(closed.wait, 2)
        with pytest.raises(BrowserAuthError, match="expired"):
            await broker.research(report, auth_session_id=prepared["auth_session_id"])
        assert len({c[1] for c in calls}) == 1
    try:
        asyncio.run(run())
    finally:
        broker.close()


def test_release_and_replacement_revoke_prior_handles(setup):
    providers, calls = setup
    broker = AuthenticationBroker(providers)
    async def run():
        first = await broker.authenticate("example", "Acme")
        second = await broker.authenticate("example", "Acme")
        assert first["auth_session_id"] != second["auth_session_id"]
        assert await broker.release(first["auth_session_id"]) == {"status": "not_found"}
        assert await broker.release(second["auth_session_id"]) == {"status": "closed"}
        with pytest.raises(BrowserAuthError, match="expired"):
            await broker.research(report, auth_session_id=second["auth_session_id"])
        assert [c[0] for c in calls].count("close") == 2
    try:
        asyncio.run(run())
    finally:
        broker.close()


def test_trueup_registry_preflight_checks_permission_and_robots_only(monkeypatch):
    spec = auth_registry.AUTH_PROVIDERS["trueup"]
    monkeypatch.setattr(auth_registry, "trueup_permitted", lambda: False)
    http = Mock()
    monkeypatch.setattr(auth_registry, "LayoffHTTP", http)
    with pytest.raises(SourceAccessError, match="permission"):
        spec.prepare_url(None)
    http.assert_not_called()

    calls = []
    def reply(request):
        calls.append(str(request.url))
        assert request.url.path == "/robots.txt"
        return httpx.Response(200, text="User-agent: *\nDisallow:")
    allowed_http = LayoffHTTP(transport=httpx.MockTransport(reply))
    monkeypatch.setattr(auth_registry, "LayoffHTTP", lambda: allowed_http)
    monkeypatch.setattr(auth_registry, "trueup_permitted", lambda: True)
    assert spec.prepare_url(None) == "https://www.trueup.io/layoffs"
    assert calls == ["https://www.trueup.io/robots.txt"]


def test_authentication_registry_verifies_search_urls_without_evidence(monkeypatch):
    for provider, cls_name, method, expected_url in [
        ("blind", "BlindClient", "topic_url", "https://www.teamblind.com/company/Acme/posts/acme-culture"),
        ("myvisajobs", "MyVisaJobsClient", "_search_url", "https://www.myvisajobs.com/employers/search.aspx?CompanyName=Acme"),
    ]:
        client = Mock()
        getattr(client, method).return_value = expected_url
        monkeypatch.setattr(auth_registry, cls_name, Mock(return_value=client))
        spec = auth_registry.AUTH_PROVIDERS[provider]
        target = spec.prepare_url("Acme")
        spec.policy.validate(target)
        client.check_research_url.assert_called_once_with(expected_url)
        client._request.assert_not_called()
        client.close.assert_called_once()


def test_cancelled_authentication_does_not_leave_a_transferable_session(setup, monkeypatch):
    providers, calls = setup
    started = threading.Event()
    unblock = threading.Event()

    def interrupted_read(self, url, policy):
        started.set()
        assert unblock.wait(3)
        return "<h1>Human page</h1>"

    monkeypatch.setattr(browser_auth.BrowserHandoff, "_read", interrupted_read)
    broker = AuthenticationBroker(providers)

    async def run():
        task = asyncio.create_task(broker.authenticate("example", "Acme"))
        try:
            assert await asyncio.to_thread(started.wait, 2)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        finally:
            unblock.set()
        # Release is serialized behind the cancelled authentication call.
        await broker.release("unknown")
        assert broker._leases == {}
        assert [call[0] for call in calls][-1] == "close"

    try:
        asyncio.run(run())
    finally:
        broker.close()
