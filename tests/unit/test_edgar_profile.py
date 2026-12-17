"""Offline verification of SEC issuer listing evidence."""

import json

import pytest

from client.edgar_client import edgar_company_profile


@pytest.mark.parametrize(
    ("tickers", "exchanges", "company_type"),
    [
        (["ACME"], ["Nasdaq"], "public"),
        (["ACME"], [], "unknown"),
        ([], ["Nasdaq"], "unknown"),
        (None, None, "unknown"),
    ],
)
def test_edgar_profile_requires_ticker_and_exchange(tickers, exchanges, company_type):
    url = "https://data.sec.gov/submissions/CIK0000001234.json"

    def fetch(request_url):
        assert request_url == url
        return json.dumps({"name": "Acme Inc.", "tickers": tickers, "exchanges": exchanges})

    profile = edgar_company_profile("CIK: 1234", fetch)

    assert profile["company"] == "Acme Inc."
    assert profile["cik"] == "0000001234"
    assert profile["company_type"] == company_type
    assert profile["source_url"] == url
