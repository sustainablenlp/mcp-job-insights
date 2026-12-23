"""Read the permission-gated, latest TrueUp tech layoff tracker."""
from __future__ import annotations

import re
from datetime import date, datetime

from bs4 import BeautifulSoup, Tag

from client.browser_auth import BrowserAuthError, BrowserAuthPolicy
from client.layoff_http import LayoffHTTP, SourceAccessError
from client.source_permissions import source_permitted

TRUEUP_URL = "https://www.trueup.io/layoffs"
TRUEUP_PERMISSION_ENV = "JOB_INSIGHTS_TRUEUP_PERMISSION"
TRUEUP_BROWSER_POLICY = BrowserAuthPolicy("TrueUp", "www.trueup.io", r"/layoffs/?")
TRUEUP_COVERAGE = "Latest listed tech layoff reports only (not a complete company history)"
TRUEUP_PERMISSION_NOTE = (
    "TrueUp restricts automated access (https://trueup.io/terms, section 10). "
    f"Confirm prior written permission in the local browser prompt, or set {TRUEUP_PERMISSION_ENV}=1 "
    "only if authorized for automated collection and use of this evidence."
)
_UPDATE_DATE = re.compile(r"\bUpdated\s+([A-Za-z]{3,9}\s+\d{1,2},\s+\d{4})\b", re.I)
_GROUP_DATE = re.compile(r"(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),\s+([A-Za-z]{3,9}\s+\d{1,2})", re.I)
_COUNT = re.compile(r"([0-9]+|[0-9]{1,3}(?:,[0-9]{3})+) people", re.I)
_PERCENT = re.compile(r"(\d{1,3}(?:\.\d+)?)% of staff", re.I)
_HEADINGS = ["h1", "h2", "h3", "h4", "h5", "h6"]


def trueup_permitted() -> bool:
    """Only the operator can attest prior provider permission, not a tool argument."""
    try:
        return source_permitted(TRUEUP_PERMISSION_ENV, "TrueUp")
    except BrowserAuthError as exc:
        raise SourceAccessError(f"TrueUp permission prompt failed: {exc}") from exc


def trueup_layoffs(company: str, http: LayoffHTTP) -> list[dict]:
    if not trueup_permitted():
        raise SourceAccessError(TRUEUP_PERMISSION_NOTE)
    html = http.fetch(TRUEUP_URL, browser_policy=TRUEUP_BROWSER_POLICY, cache_response=False)
    return parse_trueup_layoffs(company, html)


def _date(value: str) -> date:
    for fmt in ("%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise SourceAccessError("TrueUp returned an unrecognized report date.")


def _group_date(heading: str, updated: date) -> date:
    parts = _GROUP_DATE.fullmatch(heading)
    if parts is None:
        raise SourceAccessError("TrueUp returned an unrecognized latest-report heading.")
    # A latest-report group uses a month/day and weekday. Anchor to the
    # published update date, not today's date. Handle a new-year rollover.
    for year in (updated.year, updated.year - 1):
        try:
            reported = _date(f"{parts[2]}, {year}")
        except SourceAccessError:
            continue
        if reported <= updated and (updated - reported).days <= 366:
            if reported.strftime("%A").casefold() != parts[1].casefold():
                break
            return reported
    raise SourceAccessError("TrueUp report date does not match the published weekday.")


def _company_key(value: str) -> str:
    return " ".join(value.casefold().split())


def _row(row: Tag, reported: date) -> dict:
    # A recognized semantic entry begins with the employer's name. Require
    # separate report text instead of inferring evidence from arbitrary links.
    parts = list(row.stripped_strings)
    if len(parts) < 2 or not parts[0].strip() or _COUNT.fullmatch(parts[0]):
        raise SourceAccessError("TrueUp returned an unrecognized latest-report entry.")
    counts = {int(match[1].replace(",", "")) for value in parts[1:] if (match := _COUNT.fullmatch(value))}
    percentages = {float(match[1]) for value in parts[1:] if (match := _PERCENT.fullmatch(value))}
    if len(counts) > 1 or len(percentages) > 1 or any(n > 100 for n in percentages):
        raise SourceAccessError("TrueUp returned ambiguous reported counts.")
    return {
        "company": parts[0],
        "date": reported.isoformat(),
        "date_type": "reported",
        "headcount": next(iter(counts), None),
        "source_url": TRUEUP_URL,
        "details": {
            "employee_reported": any(value.casefold() == "employee reported layoffs" for value in parts[1:]),
            "percent_of_staff": next(iter(percentages), None),
        },
    }


def parse_trueup_layoffs(company: str, html: str) -> list[dict]:
    """Recognize only dated semantic entries in the latest tracker section.

    Unknown/changed layouts are unavailable, not a successful empty search.
    This is a bounded, visible-page parser, not a full historical export.
    """
    soup = BeautifulSoup(html, "html.parser")
    for node in soup.select("script, style, template, [hidden], [aria-hidden=true]"):
        node.decompose()
    updates = set(_UPDATE_DATE.findall(soup.get_text(" ", strip=True)))
    if len(updates) != 1:
        raise SourceAccessError("TrueUp did not return a recognizable tracker update date.")
    updated = _date(updates.pop())
    latest = [
        h for h in soup.find_all(_HEADINGS)
        if h.get_text(" ", strip=True).casefold() == "latest layoffs"
    ]
    if len(latest) != 1:
        raise SourceAccessError("TrueUp did not return its recognized latest layoffs section.")
    heading_level = int(latest[0].name[1])
    reported = None
    entries_in_group = 0
    rows = []
    for node in latest[0].find_all_next(_HEADINGS + ["li", "article"]):
        if node.name in _HEADINGS:
            if int(node.name[1]) <= heading_level:
                break
            if node.find_parent(["li", "article"]):
                continue
            if reported is not None and not entries_in_group:
                raise SourceAccessError("TrueUp returned a dated group without recognizable report entries.")
            reported = _group_date(node.get_text(" ", strip=True), updated)
            entries_in_group = 0
        elif reported is not None and not node.find_parent(["li", "article"]):
            rows.append(_row(node, reported))
            entries_in_group += 1
    if not rows or not entries_in_group:
        raise SourceAccessError("TrueUp did not return recognized dated report entries.")
    return [row for row in rows if _company_key(row["company"]) == _company_key(company)]
