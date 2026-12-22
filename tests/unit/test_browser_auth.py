"""The auth fallback is an opt-in, permission-checked human handoff."""

import httpx
import pytest

from client.blind_client import BLIND_BROWSER_POLICY, BlindBlocked, BlindClient, BlindPermissionRequired, BlindUnavailable
from client.myvisajobs_client import VISA_BROWSER_POLICY, MyVisaJobsClient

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
    httpx.Response(200, text=TOPIC),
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
    def handoff(self, url, policy):
        seen.append(url)
        return TOPIC
    monkeypatch.setattr(browser_auth.BrowserHandoff, "offer_sign_in", lambda *_: True)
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
    def public_only(self, policy):
        # An accepted robots policy may show the offline offer; after decline,
        # public HTTP errors must not open the provider browser.
        assert permitted and robots == "User-agent: *\nDisallow:"
        return False
    monkeypatch.setattr(browser_auth.BrowserHandoff, "offer_sign_in", public_only)
    monkeypatch.setattr(browser_auth.BrowserHandoff, "read",
                        lambda *_: pytest.fail("Policy denial opened a browser"))
    with browser_auth.browser_auth_scope():
        with pytest.raises((BlindBlocked, BlindUnavailable, BlindPermissionRequired)):
            client.search_blind("Acme", "culture")
    client.close()


@pytest.mark.unit
@pytest.mark.parametrize("response", [httpx.Response(200, text=EMPLOYERS), httpx.Response(200, text=SIGN_IN)])
def test_myvisajobs_authentication_handoff_uses_existing_parser(tmp_path, monkeypatch, response):
    from client import browser_auth
    monkeypatch.setenv("JOB_INSIGHTS_BROWSER_AUTH", "1")
    client = configured_client(MyVisaJobsClient(tmp_path), response)
    monkeypatch.setattr(browser_auth.BrowserHandoff, "offer_sign_in", lambda *_: True)
    monkeypatch.setattr(browser_auth.BrowserHandoff, "read", lambda self, url, policy: EMPLOYERS)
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
    def cancelled(url, policy):
        attempted.append(url)
        raise browser_auth.BrowserAuthError("Human handoff cancelled.")
    monkeypatch.setattr(session, "_read", cancelled)
    for _ in range(2):
        with pytest.raises(browser_auth.BrowserAuthError):
            session.read("https://www.teamblind.com/company/Acme/posts/acme-culture", BLIND_BROWSER_POLICY)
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
            "https://www.teamblind.com/company/Acme/posts/acme-culture", actual, BLIND_BROWSER_POLICY,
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
            assert session.read(url, BLIND_BROWSER_POLICY) == TOPIC
            page.evaluate.assert_called_once()
        else:
            with pytest.raises(browser_auth.BrowserAuthError):
                session.read(url, BLIND_BROWSER_POLICY)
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
            session.read(url, VISA_BROWSER_POLICY)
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


@pytest.mark.unit
def test_shared_browser_engine_accepts_a_new_registered_source(monkeypatch):
    """A new provider requires a policy, not edits to the browser engine."""
    from unittest.mock import Mock
    import playwright.sync_api
    from client import browser_auth

    policy = browser_auth.BrowserAuthPolicy("Example Research", "research.example.test",
                                            r"/reports/[a-z]+")
    url = "https://research.example.test/reports/acme"
    runtime = Mock()
    monkeypatch.setattr(playwright.sync_api, "sync_playwright", lambda: runtime)
    browser = runtime.start.return_value.chromium.launch.return_value
    context, control_context, page, control = (Mock() for _ in range(4))
    browser.new_context.side_effect = [context, control_context]
    context.new_page.return_value = page
    context.pages = [page]
    control_context.new_page.return_value = control
    page.is_closed.return_value = control.is_closed.return_value = False
    control.evaluate.return_value = "continue"
    page.url = url
    page.locator.return_value.count.return_value = 0
    page.evaluate.return_value = "<h1>Acme report</h1>"
    session = browser_auth.BrowserHandoff()
    try:
        assert session.read(url, policy) == "<h1>Acme report</h1>"
        page.goto.assert_called_once()
        assert "Example Research" in control.set_content.call_args.args[0]
    finally:
        session.close()


