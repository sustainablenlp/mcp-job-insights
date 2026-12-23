"""Synthetic, offline checks for the permission-gated TrueUp tracker."""
from __future__ import annotations

import httpx
import pytest

from client import browser_auth
from client.layoff_http import LayoffHTTP, SourceAccessError
from job_insights.layoffs import LayoffResearch

pytestmark = pytest.mark.unit
URL = "https://www.trueup.io/layoffs"
PERMISSION = "JOB_INSIGHTS_TRUEUP_PERMISSION"
ROBOTS = "User-agent: *\nDisallow:"
REPORT = """
<h1>Tech Layoffs Tracker</h1><p>Updated Jan 5, 2026.</p>
<h2>Latest layoffs</h2>
<h3>Monday, Jan 5</h3>
<ul>
  <li><a href="/company/acme">Acme</a><p>Employee reported layoffs</p>
      <p>1,200 people</p><p>12% of staff</p></li>
  <li><a href="/company/acme-labs">Acme Labs</a><p>Reported restructuring</p>
      <p>10 people</p></li>
</ul>
<h3>Wednesday, Dec 31</h3>
<ul><li><a href="/company/acme">Acme</a><p>Reported layoffs</p></li></ul>
<h2>Layoffs by sector</h2><ul><li>Acme</li></ul>
"""


def status(result):
    return next(x for x in result["sources"] if x["source"] == "TrueUp")


def tracker_request(monkeypatch, response, *, robots=ROBOTS, permit="1", browser="1"):
    monkeypatch.setenv(PERMISSION, permit)
    monkeypatch.setenv("JOB_INSIGHTS_BROWSER_AUTH", browser)
    monkeypatch.delenv("JOB_INSIGHTS_SEC_CONTACT_EMAIL", raising=False)
    monkeypatch.setattr("client.layoff_http.REQUEST_INTERVAL_SECONDS", 0)
    # WARN is another registered source; decline in this TrueUp-focused fixture.
    monkeypatch.setattr(browser_auth.BrowserHandoff, "offer_sign_in", lambda *_: False)
    requests = []

    def reply(request):
        if request.url.host == "www.in.gov":
            return httpx.Response(200, text=ROBOTS) if request.url.path == "/robots.txt" else httpx.Response(503)
        assert request.url.host == "www.trueup.io"
        requests.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=robots)
        assert str(request.url) == URL
        return response

    return LayoffHTTP(transport=httpx.MockTransport(reply)), requests


def test_no_permission_means_manual_link_and_no_requests(monkeypatch):
    http, requests = tracker_request(monkeypatch, httpx.Response(200, text=REPORT), permit="0")
    def offer(self, policy):
        assert policy.name != "TrueUp", "Permission denial prompted for TrueUp"
        return False
    monkeypatch.setattr(browser_auth.BrowserHandoff, "offer_sign_in", offer)
    monkeypatch.setattr(browser_auth.BrowserHandoff, "read",
                        lambda *_: pytest.fail("Permission denial opened a browser"))
    with browser_auth.browser_auth_scope():
        result = LayoffResearch(http).layoff_history("Acme")
    assert status(result)["status"] == "browser_only"
    assert PERMISSION in status(result)["note"]
    assert requests == []


def test_public_tracker_returns_only_exact_company_and_report_dates(monkeypatch):
    http, requests = tracker_request(monkeypatch, httpx.Response(200, text=REPORT))
    monkeypatch.setattr(browser_auth.BrowserHandoff, "read",
                        lambda *_: pytest.fail("Public content opened a browser"))
    with browser_auth.browser_auth_scope():
        result = LayoffResearch(http).layoff_history("Acme")
    rows = result["events"]
    assert [(r["company"], r["date"], r["headcount"]) for r in rows] == [
        ("Acme", "2026-01-05", 1200), ("Acme", "2025-12-31", None),
    ]
    assert rows[0]["details"]["employee_reported"] is True
    assert rows[0]["details"]["percent_of_staff"] == 12
    assert all(r["date_type"] == "reported" and r["source_url"] == URL and r["source"] == "TrueUp" for r in rows)
    assert status(result)["status"] == "searched"
    assert requests == ["https://www.trueup.io/robots.txt", URL]
    assert all(key[0] != URL for key in http._cache)


