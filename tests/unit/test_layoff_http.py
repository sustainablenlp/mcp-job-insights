"""Offline verification of live-source access policy."""

import httpx
import pytest

from client.layoff_http import LayoffHTTP, SourceAccessError, _robots_allows


@pytest.mark.unit
@pytest.mark.parametrize("policy", [
    "User-agent: *\nDisallow: /reports/*\nAllow: /reports/home$",
    "User-agent: *\nDisallow: /reports/\nUser-agent: job\nAllow: /reports/",
    "User-agent: *\nDisallow: /%72eports/",
    "<html>Access denied</html>",
])
def test_layoff_http_fails_closed_before_contacting_blocked_pages(policy: str) -> None:
    paths = []

    def reply(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        return httpx.Response(200, text=policy)

    http = LayoffHTTP(transport=httpx.MockTransport(reply))
    with pytest.raises(SourceAccessError):
        http.fetch("https://example.test/reports/company")
    assert paths == ["/robots.txt"]


@pytest.mark.unit
@pytest.mark.parametrize(("rule", "path", "query", "allowed"), [
    ("/reports/", "/%72eports/company", "", False),
    ("/reports?company=acme$", "/reports", "company=%61cme", False),
    ("/reports%2fprivate$", "/reports%2Fprivate", "", False),
    ("/reports%2fprivate$", "/reports/private", "", True),
    ("/reports/%2a$", "/reports/company", "", True),
    ("/reports/%2a$", "/reports/%2A", "", False),
])
def test_robots_normalizes_escapes_without_decoding_reserved_characters(
    rule: str, path: str, query: str, allowed: bool
) -> None:
    policy = f"User-agent: *\nDisallow: {rule}"
    assert _robots_allows(policy, path, query, "job-insights-mcp/0.1") is allowed
