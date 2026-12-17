"""Offline tests for MyVisaJobs robots policy and employer parsing."""

from __future__ import annotations

import pytest

from client.myvisajobs_client import (
    MyVisaJobsBlocked,
    MyVisaJobsClient,
    MyVisaJobsUnavailable,
)


@pytest.mark.unit
def test_parse_employer_filing_counts_and_source_link() -> None:
    html = """
    <table>
      <tr><th>Employer</th><th>Visa Rank</th><th>H1B LCA</th><th>Green Card LC</th></tr>
      <tr><td>1</td><td><a href="/employer/example-inc/">Example Inc</a></td>
          <td>2 / 120</td><td>3 / 45</td></tr>
    </table>
    """

    result = MyVisaJobsClient._parse_employers(html, "Example")

    assert result == [
        {
            "employer": "Example Inc",
            "visa_rank": 1,
            "h1b_lca": {"denied_or_withdrawn": 2, "total_filed": 120},
            "green_card_lc": {"denied_or_withdrawn": 3, "total_filed": 45},
            "source_url": "https://www.myvisajobs.com/employer/example-inc/",
        }
    ]


@pytest.mark.unit
def test_visa_sponsorship_uses_browser_fallback_when_robots_is_unavailable(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = MyVisaJobsClient(cache_dir=tmp_path / "cache")

    def fail_robots() -> None:
        raise MyVisaJobsUnavailable("Could not verify robots.txt")

    monkeypatch.setattr(client, "_load_robots", fail_robots)
    result = client.visa_sponsorship("Acme Corp")

    assert result["employers"] == []
    assert result["status"] == "unavailable"
    assert result["browser_fallback_url"].endswith("CompanyName=Acme+Corp")
    assert "Could not verify robots.txt" in result["access_note"]
    client.close()


@pytest.mark.unit
def test_disallowed_search_returns_browser_fallback_without_fetching(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = MyVisaJobsClient(cache_dir=tmp_path / "cache")

    def disallow(_url: str) -> str:
        from urllib.robotparser import RobotFileParser

        parser = RobotFileParser("https://www.myvisajobs.com/robots.txt")
        parser.parse(["User-agent: *", "Disallow: /employers/"])
        client._robots = parser
        raise MyVisaJobsBlocked("robots disallows")

    monkeypatch.setattr(client, "_get_allowed", disallow)
    result = client.visa_sponsorship("Acme")

    assert result["employers"] == []
    assert result["status"] == "blocked"
    assert "robots disallows" in result["access_note"]
    client.close()


@pytest.mark.unit
@pytest.mark.parametrize(("html", "status"), [
    ("<table><tr><th>Employer</th><th>H-1B</th><th>Green Card</th></tr>"
     "<tr><td colspan='3'>No employers found.</td></tr></table>", "no_match"),
    ("<main>No employers found.</main>", "unavailable"),
    ("<title>Sign in to continue | MyVisaJobs</title>", "blocked"),
    ("<h1>Sign in to MyVisaJobs</h1>", "blocked"),
    ("<nav><a href='/login'>Sign in</a></nav><main>Maintenance</main>", "unavailable"),
])
def test_search_reports_empty_only_when_employer_table_confirms_it(
    tmp_path, monkeypatch: pytest.MonkeyPatch, html: str, status: str
) -> None:
    client = MyVisaJobsClient(cache_dir=tmp_path)
    monkeypatch.setattr(client, "_get_allowed", lambda _: html)
    try:
        result = client.visa_sponsorship("Acme")
    finally:
        client.close()

    assert result["status"] == status
    assert result["browser_fallback_url"].endswith("CompanyName=Acme")