@pytest.mark.unit
@pytest.mark.parametrize("url", [
    "http://research.example.test/reports/acme",
    "https://wrong.example.test/reports/acme",
    "https://research.example.test/private/acme",
    "https://research.example.test/reports/../private",
    "https://research.example.test/reports/%2Fprivate",
    "https://user@research.example.test/reports/acme",
])
def test_provider_policy_rejects_unapproved_destinations_before_browser(url):
    from client import browser_auth
    policy = browser_auth.BrowserAuthPolicy("Example Research", "research.example.test",
                                            r"/reports/[a-z]+")
    with pytest.raises(browser_auth.BrowserAuthError):
        policy.validate(url)


@pytest.mark.unit
@pytest.mark.parametrize("status,html,location,expected", [
    (401, "", "", "sign_in"),
    (200, "<h1>Sign in to Example Research</h1>", "", "sign_in"),
    (200, "<title>Example Research | Log in</title>", "", "sign_in"),
    (302, "", "https://sso.example.test/oauth2/authorize", "sign_in"),
    (302, "", "https://other.example.test/reports/acme", None),
    (403, "<h1>Access denied</h1>", "", None),
    (429, "", "", None),
    (200, "<h1>Verify you are human</h1>", "", "challenge"),
])
def test_provider_neutral_auth_detection(status, html, location, expected):
    from client import browser_auth
    policy = browser_auth.BrowserAuthPolicy("Example Research", "research.example.test",
                                            r"/reports/[a-z]+")
    assert browser_auth.classify_auth_response(
        status, html, location, policy=policy
    ) == expected


@pytest.mark.unit
@pytest.mark.parametrize("status,robots,register,expected", [
    (401, "User-agent: *\nDisallow:", True, True),
    (200, "User-agent: *\nDisallow:", True, True),
    (401, "User-agent: *\nDisallow: /reports/", True, False),
    (401, "User-agent: *\nDisallow:", False, False),
    (403, "User-agent: *\nDisallow:", True, False),
    (429, "User-agent: *\nDisallow:", True, False),
])
def test_shared_http_transport_hands_off_only_eligible_html_sources(
    monkeypatch, status, robots, register, expected,
):
    from client import browser_auth
    from client.layoff_http import LayoffHTTP, SourceAccessError
    monkeypatch.setenv("JOB_INSIGHTS_BROWSER_AUTH", "1")
    monkeypatch.setattr("client.layoff_http.REQUEST_INTERVAL_SECONDS", 0)
    policy = browser_auth.BrowserAuthPolicy("Example Research", "research.example.test",
                                            r"/reports/[a-z]+")
    url = "https://research.example.test/reports/acme"
    observed = []
    def reply(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=robots)
        return httpx.Response(status, text="<h1>Sign in to Example Research</h1>")
    def handoff(self, target, supplied_policy):
        observed.append((target, supplied_policy))
        return "<h1>Parsed report</h1>"
    def offer(self, supplied_policy):
        assert register and robots == "User-agent: *\nDisallow:"
        assert supplied_policy == policy
        return expected
    monkeypatch.setattr(browser_auth.BrowserHandoff, "offer_sign_in", offer)
    monkeypatch.setattr(browser_auth.BrowserHandoff, "read", handoff)
    http = LayoffHTTP(transport=httpx.MockTransport(reply))
    with browser_auth.browser_auth_scope():
        if expected:
            assert http.fetch(url, browser_policy=policy) == "<h1>Parsed report</h1>"
            assert all(key[0] != url for key in http._cache)
        else:
            with pytest.raises(SourceAccessError):
                http.fetch(url, **({"browser_policy": policy} if register else {}))
    assert observed == ([(url, policy)] if expected else [])


