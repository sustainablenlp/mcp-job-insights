"""Collect layoff records and report the coverage of each source."""

from __future__ import annotations

import logging
import os
import re
from functools import partial
from typing import Any

from client.edgar_client import EDGAR_COVERAGE, EDGAR_URL, edgar_filings
from client.layoff_http import LayoffHTTP, SourceAccessError
from client.layoff_trackers import TRACKERS
from client.myvisajobs_client import USER_AGENT
from client.warn_client import WARN_URL, warn_notices

logger = logging.getLogger(__name__)
SEC_CONTACT_ENV = "JOB_INSIGHTS_SEC_CONTACT_EMAIL"
SEC_CONTACT_PATTERN = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+", flags=re.ASCII)


class LayoffResearch:
    """Combine public source results without totaling possibly overlapping reports."""

    def __init__(self, http: LayoffHTTP | None = None) -> None:
        self._http = http if http is not None else LayoffHTTP()

    def layoff_history(self, company: str, *, warn_exact_employer: bool = False) -> dict[str, Any]:
        """Return source-linked records and a status for each provider."""
        contact = os.getenv(SEC_CONTACT_ENV, "").strip()
        sources = [
            (
                "WARN", WARN_URL, partial(warn_notices, exact_employer=warn_exact_employer),
                "Indiana state notices", self._http.fetch,
            ),
            ("SEC EDGAR", EDGAR_URL, edgar_filings, EDGAR_COVERAGE,
             partial(self._http.fetch, user_agent=f"{USER_AGENT} {contact}")),
        ]
        events: list[dict[str, Any]] = []
        statuses = []
        for name, url, reader, coverage, fetch in sources:
            status = {"source": name, "browser_fallback_url": url, "coverage": coverage}
            try:
                if name == "SEC EDGAR" and not (
                    contact.isascii() and SEC_CONTACT_PATTERN.fullmatch(contact)
                ):
                    raise SourceAccessError(f"Set {SEC_CONTACT_ENV} to identify SEC requests.")
                rows = reader(company, fetch)
            except SourceAccessError as exc:
                logger.info("Layoff source %s unavailable: %s", name, exc)
                statuses.append({**status, "status": "unavailable", "note": str(exc)})
                continue
            statuses.append({**status, "status": "searched", "records": len(rows)})
            events.extend({**row, "source": name} for row in rows)
        statuses.extend(
            {
                "source": name, "browser_fallback_url": url, "status": "browser_only",
                "coverage": "Supplementary tech layoff tracker", "note": note,
            }
            for name, url, note in TRACKERS
        )
        events.sort(key=lambda row: row["date"], reverse=True)
        return {
            "company": company,
            "events": events,
            "sources": statuses,
            "evidence_note": (
                "Check each record's date type and source. Notices, filings and reports may "
                "describe the same action. Missing coverage or matches cannot establish "
                "that an employer had no layoffs."
            ),
        }
