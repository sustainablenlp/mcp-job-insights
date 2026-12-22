"""Collect culture evidence and explain how each source can be used."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from client.blind_client import BASE_URL as BLIND_URL
from client.blind_client import (
    PERMISSION_MESSAGE,
    BlindBlocked,
    BlindError,
    BlindPermissionRequired,
    blind_requests_enabled,
    post_to_dict,
)
from client.culture_sources import review_browser_sources

if TYPE_CHECKING:
    from job_insights.api import BlindSource

logger = logging.getLogger(__name__)
CULTURE_AREAS = ("culture", "work-life-balance", "benefits", "red-flags")


class CultureResearch:
    """Group linked Blind evidence by topic and provide manual review sources."""

    def __init__(self, blind: BlindSource) -> None:
        self._blind = blind

    def culture_reviews(self, company: str, max_posts_per_area: int) -> dict[str, Any]:
        """Return evidence and access status independently for each area."""
        topics = {}
        skip_status = "browser_only"
        try:
            topics = {
                row["topic"]: row["url"] for row in self._blind.get_company_topics(company)
            }
        except ValueError:
            blind_skip = "This company name cannot be mapped to a Blind topic URL."
        else:
            try:
                blind_skip = None if blind_requests_enabled() else PERMISSION_MESSAGE
            except BlindError as exc:
                blind_skip = str(exc)
                skip_status = "blocked" if isinstance(exc, BlindBlocked) else "unavailable"

        areas = {}
        for topic in CULTURE_AREAS:
            url = topics.get(topic)
            if blind_skip or not url:
                areas[topic] = {
                    "status": skip_status,
                    "source_url": url or BLIND_URL,
                    "posts": [],
                    "note": blind_skip or "No public Blind topic URL is available.",
                }
                continue
            areas[topic] = self._search_topic(company, topic, url, max_posts_per_area)

        states = {area["status"] for area in areas.values()}
        if len(states) == 1:
            blind_status = states.pop()
        else:
            blind_status = "partial" if "searched" in states else "unavailable"
        return {
            "company": company,
            "areas": areas,
            "sources": [
                {
                    "source": "Blind",
                    "status": blind_status,
                    "browser_fallback_url": BLIND_URL,
                    "coverage": "Public company discussions for the four requested areas.",
                    **({"note": blind_skip} if blind_skip else {}),
                },
                *review_browser_sources(company),
            ],
            "evidence_note": (
                "Employee reviews and anonymous posts are self-selected reports. Use "
                "linked evidence and preserve team, location, role and time when known. "
                "No matching posts or a source block cannot establish that an issue is absent. "
                "Verify benefit plan details with the employer."
            ),
        }

    def _search_topic(
        self, company: str, topic: str, url: str, limit: int
    ) -> dict[str, Any]:
        try:
            posts = self._blind.search_blind(company, topic, limit)
        except BlindPermissionRequired as exc:
            return {"status": "browser_only", "source_url": url, "posts": [], "note": str(exc)}
        except BlindError as exc:
            status = "blocked" if isinstance(exc, BlindBlocked) else "unavailable"
            logger.info("Blind culture topic %s %s: %s", topic, status, exc)
            return {"status": status, "source_url": url, "posts": [], "note": str(exc)}
        return {
            "status": "searched",
            "source_url": url,
            "posts": [post_to_dict(post) for post in posts],
        }