@pytest.mark.unit
def test_header_authenticated_api_cannot_request_browser_handoff(monkeypatch):
    from client import browser_auth
    from client.layoff_http import LayoffHTTP, SourceAccessError

    monkeypatch.setenv("JOB_INSIGHTS_BROWSER_AUTH", "1")
    policy = browser_auth.BrowserAuthPolicy(
        "Example Research", "research.example.test", r"/reports/[a-z]+",
    )
    http = LayoffHTTP(transport=httpx.MockTransport(
        lambda _: pytest.fail("Invalid API browser policy reached network")
    ))
    with browser_auth.browser_auth_scope():
        with pytest.raises(SourceAccessError, match="API requests cannot"):
            http.fetch("https://research.example.test/reports/acme",
                       headers={"Authorization": "Bearer test"}, browser_policy=policy)


@pytest.mark.unit
@pytest.mark.parametrize("configured,expected", [
    (None, {"headless": False, "channel": "chrome"}),
    ("chrome", {"headless": False, "channel": "chrome"}),
    ("chromium", {"headless": False}),
])
def test_browser_launch_uses_installed_chrome_by_default(monkeypatch, configured, expected):
    from unittest.mock import Mock
    from client import browser_auth

    if configured is None:
        monkeypatch.delenv("JOB_INSIGHTS_BROWSER_CHANNEL", raising=False)
    else:
        monkeypatch.setenv("JOB_INSIGHTS_BROWSER_CHANNEL", configured)
    runtime = Mock()
    handoff = browser_auth.BrowserHandoff()
    try:
        handoff._start_browser(lambda: runtime)
        runtime.start.return_value.chromium.launch.assert_called_once_with(**expected)
        # A second request inside one scope must reuse the isolated browser.
        handoff._start_browser(lambda: runtime)
        assert runtime.start.call_count == 1
    finally:
        handoff.close()


@pytest.mark.unit
def test_chrome_launch_failure_does_not_silently_switch_to_chromium(monkeypatch):
    from unittest.mock import Mock
    from playwright.sync_api import Error
    from client import browser_auth

    monkeypatch.delenv("JOB_INSIGHTS_BROWSER_CHANNEL", raising=False)
    runtime = Mock()
    driver = runtime.start.return_value
    driver.chromium.launch.side_effect = Error("Chrome is missing")
    handoff = browser_auth.BrowserHandoff()
    try:
        with pytest.raises(browser_auth.BrowserAuthError, match="Google Chrome"):
            handoff._start_browser(lambda: runtime)
        driver.chromium.launch.assert_called_once_with(headless=False, channel="chrome")
    finally:
        handoff.close()
    driver.stop.assert_called_once()


@pytest.mark.unit
def test_invalid_browser_channel_fails_without_launch(monkeypatch):
    from unittest.mock import Mock
    from client import browser_auth

    monkeypatch.setenv("JOB_INSIGHTS_BROWSER_CHANNEL", "unexpected")
    playwright = Mock()
    with pytest.raises(browser_auth.BrowserAuthError, match="JOB_INSIGHTS_BROWSER_CHANNEL"):
        browser_auth.launch_browser(playwright, headless=True)
    playwright.chromium.launch.assert_not_called()


@pytest.mark.unit
@pytest.mark.parametrize("accept", [True, False])
def test_blind_prompts_before_public_search_and_remembers_choice_for_tool_call(
    tmp_path, monkeypatch, accept,
):
    from unittest.mock import Mock
    from client import browser_auth
    monkeypatch.setenv("JOB_INSIGHTS_BLIND_PERMISSION", "1")
    monkeypatch.setenv("JOB_INSIGHTS_BROWSER_AUTH", "1")
    client = BlindClient(tmp_path)
    client._client.close()
    events = []

    def reply(request):
        events.append(request.url.path)
        return httpx.Response(200, text="User-agent: *\nDisallow:" if request.url.path == "/robots.txt" else TOPIC)

    client._client = httpx.Client(transport=httpx.MockTransport(reply), follow_redirects=False)
    monkeypatch.setattr("client.blind_client.REQUEST_INTERVAL_SECONDS", 0)
    def choose(self, policy):
        events.append("offer")
        return accept
    def render(self, url, policy):
        events.append("authenticated")
        return TOPIC
    monkeypatch.setattr(browser_auth.BrowserHandoff, "offer_sign_in", choose)
    monkeypatch.setattr(browser_auth.BrowserHandoff, "read", render)
    try:
        with browser_auth.browser_auth_scope():
            for _ in range(2):
                assert client.search_blind("Acme", "culture")[0].title == "Acme culture"
        assert events == (["/robots.txt", "offer", "authenticated", "authenticated"] if accept else
                          ["/robots.txt", "offer", "/company/Acme/posts/acme-culture"])
        assert (client._read_cache(client.topic_url("Acme", "culture")) is None) == accept
    finally:
        client.close()


