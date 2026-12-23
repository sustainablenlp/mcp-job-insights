"""Trusted provider registrations for the generic authentication tool.

Each registration builds a supported research URL and checks the same
provider permissions and robots policy as the corresponding research adapter.
No caller-provided URL, browser policy, or arbitrary website is accepted.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from contextlib import closing
from dataclasses import dataclass
from types import MappingProxyType

from client.blind_client import BLIND_BROWSER_POLICY, BlindClient
from client.browser_auth import BrowserAuthPolicy
from client.layoff_http import LayoffHTTP, SourceAccessError
from client.myvisajobs_client import VISA_BROWSER_POLICY, MyVisaJobsClient
from client.trueup_client import (
    TRUEUP_BROWSER_POLICY, TRUEUP_PERMISSION_NOTE, TRUEUP_URL, trueup_permitted,
)
from client.warn_client import WARN_BROWSER_POLICY, WARN_URL


@dataclass(frozen=True)
class AuthProvider:
    """A trusted adapter, not an instruction or URL supplied by an agent."""

    policy: BrowserAuthPolicy
    requires_company: bool
    prepare_url: Callable[[str | None], str]
    research_tools: tuple[str, ...]


def _blind_target(company: str | None) -> str:
    with closing(BlindClient()) as client:
        url = client.topic_url(company or "", "culture")
        client.check_research_url(url)
        return url


def _visa_target(company: str | None) -> str:
    with closing(MyVisaJobsClient()) as client:
        url = client._search_url(company or "")
        client.check_research_url(url)
        return url


def _trueup_target(company: str | None) -> str:
    if not trueup_permitted():
        raise SourceAccessError(TRUEUP_PERMISSION_NOTE)
    LayoffHTTP().check_allowed(TRUEUP_URL, browser_policy=TRUEUP_BROWSER_POLICY)
    return TRUEUP_URL


def _warn_target(company: str | None) -> str:
    LayoffHTTP().check_allowed(WARN_URL, browser_policy=WARN_BROWSER_POLICY)
    return WARN_URL


AUTH_PROVIDERS: Mapping[str, AuthProvider] = MappingProxyType({
    "blind": AuthProvider(
        BLIND_BROWSER_POLICY, True, _blind_target,
        ("search_blind", "read_blind_post", "research_company", "deep_dive_company", "culture_reviews"),
    ),
    "trueup": AuthProvider(TRUEUP_BROWSER_POLICY, False, _trueup_target, ("layoff_history",)),
    "myvisajobs": AuthProvider(
        VISA_BROWSER_POLICY, True, _visa_target, ("visa_sponsorship", "green_card_sponsorship"),
    ),
    "indiana_warn": AuthProvider(WARN_BROWSER_POLICY, False, _warn_target, ("layoff_history",)),
})
