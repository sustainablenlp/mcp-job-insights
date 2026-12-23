"""Read the public Indiana DWD WARN layoff and closure report."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime
from urllib.parse import quote, urljoin, urlsplit

from bs4 import BeautifulSoup

from client.browser_auth import BrowserAuthPolicy
from client.layoff_http import SourceAccessError

WARN_URL = "https://www.in.gov/dwd/warn-notices/current-warn-notices/"
WARN_BROWSER_POLICY = BrowserAuthPolicy(
    "Indiana WARN", "www.in.gov", r"/dwd/warn-notices/current-warn-notices/?",
    ("Indiana DWD",),
)
_COLUMNS = {"company", "city", "affected workers", "notice date", "lo/cl date", "notice type"}
_CORPORATE_SUFFIX = re.compile(
    r"\s+(?P<suffix>incorporated|inc|corporation|corp|l\s*l\s*c|ltd|limited)$"
)
_SUFFIX_ALIASES = {"incorporated": "inc", "corporation": "corp", "limited": "ltd"}
_LAYOFF_OR_CLOSURE = re.compile(r"(?:LO|L/O|CL|LO/CL|LO AND CL)(?: \([^)]+\))?$", re.I)
_COUNT = re.compile(r"[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+")


def _employer_words(value: str) -> str:
    return " ".join(re.findall(r"\w+", value.casefold()))


def _employer_identity(words: str) -> tuple[str, str]:
    suffix = _CORPORATE_SUFFIX.search(words)
    if suffix is None:
        return words, ""
    legal_form = suffix["suffix"].replace(" ", "")
    return words[:suffix.start()], _SUFFIX_ALIASES.get(legal_form, legal_form)


def _report_date(value: str) -> str | None:
    try:
        return datetime.strptime(value, "%m/%d/%Y").date().isoformat()
    except ValueError:
        return None


def warn_notices(
    company: str, fetch: Callable[[str], str], *, exact_employer: bool = False
) -> list[dict]:
    """Return matching Indiana layoff and closure notices with published counts.

    Match the named employer after normalizing punctuation and legal suffixes.
    Exact employer mode compares the full published name, including any suffix.
    The source includes scheduled dates and does not establish completion.
    """
    soup = BeautifulSoup(fetch(WARN_URL), "html.parser")
    company_words = _employer_words(company)
    company_key, company_suffix = _employer_identity(company_words)
    for table in soup.find_all("table"):
        first_row = table.find("tr")
        if first_row is None:
            continue
        headers = [
            cell.get_text(" ", strip=True).casefold()
            for cell in first_row.find_all(["th", "td"], recursive=False)
        ]
        if not _COLUMNS.issubset(headers):
            continue
        notices = []
        matching_entities: dict[str, str] = {}
        for row in table.find_all("tr")[1:]:
            cells = row.find_all("td", recursive=False)
            if len(cells) < len(headers):
                continue
            record = dict(zip(headers, (cell.get_text(" ", strip=True) for cell in cells)))
            employer_words = _employer_words(record["company"])
            employer_key, employer_suffix = _employer_identity(employer_words)
            if not company_words:
                continue
            if exact_employer:
                if employer_words != company_words:
                    continue
            elif employer_key != company_key or (
                company_suffix and employer_suffix != company_suffix
            ):
                continue
            if not _LAYOFF_OR_CLOSURE.fullmatch(record["notice type"]):
                continue
            matching_entities.setdefault(employer_suffix, record["company"])
            notice_date = _report_date(record["notice date"])
            effective_date = _report_date(record["lo/cl date"])
            date = effective_date or notice_date
            if date is None:
                continue
            affected = record["affected workers"]
            source_url = WARN_URL
            if "" in headers:
                link = cells[headers.index("")].find("a", href=True)
                if link:
                    target = urlsplit(urljoin(WARN_URL, link["href"]))
                    if (
                        target.scheme == "https"
                        and target.netloc == "www.in.gov"
                        and target.path.startswith("/dwd/files/warnnotices/")
                    ):
                        source_url = target._replace(
                            path=quote(target.path, safe="/%:@!$&'()*+,;=")
                        ).geturl()
            headcount = int(affected.replace(",", "")) if _COUNT.fullmatch(affected) else None
            notices.append(
                {
                    "company": record["company"],
                    "date": date,
                    "date_type": "scheduled_effective" if effective_date else "notice",
                    "headcount": headcount,
                    "source_url": source_url,
                    "details": {
                        "jurisdiction": "Indiana",
                        "city": record["city"],
                        "notice_type": record["notice type"],
                        "notice_date": notice_date,
                        "effective_date_as_published": record["lo/cl date"],
                    },
                }
            )
        if len(matching_entities) > 1:
            names = ", ".join(sorted(matching_entities.values()))
            raise SourceAccessError(
                f"Indiana WARN matched multiple legal employers: {names}. "
                "Retry with the published employer name and set warn_exact_employer=true."
            )
        return notices
    raise SourceAccessError("Indiana DWD did not return its recognized WARN report table.")