@pytest.mark.unit
@pytest.mark.parametrize("response", [
    httpx.Response(401),
    httpx.Response(200, text=SIGN_IN),
    httpx.Response(302, headers={"Location": "/login"}),
])
def test_blind_public_only_choice_never_reprompts_after_auth_barrier(tmp_path, monkeypatch, response):
    from unittest.mock import Mock
    from client import browser_auth
    monkeypatch.setenv("JOB_INSIGHTS_BLIND_PERMISSION", "1")
    monkeypatch.setenv("JOB_INSIGHTS_BROWSER_AUTH", "1")
    monkeypatch.setattr("client.blind_client.REQUEST_INTERVAL_SECONDS", 0)
    client = configured_client(BlindClient(tmp_path), response)
    offer = Mock(return_value=False)
    monkeypatch.setattr(browser_auth.BrowserHandoff, "offer_sign_in", offer)
    monkeypatch.setattr(browser_auth.BrowserHandoff, "read", lambda *_: pytest.fail("Public-only attempted sign-in"))
    try:
        with browser_auth.browser_auth_scope():
            for _ in range(2):
                with pytest.raises(BlindBlocked, match="public evidence only"):
                    client.search_blind("Acme", "culture")
        offer.assert_called_once()
    finally:
        client.close()


@pytest.mark.unit
def test_blind_failed_authentication_does_not_fall_back_to_public_or_retry(tmp_path, monkeypatch):
    from unittest.mock import Mock
    from client import browser_auth
    monkeypatch.setenv("JOB_INSIGHTS_BLIND_PERMISSION", "1")
    monkeypatch.setenv("JOB_INSIGHTS_BROWSER_AUTH", "1")
    client = BlindClient(tmp_path)
    client._client.close()
    def reply(request):
        assert request.url.path == "/robots.txt", "Accepted authentication must not fall back to anonymous HTTP"
        return httpx.Response(200, text="User-agent: *\nDisallow:")
    client._client = httpx.Client(transport=httpx.MockTransport(reply), follow_redirects=False)
    offer = Mock(return_value=True)
    monkeypatch.setattr(browser_auth.BrowserHandoff, "offer_sign_in", offer)
    failed = Mock(side_effect=browser_auth.BrowserAuthError("Human handoff cancelled."))
    monkeypatch.setattr(browser_auth.BrowserHandoff, "_read", failed)
    try:
        with browser_auth.browser_auth_scope():
            with pytest.raises(BlindBlocked, match="cancelled"):
                client.search_blind("Acme", "culture")
            with pytest.raises(BlindBlocked, match="no automatic retry"):
                client.search_blind("Acme", "culture")
        offer.assert_called_once()
        failed.assert_called_once()
    finally:
        client.close()


@pytest.mark.unit
@pytest.mark.parametrize("decision,expected", [("sign_in", True), ("public", False), ("cancel", None)])
def test_sign_in_offer_is_offline_and_only_explicit_public_choice_declines(monkeypatch, decision, expected):
    from unittest.mock import Mock
    import playwright.sync_api
    from client import browser_auth
    runtime = Mock()
    monkeypatch.setattr(playwright.sync_api, "sync_playwright", lambda: runtime)
    browser = runtime.start.return_value.chromium.launch.return_value
    context = browser.new_context.return_value
    page = context.new_page.return_value
    page.is_closed.return_value = False
    page.evaluate.return_value = decision
    session = browser_auth.BrowserHandoff()
    try:
        if expected is None:
            with pytest.raises(browser_auth.BrowserAuthError, match="cancelled"):
                session.offer_sign_in(BLIND_BROWSER_POLICY)
        else:
            assert session.offer_sign_in(BLIND_BROWSER_POLICY) is expected
        browser.new_context.assert_called_once_with(offline=True, accept_downloads=False, service_workers="block")
        page.goto.assert_not_called()
        assert "Use public evidence only" in page.set_content.call_args.args[0]
        context.close.assert_called_once()
    finally:
        session.close()


