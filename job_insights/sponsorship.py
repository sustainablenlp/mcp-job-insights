"""Shared employer selection and evidence shaping for sponsorship tools."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from client.myvisajobs_client import MyVisaJobsSource

GREEN_CARD_EVIDENCE_NOTE = (
    "These are historical labor certification filing counts. They do not establish "
    "I-140 petitions, I-485 adjustments, approvals, or sponsorship for a specific role."
)


def _employer_key(name: str) -> str:
    normalized = unicodedata.normalize("NFKC", name).casefold().replace(".", "")
    return " ".join(re.findall(r"[^\W_]+", normalized))


class SponsorshipResearch:
    """Resolve an employer once per lookup and shape the relevant filing evidence."""

    def __init__(self, source: MyVisaJobsSource) -> None:
        self._source = source

    def visa_sponsorship(
        self, company: str, employer_profile_url: str | None = None
    ) -> dict[str, Any]:
        """Return combined filing evidence for a matched or selected employer."""
        company = company.strip()
        if not company:
            raise ValueError("company must not be empty")

        result = self._source.visa_sponsorship(company)
        employers = result["employers"]
        key = _employer_key(company)
        exact = [row for row in employers if key and _employer_key(row["employer"]) == key]
        candidates = exact or employers
        selected = exact
        if employer_profile_url is not None and candidates:
            selected = [row for row in candidates if row["source_url"] == employer_profile_url]
            if len(selected) != 1:
                raise ValueError("employer_profile_url must identify one returned employer candidate")
        if len(selected) == 1:
            return {
                **result,
                "status": "matched",
                "employers": [{**selected[0], "filing_period": selected[0].get("filing_period")}],
                "employer_candidates": [],
            }
        if candidates:
            return {
                **result,
                "status": "needs_employer_selection",
                "employers": [],
                "employer_candidates": [
                    {"employer": row["employer"], "source_url": row["source_url"]}
                    for row in candidates
                ],
                "selection_note": (
                    "Retry with the same company and pass the chosen candidate's source_url "
                    "as employer_profile_url."
                ),
            }
        return {**result, "employer_candidates": []}

    def green_card_sponsorship(
        self, company: str, employer_profile_url: str | None = None
    ) -> dict[str, Any]:
        """Return the same employer lookup with only green-card LC evidence."""
        result = self.visa_sponsorship(company, employer_profile_url)
        result.pop("l1_o1", None)
        result["evidence_note"] = GREEN_CARD_EVIDENCE_NOTE
        result["employers"] = [
            {key: value for key, value in employer.items() if key not in {"h1b_lca", "visa_rank"}}
            for employer in result["employers"]
        ]
        return result
