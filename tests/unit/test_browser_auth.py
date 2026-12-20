"""The auth fallback is an opt-in, permission-checked human handoff."""

import httpx
import pytest

from client.blind_client import BlindBlocked, BlindClient, BlindPermissionRequired, BlindUnavailable
from client.myvisajobs_client import MyVisaJobsClient

TOPIC = "<h1>Acme Culture Discussions</h1><article><a href='/post/acme'>Acme culture</a></article>"
EMPLOYERS = """<table><tr><td>1</td><td><a href='/employer/acme/'>Acme</a></td>
<td>0 / 11</td><td>0 / 2</td></tr></table>"""
SIGN_IN = "<title>Sign in to continue</title><form><input type='password'></form>"


def configured_client(client, response, robots="User-agent: *\nDisallow:"):
    client._client.close()
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=robots)
        return response
    client._client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
    return client


@pytest.mark.unit
@pytest.mark.parametrize("response", [
    httpx.Response(401),
    httpx.Response(200, text=SIGN_IN),
    httpx.Response(302, headers={"Location": "/login"}),
])
def test_blind_authentication_handoff_returns_parsed_posts_without_caching(
    tmp_path, monkeypatch, response,
):
    from client import browser_auth
    monkeypatch.setenv("JOB_INSIGHTS_BLIND_PERMISSION", "1")
    monkeypatch.setenv("JOB_INSIGHTS_BROWSER_AUTH", "1")
    client = configured_client(BlindClient(tmp_path), response)
    target = client.topic_url("Acme", "culture")
    seen = []
    def handoff(self, url):
        seen.append(url)
        return TOPIC
    monkeypatch.setattr(browser_auth.BrowserHandoff, "read", handoff)
    with browser_auth.browser_auth_scope():
        posts = client.search_blind("Acme", "culture")
    assert [post.title for post in posts] == ["Acme culture"]
    assert seen == [target]
    assert client._read_cache(target) is None
    client.close()


@pytest.mark.unit
@pytest.mark.parametrize("response,robots,permitted", [
    (httpx.Response(403), "User-agent: *\nDisallow:", True),
    (httpx.Response(429), "User-agent: *\nDisallow:", True),
    (httpx.Response(200, text="<h1>Verify you are human</h1>"), "User-agent: *\nDisallow:", True),
    (httpx.Response(401), "User-agent: *\nDisallow: /company/", True),
    (httpx.Response(401), "<html>Sign in</html>", True),
    (httpx.Response(401), "User-agent: *\nDisallow:", False),
])
def test_blind_does_not_open_browser_on_non_auth_or_policy_denial(
    tmp_path, monkeypatch, response, robots, permitted,
):
    from client import browser_auth
    monkeypatch.setenv("JOB_INSIGHTS_BLIND_PERMISSION", "1" if permitted else "0")
    monkeypatch.setenv("JOB_INSIGHTS_BROWSER_AUTH", "1")
    client = configured_client(BlindClient(tmp_path), response, robots)
    monkeypatch.setattr(browser_auth.BrowserHandoff, "read",
                        lambda *_: pytest.fail("Policy denial opened a browser"))
    with browser_auth.browser_auth_scope():
        with pytest.raises((BlindBlocked, BlindUnavailable, BlindPermissionRequired)):
            client.search_blind("Acme", "culture")
    client.close()


@pytest.mark.unit
def test_myvisajobs_authentication_handoff_uses_existing_parser(tmp_path, monkeypatch):
    from client import browser_auth
    monkeypatch.setenv("JOB_INSIGHTS_BROWSER_AUTH", "1")
    client = configured_client(MyVisaJobsClient(tmp_path), httpx.Response(200, text=SIGN_IN))
    monkeypatch.setattr(browser_auth.BrowserHandoff, "read", lambda self, url: EMPLOYERS)
    with browser_auth.browser_auth_scope():
        result = client.visa_sponsorship("Acme")
    assert result["status"] == "searched"
    assert result["employers"][0]["h1b_lca"]["total_filed"] == 11
    assert client._read_cache(client._search_url("Acme")) is None
    client.close()


@pytest.mark.unit
def test_handoff_disabled_by_default(tmp_path, monkeypatch):
    from client import browser_auth
    monkeypatch.setenv("JOB_INSIGHTS_BLIND_PERMISSION", "1")
    monkeypatch.delenv("JOB_INSIGHTS_BROWSER_AUTH", raising=False)
    client = configured_client(BlindClient(tmp_path), httpx.Response(401))
    monkeypatch.setattr(browser_auth.BrowserHandoff, "read",
                        lambda *_: pytest.fail("No operator opt-in"))
    with browser_auth.browser_auth_scope():
        with pytest.raises(BlindBlocked, match="JOB_INSIGHTS_BROWSER_AUTH"):
            client.search_blind("Acme", "culture")
    client.close()