@pytest.mark.unit
def test_blind_cached_public_evidence_does_not_suppress_fresh_sign_in_offer(tmp_path, monkeypatch):
    from unittest.mock import Mock
    from client import browser_auth
    monkeypatch.setenv("JOB_INSIGHTS_BLIND_PERMISSION", "1")
    monkeypatch.setenv("JOB_INSIGHTS_BROWSER_AUTH", "1")
    client = BlindClient(tmp_path)
    target = client.topic_url("Acme", "culture")
    client._write_cache(target, TOPIC.replace("Acme culture", "Acme cached culture"))
    robots = Mock()
    robots.can_fetch.return_value = True
    monkeypatch.setattr(client, "_load_robots", lambda: robots)
    offer = Mock(side_effect=[False, True])
    monkeypatch.setattr(browser_auth.BrowserHandoff, "offer_sign_in", offer)
    handoff = Mock(return_value=TOPIC)
    monkeypatch.setattr(browser_auth.BrowserHandoff, "read", handoff)
    try:
        with browser_auth.browser_auth_scope():
            assert client.search_blind("Acme", "culture")[0].title == "Acme cached culture"
        with browser_auth.browser_auth_scope():
            assert client.search_blind("Acme", "culture")[0].title == "Acme culture"
        assert offer.call_count == 2
        handoff.assert_called_once_with(target, BLIND_BROWSER_POLICY)
        assert "cached culture" in client._read_cache(target)
    finally:
        client.close()


@pytest.mark.unit
@pytest.mark.parametrize("status", [403, 429])
def test_browser_navigation_denial_is_not_an_authentication_retry(monkeypatch, status):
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
    page.goto.return_value.status = status
    session = browser_auth.BrowserHandoff()
    url = "https://www.teamblind.com/company/Acme/posts/acme-culture"
    try:
        with pytest.raises(browser_auth.BrowserAuthError, match=f"HTTP {status}"):
            session.read(url, BLIND_BROWSER_POLICY)
        with pytest.raises(browser_auth.BrowserAuthError, match="no automatic retry"):
            session.read(url, BLIND_BROWSER_POLICY)
        page.goto.assert_called_once()
        page.evaluate.assert_not_called()
    finally:
        session.close()


@pytest.mark.unit
@pytest.mark.parametrize("accept", [True, False])
def test_registered_html_access_choices_precede_cache_and_are_per_provider(monkeypatch, accept):
    from client import browser_auth
    from client.layoff_http import LayoffHTTP

    monkeypatch.setenv("JOB_INSIGHTS_BROWSER_AUTH", "1")
    monkeypatch.setattr("client.layoff_http.REQUEST_INTERVAL_SECONDS", 0)
    events = []

    def reply(request):
        events.append((request.url.host, request.url.path))
        return httpx.Response(200, text="User-agent: *\nDisallow:" if request.url.path == "/robots.txt" else "public")

    def offer(self, policy):
        events.append((policy.host, "offer"))
        return accept

    def read(self, url, policy):
        events.append((policy.host, "authenticated"))
        return "authenticated"

    monkeypatch.setattr(browser_auth.BrowserHandoff, "offer_sign_in", offer)
    monkeypatch.setattr(browser_auth.BrowserHandoff, "read", read)
    http = LayoffHTTP(transport=httpx.MockTransport(reply))
    hosts = ["first.example.test", "second.example.test"]
    for host in hosts:
        # Seed public cache before the call.
        assert http.fetch(f"https://{host}/report") == "public"
    events.clear()
    for _ in range(2):  # new tool call prompts again despite warm cache
        with browser_auth.browser_auth_scope():
            for host in hosts:
                policy = browser_auth.BrowserAuthPolicy(host, host, r"/report")
                for _ in range(2):
                    assert http.fetch(f"https://{host}/report", browser_policy=policy) == (
                        "authenticated" if accept else "public"
                    )
    expected = []
    for _ in range(2):
        for host in hosts:
            expected.append((host, "offer"))
            if accept:
                expected.extend([(host, "authenticated")] * 2)
    assert events == expected


