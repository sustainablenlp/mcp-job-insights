"""Combine source-linked public issuer and optional private company evidence."""

from __future__ import annotations

import logging
import os
from typing import Any

from client.crunchbase_client import CRUNCHBASE_URL, crunchbase_company_profile
from client.edgar_client import EDGAR_URL, edgar_company_profile
from client.layoff_http import LayoffHTTP, SourceAccessError
from client.sec_access import sec_fetch

CRUNCHBASE_KEY_ENV = "JOB_INSIGHTS_CRUNCHBASE_API_KEY"
logger = logging.getLogger(__name__)


class CompanyResearch:
    """Look up a company and disclose each source's access and coverage."""

    def __init__(self, http: LayoffHTTP | None = None) -> None:
        self._http = http if http is not None else LayoffHTTP()

    def company_profile(self, company: str, *, include_crunchbase: bool = False) -> dict[str, Any]:
        """Return provider profiles without inferring a type from missing evidence."""
        profiles = []
        sources = []
        for name, url, lookup in (
            ("SEC EDGAR", EDGAR_URL, lambda: edgar_company_profile(company, sec_fetch(self._http))),
            ("Crunchbase", CRUNCHBASE_URL, lambda: self._crunchbase(company)),
        ):
            source = {"source": name, "browser_fallback_url": url}
            if name == "Crunchbase" and not include_crunchbase:
                sources.append({**source, "status": "disabled", "note": "Pass include_crunchbase=true to opt in."})
                continue
            try:
                profile = lookup()
            except SourceAccessError as exc:
                logger.info("Company profile source %s unavailable", name)
                sources.append({**source, "status": "unavailable", "note": str(exc)})
                continue
            profiles.append({**profile, "source": name})
            sources.append({**source, "status": "matched"})

        # A ticker in one provider can be a company name in the other.
        # Preserve legal suffixes and leave aliases for the caller to verify.
        names = {" ".join(p["company"].casefold().split()) for p in profiles}
        identity_conflict = len(names) > 1
        types = {p["company_type"] for p in profiles if p.get("company_type") not in (None, "unknown")}
        return {
            "company": company,
            "company_type": next(iter(types)) if not identity_conflict and len(types) == 1 else "unknown",
            "identity_conflict": identity_conflict,
            "profiles": profiles,
            "sources": sources,
            "evidence_note": (
                "Verify the legal entity across sources. Missing public listing evidence "
                "does not establish that a company is private or a startup."
            ),
        }

    def _crunchbase(self, company: str) -> dict[str, Any]:
        key = os.getenv(CRUNCHBASE_KEY_ENV, "").strip()
        if not key:
            raise SourceAccessError(f"Set {CRUNCHBASE_KEY_ENV} to use the official Crunchbase API.")
        return crunchbase_company_profile(company, key, self._http)
