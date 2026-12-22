"""Default-enabled providers ask for real permission before their first request."""
from unittest.mock import Mock

import pytest

from client import browser_auth, source_permissions
from client.blind_client import BLIND_PERMISSION_ENV, blind_requests_enabled
from client.trueup_client import TRUEUP_PERMISSION_ENV, trueup_permitted

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def unset_permissions(monkeypatch):
    monkeypatch.delenv(BLIND_PERMISSION_ENV, raising=False)
    monkeypatch.delenv(TRUEUP_PERMISSION_ENV, raising=False)
    monkeypatch.setattr(source_permissions, "_decisions", {})
    monkeypatch.setenv("JOB_INSIGHTS_BROWSER_AUTH", "1")


@pytest.mark.parametrize("check,env,provider", [
    (blind_requests_enabled, BLIND_PERMISSION_ENV, "Teamblind"),
    (trueup_permitted, TRUEUP_PERMISSION_ENV, "TrueUp"),
])
def test_unset_defaults_to_confirmation_once(monkeypatch, check, env, provider):
    assert source_permissions.source_requested(env)
    prompt = Mock(return_value=True)
    monkeypatch.setattr(browser_auth.BrowserHandoff, "confirm_permission", prompt)
    with browser_auth.browser_auth_scope():
        assert check()
        assert check()
    with browser_auth.browser_auth_scope():
        assert check()
    prompt.assert_called_once_with(provider)
    monkeypatch.setenv(env, "0")
    assert not source_permissions.source_requested(env)
    assert not check()


def test_distinct_providers_require_distinct_confirmation(monkeypatch):
    prompt = Mock(side_effect=[True, False])
    monkeypatch.setattr(browser_auth.BrowserHandoff, "confirm_permission", prompt)
    with browser_auth.browser_auth_scope():
        assert blind_requests_enabled()
        assert not trueup_permitted()
        assert not trueup_permitted()
    assert prompt.call_count == 2


@pytest.mark.parametrize("value,expected", [("1", True), ("0", False), ("invalid", False)])
def test_explicit_environment_is_authoritative(monkeypatch, value, expected):
    monkeypatch.setenv(BLIND_PERMISSION_ENV, value)
    monkeypatch.setenv(TRUEUP_PERMISSION_ENV, value)
    prompt = Mock(side_effect=AssertionError("Explicit setting must not prompt"))
    monkeypatch.setattr(browser_auth.BrowserHandoff, "confirm_permission", prompt)
    with browser_auth.browser_auth_scope():
        assert blind_requests_enabled() == expected
        assert trueup_permitted() == expected
    prompt.assert_not_called()


def test_no_desktop_scope_does_not_assume_permission(monkeypatch):
    assert not blind_requests_enabled()
    assert not trueup_permitted()
    monkeypatch.setenv("JOB_INSIGHTS_BROWSER_AUTH", "0")
    with browser_auth.browser_auth_scope():
        assert not blind_requests_enabled()
        assert not trueup_permitted()
    # Headless use must not poison future desktop confirmation.
    assert source_permissions._decisions == {}


@pytest.mark.parametrize("decision,expected", [("confirm", True), ("cancel", False), ("closed", None)])
def test_confirmation_is_offline_and_never_visits_provider(monkeypatch, decision, expected):
    import playwright.sync_api

    runtime = Mock()
    monkeypatch.setattr(playwright.sync_api, "sync_playwright", lambda: runtime)
    browser = runtime.start.return_value.chromium.launch.return_value
    context = browser.new_context.return_value
    page = context.new_page.return_value
    page.is_closed.return_value = decision == "closed"
    page.evaluate.return_value = decision
    handoff = browser_auth.BrowserHandoff()
    try:
        if expected is None:
            with pytest.raises(browser_auth.BrowserAuthError, match="closed"):
                handoff.confirm_permission("TrueUp")
        else:
            assert handoff.confirm_permission("TrueUp") == expected
        browser.new_context.assert_called_once_with(
            offline=True, accept_downloads=False, service_workers="block"
        )
        page.goto.assert_not_called()
        assert "prior written permission" in page.set_content.call_args.args[0]
        context.close.assert_called_once()
    finally:
        handoff.close()