@pytest.mark.unit
@pytest.mark.parametrize("accept", [True, False])
def test_registered_html_does_not_retry_or_fallback_after_failed_auth_or_public_decline(monkeypatch, accept):
    from unittest.mock import Mock
    from client import browser_auth
    from client.layoff_http import LayoffHTTP, SourceAccessError

    monkeypatch.setenv("JOB_INSIGHTS_BROWSER_AUTH", "1")
    monkeypatch.setattr("client.layoff_http.REQUEST_INTERVAL_SECONDS", 0)
    requests = []

    def reply(request):
        requests.append(request.url.path)
        return (httpx.Response(200, text="User-agent: *\nDisallow:")
                if request.url.path == "/robots.txt" else httpx.Response(401))

    offer = Mock(return_value=accept)
    rendered = Mock(side_effect=browser_auth.BrowserAuthError("Human handoff cancelled."))
    monkeypatch.setattr(browser_auth.BrowserHandoff, "offer_sign_in", offer)
    monkeypatch.setattr(browser_auth.BrowserHandoff, "_read", rendered)
    http = LayoffHTTP(transport=httpx.MockTransport(reply))
    policy = browser_auth.BrowserAuthPolicy("Example", "example.test", r"/report")
    with browser_auth.browser_auth_scope():
        for index in range(2):
            expected = ("cancelled" if index == 0 else "no automatic retry") if accept else "public evidence only"
            with pytest.raises(SourceAccessError, match=expected):
                http.fetch("https://example.test/report", browser_policy=policy)
    offer.assert_called_once()
    assert requests == (["/robots.txt"] if accept else ["/robots.txt", "/report", "/report"])
    assert rendered.call_count == int(accept)


@pytest.mark.unit
@pytest.mark.parametrize("enabled,channel,interactive,expected", [
    ("0", "chrome", True, "disabled"),
    ("1", "chrome", False, "configured"),
    ("1", "chrome", True, "ready"),
    ("1", "chromium", True, "ready"),
    ("1", "invalid", True, "unavailable"),
])
def test_handoff_diagnostic_is_offline(monkeypatch, enabled, channel, interactive, expected):
    from unittest.mock import Mock
    from client import browser_auth

    monkeypatch.setenv("JOB_INSIGHTS_BROWSER_AUTH", enabled)
    monkeypatch.setenv("JOB_INSIGHTS_BROWSER_CHANNEL", channel)
    choice = Mock(return_value="continue")
    monkeypatch.setattr(browser_auth.BrowserHandoff, "_offline_choice", choice)
    result = browser_auth.handoff_status(interactive=interactive)
    assert result["status"] == expected
    assert result["provider_requests"] == 0
    if expected == "ready":
        choice.assert_called_once()
        assert "does not visit any website" in choice.call_args.args[0]
    else:
        choice.assert_not_called()


@pytest.mark.unit
def test_handoff_diagnostic_reports_prompt_failure(monkeypatch):
    from unittest.mock import Mock
    from client import browser_auth

    monkeypatch.setenv("JOB_INSIGHTS_BROWSER_AUTH", "1")
    monkeypatch.setattr(browser_auth.BrowserHandoff, "check_prompt",
                        Mock(side_effect=browser_auth.BrowserAuthError("Could not display local window.")))
    result = browser_auth.handoff_status(interactive=True)
    assert result["status"] == "unavailable"
    assert result["note"] == "Could not display local window."
    assert result["provider_requests"] == 0


@pytest.mark.unit
def test_main_rejects_interactive_terminal_instead_of_parsing_blank_lines(monkeypatch):
    from unittest.mock import Mock
    from server import server

    monkeypatch.setattr(server.sys.stdin, "isatty", lambda: True)
    start = Mock()
    monkeypatch.setattr(server.mcp, "run", start)
    with pytest.raises(SystemExit, match="make check-browser-handoff"):
        server.main()
    start.assert_not_called()
