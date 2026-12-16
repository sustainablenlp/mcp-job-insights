"""Offline verification of live-source access policy."""

import httpx
import pytest

from client.layoff_http import LayoffHTTP, SourceAccessError


@pytest.mark.unit
@pytest.mark.parametrize("policy", [
    "User-agent: *\nDisallow: /reports/*\nAllow: /reports/home$",
    "User-agent: *\nDisallow: /reports/\nUser-agent: job\nAllow: /reports/",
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