@pytest.mark.parametrize("answer", [True, False])
def test_default_confirmation_precedes_provider_access(monkeypatch, tmp_path, answer):
    from client.blind_client import BlindClient, BlindPermissionRequired
    from client.layoff_http import SourceAccessError
    from client.trueup_client import trueup_layoffs

    events = []
    def confirm(self, provider):
        events.append(provider)
        return answer

    monkeypatch.setattr(browser_auth.BrowserHandoff, "confirm_permission", confirm)
    def choose_public(self, policy):
        events.append("Blind sign-in offer")
        return False
    monkeypatch.setattr(browser_auth.BrowserHandoff, "offer_sign_in", choose_public)
    blind = BlindClient(tmp_path)
    robots = Mock()
    robots.can_fetch.return_value = True
    monkeypatch.setattr(blind, "_load_robots", Mock(side_effect=lambda: (events.append("blind robots"), robots)[1]))
    monkeypatch.setattr(blind, "_request", Mock(return_value="<h1>Public report</h1>"))
    http = Mock()
    http.fetch.side_effect = lambda *a, **kw: (events.append("trueup fetch"), "<h1>Unknown layout</h1>")[1]
    with browser_auth.browser_auth_scope():
        try:
            if answer:
                assert blind._get_allowed(blind.topic_url("Acme", "culture")) == "<h1>Public report</h1>"
                with pytest.raises(SourceAccessError, match="update date"):
                    trueup_layoffs("Acme", http)
            else:
                with pytest.raises(BlindPermissionRequired):
                    blind._get_allowed(blind.topic_url("Acme", "culture"))
                with pytest.raises(SourceAccessError, match=TRUEUP_PERMISSION_ENV):
                    trueup_layoffs("Acme", http)
        finally:
            blind.close()
    assert events == (["Teamblind", "blind robots", "Blind sign-in offer", "TrueUp", "trueup fetch"] if answer else ["Teamblind", "TrueUp"])


@pytest.mark.parametrize("check,env", [
    (blind_requests_enabled, BLIND_PERMISSION_ENV),
    (trueup_permitted, TRUEUP_PERMISSION_ENV),
])
def test_prompt_failure_is_not_remembered_as_denial(monkeypatch, check, env):
    prompt = Mock(side_effect=[browser_auth.BrowserAuthError("Chrome could not open."), True])
    monkeypatch.setattr(browser_auth.BrowserHandoff, "_offline_choice", prompt)
    with browser_auth.browser_auth_scope():
        for _ in range(2):
            with pytest.raises(RuntimeError, match="permission prompt failed: Chrome could not open"):
                check()
    assert prompt.call_count == 1
    assert env not in source_permissions._decisions
    with browser_auth.browser_auth_scope():
        # A new tool call can prompt again; the first failure was not a denial.
        # The mock must return the actual confirmation decision string.
        prompt.side_effect = None
        prompt.return_value = "confirm"
        assert check()
    assert prompt.call_count == 2


def test_failed_permission_prompt_is_reported_in_report_and_no_provider_requested(monkeypatch, tmp_path):
    from client.blind_client import BlindClient
    from job_insights.culture import CultureResearch
    from job_insights.layoffs import LayoffResearch
    from client.layoff_http import SourceAccessError

    monkeypatch.setattr(browser_auth.BrowserHandoff, "_offline_choice",
                        Mock(side_effect=browser_auth.BrowserAuthError("Local Chrome unavailable.")))
    blind = BlindClient(tmp_path)
    blind._request = Mock(side_effect=AssertionError("Blind provider request attempted"))
    try:
        with browser_auth.browser_auth_scope():
            result = CultureResearch(blind).culture_reviews("Acme", 1)
        assert result["sources"][0]["status"] == "blocked"
        assert "Local Chrome unavailable" in result["sources"][0]["note"]
        blind._request.assert_not_called()
    finally:
        blind.close()
    http = Mock()
    http.fetch.side_effect = SourceAccessError("No public reports available.")
    monkeypatch.delenv("JOB_INSIGHTS_SEC_CONTACT_EMAIL", raising=False)
    with browser_auth.browser_auth_scope():
        result = LayoffResearch(http).layoff_history("Acme")
    trueup = next(source for source in result["sources"] if source["source"] == "TrueUp")
    assert trueup["status"] == "unavailable"
    assert "Local Chrome unavailable" in trueup["note"]
    assert all("trueup.io" not in str(call) for call in http.fetch.call_args_list)
