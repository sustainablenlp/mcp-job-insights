"""Offline checks for Indiana's official WARN report."""

import pytest

import httpx

from client.layoff_http import LayoffHTTP, SourceAccessError
from client.warn_client import WARN_URL, warn_notices
from job_insights import JobInsightsAPI
from job_insights.layoffs import LayoffResearch

pytestmark = pytest.mark.unit

REPORT = """
<table><tr>
<th>Company</th><th>City</th><th>Affected Workers</th><th>Notice Date</th>
<th>LO/CL Date</th><th>NAICS</th><th>Description of Work/Industry</th>
<th>Notice Type</th><th></th>
</tr>
<tr><td>Acme, L.L.C.</td><td>Avon</td><td>1,024</td><td>10/2/2025</td>
<td>12/3/2025</td><td></td><td></td><td>LO</td>
<td><a href="/dwd/files/warnnotices/acme.pdf">Download</a></td></tr>
<tr><td>Acme Logistics LLC</td><td>Avon</td><td>80</td><td>10/2/2025</td>
<td>12/3/2025</td><td></td><td></td><td>LO</td><td></td></tr>
<tr><td>Acme LLC</td><td>Avon</td><td>60</td><td>10/2/2025</td>
<td>12/3/2025</td><td></td><td></td><td>Potential Closure</td><td></td></tr>
<tr><td>Acme LLC</td><td>Avon</td><td>Unknown</td><td>10/2/2025</td>
<td>12/3/2025 – 12/5/2025</td><td></td><td></td><td>CL</td>
<td><a href="//example.org/acme.pdf">Download</a></td></tr>
</table>
"""


def test_report_returns_only_matching_layoff_and_closure_notices():
    notices = warn_notices("Acme", lambda _: REPORT)

    assert len(notices) == 2
    layoff, closure = notices
    assert layoff["date"] == "2025-12-03"
    assert layoff["date_type"] == "scheduled_effective"
    assert layoff["headcount"] == 1024
    assert layoff["source_url"] == "https://www.in.gov/dwd/files/warnnotices/acme.pdf"
    assert closure["date_type"] == "notice"
    assert closure["date"] == "2025-10-02"
    assert closure["headcount"] is None
    assert closure["source_url"] == WARN_URL


def test_unrecognized_report_signals_unavailable():
    with pytest.raises(SourceAccessError, match="recognized WARN report"):
        warn_notices("Acme", lambda _: "<html>Maintenance</html>")


def test_warn_retains_legal_suffix_and_requires_a_choice_for_shared_base_names():
    report = REPORT.replace("Acme Logistics LLC", "Acme Inc.")

    notices = warn_notices("Acme Incorporated", lambda _: report)

    assert [notice["headcount"] for notice in notices] == [80]
    with pytest.raises(SourceAccessError, match="Acme Inc"):
        warn_notices("Acme", lambda _: report)


def test_warn_exact_employer_can_select_a_published_suffixless_name():
    report = REPORT.replace("Acme Logistics LLC", "Acme")

    with pytest.raises(SourceAccessError, match="warn_exact_employer=true"):
        warn_notices("Acme", lambda _: report)

    notices = warn_notices("  ACME  ", lambda _: report, exact_employer=True)

    assert [(notice["company"], notice["headcount"]) for notice in notices] == [("Acme", 80)]
    assert warn_notices("Acme Incorporated", lambda _: report, exact_employer=True) == []


def test_history_returns_warn_evidence_even_when_other_sources_are_unavailable(monkeypatch):
    monkeypatch.delenv("JOB_INSIGHTS_SEC_CONTACT_EMAIL", raising=False)
    monkeypatch.setenv("JOB_INSIGHTS_TRUEUP_PERMISSION", "0")
    report = REPORT

    def reply(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow:")
        assert str(request.url) == WARN_URL
        return httpx.Response(200, text=report)

    http = LayoffHTTP(transport=httpx.MockTransport(reply))
    result = JobInsightsAPI(layoff_source=LayoffResearch(http)).layoff_history("  Acme  ")

    assert result["company"] == "Acme"
    assert result["events"][0]["headcount"] == 1024
    assert {entry["source"]: entry["status"] for entry in result["sources"]} == {
        "WARN": "searched",
        "SEC EDGAR": "unavailable",
        "Layoffs.fyi": "browser_only",
        "TrueUp": "browser_only",
    }

    report = REPORT.replace("Acme Logistics LLC", "Acme")
    transport = httpx.MockTransport(reply)
    api = JobInsightsAPI(layoff_source=LayoffResearch(LayoffHTTP(transport=transport)))
    selected = api.layoff_history("Acme", warn_exact_employer=True)
    assert [(event["company"], event["headcount"]) for event in selected["events"]] == [("Acme", 80)]


def test_warn_handoff_uses_shared_policy_and_parser(monkeypatch):
    from client import browser_auth

    monkeypatch.setenv("JOB_INSIGHTS_BROWSER_AUTH", "1")
    monkeypatch.delenv("JOB_INSIGHTS_SEC_CONTACT_EMAIL", raising=False)
    monkeypatch.setenv("JOB_INSIGHTS_TRUEUP_PERMISSION", "0")
    monkeypatch.setattr("client.layoff_http.REQUEST_INTERVAL_SECONDS", 0)
    seen = []

    def reply(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow:")
        assert str(request.url) == WARN_URL
        return httpx.Response(401)

    def handoff(self, url, policy):
        policy.validate(url)
        seen.append((url, policy.host))
        return REPORT

    monkeypatch.setattr(browser_auth.BrowserHandoff, "offer_sign_in", lambda *_: True)
    monkeypatch.setattr(browser_auth.BrowserHandoff, "read", handoff)
    http = LayoffHTTP(transport=httpx.MockTransport(reply))
    with browser_auth.browser_auth_scope():
        result = LayoffResearch(http).layoff_history("Acme")
    assert result["events"][0]["headcount"] == 1024
    assert seen == [(WARN_URL, "www.in.gov")]
    assert all(key[0] != WARN_URL for key in http._cache)
