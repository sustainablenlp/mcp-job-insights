"""Read SEC EDGAR issuer metadata and Item 2.05 restructuring evidence."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import date
from typing import Any

from client.layoff_http import SourceAccessError

EDGAR_URL = "https://www.sec.gov/edgar/search/"
EDGAR_COVERAGE = (
    "Checks the recent SEC submissions history for one issuer's 8-K and 8-K/A "
    "Item 2.05 filings. Item 2.05 can cover exit or disposal costs without layoffs. "
    "Dates are filing dates and employee counts are unavailable in these records. "
    "Amendments can refer to a filing already listed."
)
ISSUER_INDEX_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions"
ARCHIVES_URL = "https://www.sec.gov/Archives/edgar/data"
RESTRUCTURING_ITEM = "2.05"
CURRENT_REPORT_FORMS = {"8-K", "8-K/A"}
RECENT_COLUMNS = ("form", "items", "filingDate", "accessionNumber")


def _json_object(url: str, fetch: Callable[[str], str]) -> dict[str, Any]:
    try:
        data = json.loads(fetch(url))
    except ValueError as exc:
        raise SourceAccessError("SEC EDGAR returned invalid JSON.") from exc
    if not isinstance(data, dict):
        raise SourceAccessError("SEC EDGAR returned an unexpected JSON structure.")
    return data


def _issuer_name(value: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", value.casefold()))


def _resolve_cik(company: str, fetch: Callable[[str], str]) -> int:
    explicit = re.fullmatch(r"CIK\s*:?\s*([0-9]{1,10})", company, re.IGNORECASE)
    if explicit:
        cik = int(explicit[1])
        if not cik:
            raise SourceAccessError("Specify a nonzero SEC CIK.")
        return cik

    index = _json_object(ISSUER_INDEX_URL, fetch)
    normalized_name = _issuer_name(company)
    normalized_ticker = company.casefold()
    matches = set()
    for record in index.values():
        if not isinstance(record, dict):
            raise SourceAccessError("SEC EDGAR issuer index format was unrecognized.")
        title = record.get("title")
        ticker = record.get("ticker")
        cik = record.get("cik_str")
        if (
            not isinstance(title, str)
            or not isinstance(ticker, str)
            or type(cik) is not int
            or not 0 < cik < 10**10
        ):
            raise SourceAccessError("SEC EDGAR issuer index format was unrecognized.")
        if (
            ticker.casefold() == normalized_ticker
            or _issuer_name(title) == normalized_name
        ):
            matches.add(cik)
    if len(matches) == 1:
        return matches.pop()
    if matches:
        raise SourceAccessError("SEC EDGAR matched multiple issuers. Use an explicit CIK.")
    raise SourceAccessError("SEC EDGAR found no exact issuer match. Use a ticker or explicit CIK.")


def _nonempty_strings(values: Any) -> list[str]:
    if not isinstance(values, list):
        return []
    return [value.strip() for value in values if isinstance(value, str) and value.strip()]


def edgar_company_profile(company: str, fetch: Callable[[str], str]) -> dict[str, Any]:
    """Return issuer identity and listing evidence from EDGAR submissions."""
    cik = _resolve_cik(company.strip(), fetch)
    url = f"{SUBMISSIONS_URL}/CIK{cik:010d}.json"
    document = _json_object(url, fetch)
    name = document.get("name")
    if not isinstance(name, str) or not name.strip():
        raise SourceAccessError("SEC EDGAR issuer name was unrecognized.")
    tickers = _nonempty_strings(document.get("tickers"))
    exchanges = _nonempty_strings(document.get("exchanges"))
    return {
        "company": name,
        "company_type": "public" if tickers and exchanges else "unknown",
        "cik": f"{cik:010d}",
        "tickers": tickers,
        "exchanges": exchanges,
        "source_url": url,
    }


def edgar_filings(company: str, fetch: Callable[[str], str]) -> list[dict[str, Any]]:
    """Return dated source links for recent Item 2.05 filings of one exact issuer."""
    cik = _resolve_cik(company.strip(), fetch)
    document = _json_object(f"{SUBMISSIONS_URL}/CIK{cik:010d}.json", fetch)
    issuer_name = document.get("name")
    filings = document.get("filings")
    recent = filings.get("recent") if isinstance(filings, dict) else None
    if not isinstance(issuer_name, str) or not issuer_name or not isinstance(recent, dict):
        raise SourceAccessError("SEC EDGAR recent filing history format was unrecognized.")
    columns = [recent.get(column) for column in RECENT_COLUMNS]
    if not all(isinstance(column, list) for column in columns):
        raise SourceAccessError("SEC EDGAR recent filing history format was unrecognized.")
    if len({len(column) for column in columns}) != 1:
        raise SourceAccessError("SEC EDGAR recent filing history columns did not align.")

    rows = []
    for form, items, filing_date, accession in zip(*columns, strict=True):
        if not isinstance(form, str):
            raise SourceAccessError("SEC EDGAR filing form or item metadata was unrecognized.")
        if form not in CURRENT_REPORT_FORMS:
            continue
        if not isinstance(items, str):
            raise SourceAccessError("SEC EDGAR current report item metadata was unrecognized.")
        if RESTRUCTURING_ITEM not in {
            item.strip() for item in items.split(",")
        }:
            continue
        try:
            filed_on = date.fromisoformat(filing_date).isoformat()
        except (TypeError, ValueError) as exc:
            raise SourceAccessError("SEC EDGAR filing date was unrecognized.") from exc
        if not isinstance(accession, str) or not re.fullmatch(
            r"[0-9]{10}-[0-9]{2}-[0-9]{6}", accession
        ):
            raise SourceAccessError("SEC EDGAR filing accession number was unrecognized.")
        archive_dir = accession.replace("-", "")
        rows.append(
            {
                "company": issuer_name,
                "date": filed_on,
                "date_type": "filing_date",
                "headcount": None,
                "source_url": f"{ARCHIVES_URL}/{cik}/{archive_dir}/{accession}-index.htm",
                "details": f"Form {form}, Item {RESTRUCTURING_ITEM}: Costs Associated "
                "with Exit or Disposal Activities. Review the filing for employee impacts.",
            }
        )
    return sorted(rows, key=lambda row: row["date"], reverse=True)
