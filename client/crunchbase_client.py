"""Read company status from the licensed Crunchbase API."""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlencode

from client.layoff_http import LayoffHTTP, SourceAccessError

CRUNCHBASE_URL = "https://www.crunchbase.com/"
API_URL = "https://api.crunchbase.com/v4/data"
API_KEY_HEADER = "X-cb-user-key"
COMPANY_COLLECTION = "organization.companies"
PROFILE_FIELDS = "identifier,ipo_status,funding_stage"


def _name_key(company: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", company.casefold()))


def crunchbase_company_profile(company: str, api_key: str, http: LayoffHTTP) -> dict[str, Any]:
    """Resolve one exact company or an explicit Crunchbase organization permalink."""
    if not re.fullmatch(r"[!-~]+", api_key):
        raise SourceAccessError("A valid Crunchbase API key is required.")

    def read(url: str) -> dict[str, Any]:
        try:
            payload = json.loads(http.fetch(url, headers={API_KEY_HEADER: api_key}))
        except ValueError:
            raise SourceAccessError("Crunchbase returned invalid JSON.") from None
        if not isinstance(payload, dict):
            raise SourceAccessError("Crunchbase returned an unexpected response.")
        return payload

    selector = re.fullmatch(r"Crunchbase:\s*([a-zA-Z0-9][a-zA-Z0-9_-]*)", company, flags=re.I)
    permalink = selector[1] if selector else None
    if permalink is None:
        query = urlencode({"query": company, "collection_ids": COMPANY_COLLECTION, "limit": 25})
        entities = read(f"{API_URL}/autocompletes?{query}").get("entities")
        if not isinstance(entities, list):
            raise SourceAccessError("Crunchbase search response was unrecognized.")
        matches = set()
        for row in entities:
            identifier = row.get("identifier") if isinstance(row, dict) else None
            if not isinstance(identifier, dict):
                continue
            name, candidate = identifier.get("value"), identifier.get("permalink")
            if (
                isinstance(name, str)
                and _name_key(company) == _name_key(name)
                and isinstance(candidate, str)
                and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", candidate)
            ):
                matches.add(candidate)
        if len(matches) != 1:
            reason = "matched multiple companies" if matches else "found no exact company match"
            raise SourceAccessError(
                f"Crunchbase {reason}. Use Crunchbase: <organization permalink> from its company URL."
            )
        permalink = matches.pop()

    query = urlencode({"field_ids": PROFILE_FIELDS})
    properties = read(f"{API_URL}/entities/organizations/{permalink}?{query}").get("properties")
    identifier = properties.get("identifier") if isinstance(properties, dict) else None
    if not isinstance(identifier, dict) or not isinstance(identifier.get("value"), str):
        raise SourceAccessError("Crunchbase company profile response was unrecognized.")
    if not selector and _name_key(identifier["value"]) != _name_key(company):
        raise SourceAccessError("Crunchbase profile name did not match the requested company.")
    status = properties.get("ipo_status")
    stage = properties.get("funding_stage")
    return {
        "company": identifier["value"],
        "company_type": status if status in ("public", "private") else "unknown",
        "ipo_status": status if status in ("public", "private", "delisted") else None,
        "funding_stage": stage if isinstance(stage, str) else None,
        "source_url": f"{CRUNCHBASE_URL}organization/{permalink}",
    }
