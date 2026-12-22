"""Collect layoff records and report the coverage of each source."""

from __future__ import annotations

import logging
from functools import partial
from typing import Any

from client.edgar_client import EDGAR_COVERAGE, EDGAR_URL, edgar_filings
from client.layoff_http import LayoffHTTP, SourceAccessError
from client.layoff_trackers import TRACKERS
from client.sec_access import sec_fetch
from client.trueup_client import (
    TRUEUP_COVERAGE, TRUEUP_PERMISSION_NOTE, TRUEUP_URL, trueup_layoffs, trueup_permitted,
)
from client.warn_client import WARN_BROWSER_POLICY, WARN_URL, warn_notices

logger = logging.getLogger(__name__)


class LayoffResearch:
    """Combine public source results without totaling possibly overlapping reports."""

    def __init__(self, http: LayoffHTTP | None = None) -> None:
        self._http = http if http is not None else LayoffHTTP()

    def layoff_history(self, company: str, *, warn_exact_employer: bool = False) -> dict[str, Any]:
        """Return source-linked records and a status for each provider."""
        sources = [
            (
                "WARN", WARN_URL, partial(warn_notices, exact_employer=warn_exact_employer),
                "Indiana state notices", partial(self._http.fetch, browser_policy=WARN_BROWSER_POLICY),
            ),
            ("SEC EDGAR", EDGAR_URL, edgar_filings, EDGAR_COVERAGE, None),
        ]
        trueup_failure = None
        try:
            trueup_enabled = trueup_permitted()
        except SourceAccessError as exc:
            trueup_enabled = False
            trueup_failure = str(exc)
        if trueup_enabled:
            sources.append(("TrueUp", TRUEUP_URL, trueup_layoffs, TRUEUP_COVERAGE, self._http))
        events: list[dict[str, Any]] = []
        statuses = []
        for name, url, reader, coverage, fetch in sources:
            status = {"source": name, "browser_fallback_url": url, "coverage": coverage}
            try:
                rows = reader(company, fetch if fetch is not None else sec_fetch(self._http))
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
        if not trueup_enabled:
            statuses.append({
                "source": "TrueUp", "browser_fallback_url": TRUEUP_URL,
                "coverage": TRUEUP_COVERAGE, "status": "unavailable" if trueup_failure else "browser_only",
                "note": trueup_failure or TRUEUP_PERMISSION_NOTE,
            })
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