@pytest.mark.parametrize("response", [
    httpx.Response(200, text=REPORT),
    httpx.Response(401),
    httpx.Response(200, text="<h1>Sign in to TrueUp</h1>"),
    httpx.Response(302, headers={"Location": "https://accounts.example.test/oauth2/authorize"}),
])
def test_trueup_auth_uses_shared_handoff_and_parser(monkeypatch, response):
    http, requests = tracker_request(monkeypatch, response)
    seen = []

    def handoff(self, url, policy):
        assert policy.host == "www.trueup.io"
        policy.validate(url)
        seen.append((url, policy.name))
        return REPORT

    def offer(self, policy):
        if policy.name != "TrueUp":
            return False
        assert requests == ["https://www.trueup.io/robots.txt"]
        return True
    monkeypatch.setattr(browser_auth.BrowserHandoff, "offer_sign_in", offer)
    monkeypatch.setattr(browser_auth.BrowserHandoff, "read", handoff)
    with browser_auth.browser_auth_scope():
        result = LayoffResearch(http).layoff_history("Acme")
    assert seen == [(URL, "TrueUp")]
    assert status(result)["status"] == "searched"
    assert result["events"][0]["headcount"] == 1200
    assert requests == ["https://www.trueup.io/robots.txt"]
    assert all(key[0] != URL for key in http._cache)


@pytest.mark.parametrize("response,robots,browser", [
    (httpx.Response(401), "User-agent: *\nDisallow: /layoffs", "1"),
    (httpx.Response(401), "<html>Unknown</html>", "1"),
    (httpx.Response(403), ROBOTS, "1"),
    (httpx.Response(429), ROBOTS, "1"),
    (httpx.Response(200, text="<h1>Verify you are human</h1>"), ROBOTS, "1"),
    (httpx.Response(401), ROBOTS, "0"),
    (httpx.Response(302, headers={"Location": "/account"}), ROBOTS, "1"),
])
def test_denial_does_not_trigger_handoff(monkeypatch, response, robots, browser):
    http, requests = tracker_request(monkeypatch, response, robots=robots, browser=browser)
    monkeypatch.setattr(browser_auth.BrowserHandoff, "read",
                        lambda *_: pytest.fail("Access denial opened a browser"))
    with browser_auth.browser_auth_scope():
        result = LayoffResearch(http).layoff_history("Acme")
    assert status(result)["status"] == "unavailable"
    assert result["events"] == []


def test_unrecognized_results_do_not_mean_no_layoffs(monkeypatch):
    http, _ = tracker_request(monkeypatch, httpx.Response(200, text="<h1>Tracker temporarily unavailable</h1>"))
    result = LayoffResearch(http).layoff_history("Acme")
    assert status(result)["status"] == "unavailable"
    assert result["events"] == []


def test_auth_cancel_is_reported_and_existing_sources_remain(monkeypatch):
    http, _ = tracker_request(monkeypatch, httpx.Response(401))

    def cancel(*args):
        raise browser_auth.BrowserAuthError("Human handoff cancelled.")

    monkeypatch.setattr(browser_auth.BrowserHandoff, "offer_sign_in", lambda self, policy: policy.name == "TrueUp")
    monkeypatch.setattr(browser_auth.BrowserHandoff, "read", cancel)
    with browser_auth.browser_auth_scope():
        result = LayoffResearch(http).layoff_history("Acme")
    assert status(result)["status"] == "unavailable"
    assert "cancelled" in status(result)["note"]
    assert {"WARN", "SEC EDGAR", "Layoffs.fyi", "TrueUp"} == {s["source"] for s in result["sources"]}


def test_known_layout_without_matching_company_is_empty(monkeypatch):
    http, _ = tracker_request(monkeypatch, httpx.Response(200, text=REPORT))
    result = LayoffResearch(http).layoff_history("Unrelated")
    assert status(result)["status"] == "searched"
    assert status(result)["records"] == 0
    assert result["events"] == []


@pytest.mark.parametrize("html", [
    REPORT.replace("Monday, Jan 5", "Tuesday, Jan 5"),
    REPORT.replace("Updated Jan 5, 2026.", ""),
    REPORT.replace("<li>", "<div>").replace("</li>", "</div>"),
    REPORT.replace("<li><a href=\"/company/acme\">Acme</a><p>Reported layoffs</p></li>", ""),
])
def test_parser_fails_closed_for_unrecognized_or_incomplete_layout(html):
    from client.trueup_client import parse_trueup_layoffs

    with pytest.raises(SourceAccessError):
        parse_trueup_layoffs("Acme", html)


def test_direct_client_requires_permission(monkeypatch):
    from client.trueup_client import trueup_layoffs

    monkeypatch.delenv(PERMISSION, raising=False)
    http = LayoffHTTP(transport=httpx.MockTransport(
        lambda _: pytest.fail("Permission denied but transport used")
    ))
    with pytest.raises(SourceAccessError, match=PERMISSION):
        trueup_layoffs("Acme", http)


@pytest.mark.parametrize("url", [
    "https://trueup.io/layoffs",
    "https://www.trueup.io/account",
    "https://www.trueup.io/layoffs/../account",
    "https://www.trueup.io/layoffs?token=private",
])
def test_trueup_handoff_rejects_wrong_destination(url):
    from client.trueup_client import TRUEUP_BROWSER_POLICY

    with pytest.raises(browser_auth.BrowserAuthError):
        browser_auth.verify_destination(URL, url, TRUEUP_BROWSER_POLICY)
