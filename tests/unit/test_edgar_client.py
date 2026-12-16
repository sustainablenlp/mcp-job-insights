"""Offline coverage of SEC issuer resolution and filing evidence."""

import json

import pytest

from client.edgar_client import edgar_filings
from client.layoff_http import SourceAccessError

TICKERS = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS = "https://data.sec.gov/submissions/CIK0000012345.json"
ISSUERS = {
    "0": {"cik_str": 12345, "ticker": "ACME", "title": "Acme, Inc."},
    "1": {"cik_str": 12345, "ticker": "ACMEB", "title": "Acme, Inc."},
    "2": {"cik_str": 67890, "ticker": "ACMET", "title": "Acme Tools Inc."},
}


def fetch_from(responses):
    return lambda url: json.dumps(responses[url])


def submissions():
    return {
        "name": "Acme, Inc.",
        "filings": {
            "recent": {
                "form": ["8-K", "8-K", "8-K/A", "10-Q"],
                "items": ["2.05,9.01", "2.051", "2.05", "2.05"],
                "filingDate": ["2026-01-09", "2026-01-10", "2026-02-09", "2026-02-10"],
                "accessionNumber": [
                    "0000012345-26-000001",
                    "0000012345-26-000002",
                    "0000012345-26-000003",
                    "0000012345-26-000004",
                ],
            }
        },
    }


@pytest.mark.unit
@pytest.mark.parametrize("company", ["Acme Inc", "acme", "CIK 12345"])
def test_edgar_returns_only_exact_item_205_filing_leads(company):
    rows = edgar_filings(company, fetch_from({TICKERS: ISSUERS, SUBMISSIONS: submissions()}))

    assert [row["date"] for row in rows] == ["2026-02-09", "2026-01-09"]
    assert rows[0]["company"] == "Acme, Inc."
    assert rows[0]["date_type"] == "filing_date"
    assert rows[0]["headcount"] is None
    assert rows[0]["source_url"] == (
        "https://www.sec.gov/Archives/edgar/data/12345/000001234526000003/"
        "0000012345-26-000003-index.htm"
    )


@pytest.mark.unit
def test_edgar_requires_unambiguous_issuer():
    issuers = {**ISSUERS, "3": {"cik_str": 56789, "ticker": "ACME", "title": "Acme"}}

    with pytest.raises(SourceAccessError, match="multiple"):
        edgar_filings("Acme", fetch_from({TICKERS: issuers}))


@pytest.mark.unit
def test_edgar_rejects_malformed_recent_columns():
    document = submissions()
    document["filings"]["recent"]["items"] = []

    with pytest.raises(SourceAccessError, match="filing"):
        edgar_filings("CIK 12345", fetch_from({SUBMISSIONS: document}))
