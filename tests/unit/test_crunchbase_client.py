"""Offline tests for the official Crunchbase API and credential isolation."""

import httpx
import pytest

from client.crunchbase_client import crunchbase_company_profile
from client.layoff_http import LayoffHTTP, SourceAccessError

pytestmark = pytest.mark.unit
API_KEY = "fixture-key"


def test_crunchbase_exact_lookup_returns_reported_status_and_funding_stage(monkeypatch):
    monkeypatch.setattr("client.layoff_http.REQUEST_INTERVAL_SECONDS", 0)
    requests = []

    def reply(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/robots.txt":
            assert "X-cb-user-key" not in request.headers
            return httpx.Response(200, text="User-agent: *\nDisallow:")
        assert request.headers["X-cb-user-key"] == API_KEY
        assert API_KEY not in str(request.url)
        if request.url.path.endswith("/autocompletes"):
            assert request.url.params["query"] == "Acme"
            return httpx.Response(200, json={"entities": [
                {"identifier": {"value": "Acme Labs", "permalink": "acme-labs"}},
                {"identifier": {"value": "Acme", "permalink": "acme"}},
            ]})
        assert request.url.path.endswith("/organizations/acme")
        return httpx.Response(200, json={"properties": {
            "identifier": {"value": "Acme"},
            "ipo_status": "private",
            "funding_stage": "seed",
        }})

    http = LayoffHTTP(transport=httpx.MockTransport(reply))
    result = crunchbase_company_profile("Acme", API_KEY, http)

    assert result == {
        "company": "Acme", "company_type": "private", "ipo_status": "private",
        "funding_stage": "seed", "source_url": "https://www.crunchbase.com/organization/acme",
    }
    assert crunchbase_company_profile("Acme", API_KEY, http) == result
    assert len(requests) == 3


def test_authenticated_fetch_cannot_read_another_credential_cache(monkeypatch):
    monkeypatch.setattr("client.layoff_http.REQUEST_INTERVAL_SECONDS", 0)

    def reply(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            assert "X-cb-user-key" not in request.headers
            return httpx.Response(200, text="User-agent: *\nDisallow:")
        if request.headers.get("X-cb-user-key") == API_KEY:
            return httpx.Response(200, text="licensed response")
        return httpx.Response(403)

    http = LayoffHTTP(transport=httpx.MockTransport(reply))
    url = "https://api.crunchbase.com/v4/data/sample"
    assert http.fetch(
        "https://api.crunchbase.com/robots.txt", headers={"X-cb-user-key": API_KEY}
    ).startswith("User-agent:")
    assert http.fetch(url, headers={"X-cb-user-key": API_KEY}) == "licensed response"
    with pytest.raises(SourceAccessError, match="403"):
        http.fetch(url, headers={"X-cb-user-key": "another-key"})
    with pytest.raises(SourceAccessError, match="403"):
        http.fetch(url)
