"""Identify public SEC requests using the operator's configured contact."""

import os
import re
from collections.abc import Callable
from functools import partial

from client.layoff_http import LayoffHTTP, SourceAccessError
from client.myvisajobs_client import USER_AGENT

SEC_CONTACT_ENV = "JOB_INSIGHTS_SEC_CONTACT_EMAIL"
SEC_CONTACT_PATTERN = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+", flags=re.ASCII)


def sec_fetch(http: LayoffHTTP) -> Callable[[str], str]:
    """Build an identified SEC fetcher or explain missing configuration."""
    contact = os.getenv(SEC_CONTACT_ENV, "").strip()
    if not contact.isascii() or not SEC_CONTACT_PATTERN.fullmatch(contact):
        raise SourceAccessError(f"Set {SEC_CONTACT_ENV} to identify SEC requests.")
    return partial(http.fetch, user_agent=f"{USER_AGENT} {contact}")