@pytest.mark.unit
def test_cancel_does_not_reopen_browser_or_return_evidence(monkeypatch):
    from client import browser_auth
    session = browser_auth.BrowserHandoff()
    attempted = []
    def cancelled(url):
        attempted.append(url)
        raise browser_auth.BrowserAuthError("Human handoff cancelled.")
    monkeypatch.setattr(session, "_read", cancelled)
    for _ in range(2):
        with pytest.raises(browser_auth.BrowserAuthError):
            session.read("https://www.teamblind.com/company/Acme/posts/acme-culture")
    assert len(attempted) == 1
    session.close()


@pytest.mark.unit
@pytest.mark.parametrize("actual", [
    "https://accounts.example.com/login",
    "https://www.teamblind.com/login",
    "https://www.teamblind.com/company/Other/posts/other-culture",
    "https://www.teamblind.com/company/Acme/posts/acme-culture?token=private",
])
def test_handoff_rejects_wrong_page(actual):
    from client import browser_auth
    with pytest.raises(browser_auth.BrowserAuthError):
        browser_auth.verify_destination(
            "https://www.teamblind.com/company/Acme/posts/acme-culture", actual,
        )


@pytest.mark.unit
@pytest.mark.parametrize("decision,target,success", [
    ("continue", "https://www.teamblind.com/company/Acme/posts/acme-culture", True),
    ("cancel", "https://www.teamblind.com/company/Acme/posts/acme-culture", False),
    ("continue", "https://accounts.example.invalid/login", False),
])
def test_browser_handoff_reads_only_after_continue_and_offline(
    monkeypatch, decision, target, success,
):
    from unittest.mock import Mock
    import playwright.sync_api
    from client import browser_auth

    session = browser_auth.BrowserHandoff()
    browser, context, control_context, page, control = (Mock() for _ in range(5))
    runtime = Mock()
    monkeypatch.setattr(playwright.sync_api, "sync_playwright", lambda: runtime)
    runtime.start.return_value.chromium.launch.return_value = browser
    browser.new_context.side_effect = [context, control_context]
    context.new_page.return_value = page
    context.pages = [page]
    control_context.new_page.return_value = control
    page.url = target
    page.is_closed.return_value = control.is_closed.return_value = False
    control.evaluate.return_value = decision
    page.locator.return_value.count.return_value = 0
    def read_snapshot(script):
        context.set_offline.assert_called_with(True)
        assert decision == "continue"
        assert script == browser_auth.SNAPSHOT
        return TOPIC
    page.evaluate.side_effect = read_snapshot
    try:
        url = "https://www.teamblind.com/company/Acme/posts/acme-culture"
        if success:
            assert session.read(url) == TOPIC
            page.evaluate.assert_called_once()
        else:
            with pytest.raises(browser_auth.BrowserAuthError):
                session.read(url)
            page.evaluate.assert_not_called()
        page.goto.assert_called_once()
        assert page.goto.call_args.args == (url,)
        page.close.assert_called_once()
        control_context.close.assert_called_once()
    finally:
        session.close()
    browser.close.assert_called_once()
    runtime.start.return_value.stop.assert_called_once()


@pytest.mark.unit
def test_browser_control_page_is_isolated_and_includes_exact_destination(monkeypatch):
    from unittest.mock import Mock
    import playwright.sync_api
    from client import browser_auth

    runtime = Mock()
    monkeypatch.setattr(playwright.sync_api, "sync_playwright", lambda: runtime)
    browser = runtime.start.return_value.chromium.launch.return_value
    context, control_context, page, control = (Mock() for _ in range(4))
    browser.new_context.side_effect = [context, control_context]
    context.new_page.return_value = page
    context.pages = [page]
    control_context.new_page.return_value = control
    page.is_closed.return_value = control.is_closed.return_value = False
    control.evaluate.return_value = "cancel"
    url = "https://www.myvisajobs.com/employers/search.aspx?CompanyName=Acme"
    session = browser_auth.BrowserHandoff()
    try:
        with pytest.raises(browser_auth.BrowserAuthError):
            session.read(url)
        markup = control.set_content.call_args.args[0]
        assert url in markup
        assert "Continue" in markup and "Cancel" in markup
    finally:
        session.close()


@pytest.mark.unit
@pytest.mark.parametrize("path", ["/post/../search/example", "/post/%2e%2e/search/example",
                                   "/post/%2Fsearch%2Fexample", "/search/example"])
def test_blind_post_cannot_reach_disallowed_route(tmp_path, monkeypatch, path):
    from client.blind_client import BlindError
    monkeypatch.setenv("JOB_INSIGHTS_BLIND_PERMISSION", "1")
    client = BlindClient(tmp_path)
    monkeypatch.setattr(client, "_get_allowed", lambda *_: pytest.fail("Unexpected fetch"))
    with pytest.raises(BlindError):
        client.read_blind_post("https://www.teamblind.com" + path)
    client.close()
