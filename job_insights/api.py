"""Application-level company research API, independent of MCP transports."""

from __future__ import annotations

from typing import Any, Protocol

from client.blind_client import BlindClient, BlindPost, post_to_dict, topics_for_question
from client.discovery_sources import job_discovery_sources
from client.myvisajobs_client import MyVisaJobsClient, MyVisaJobsSource
from client.reddit_client import RedditClient
from job_insights.company import CompanyResearch
from job_insights.culture import CultureResearch
from job_insights.layoffs import LayoffResearch
from job_insights.sponsorship import SponsorshipResearch

DEFAULT_POST_LIMIT = 10
DEFAULT_POSTS_PER_AREA = 5
MAX_POSTS_PER_AREA = 20


class BlindSource(Protocol):
    """Interface required by the library orchestration layer."""

    def get_company_topics(self, company: str) -> list[dict[str, str]]: ...

    def search_blind(
        self, company: str, topic: str, limit: int = DEFAULT_POST_LIMIT, query: str = ""
    ) -> list[BlindPost]: ...

    def read_blind_post(self, url: str) -> dict[str, str]: ...


class LayoffSource(Protocol):
    """Interface for dated layoff evidence and source coverage."""

    def layoff_history(self, company: str, *, warn_exact_employer: bool = False) -> dict[str, Any]: ...


class JobInsightsAPI:
    """Reusable company research operations for MCP and Python callers.

    The API owns orchestration and output shaping, while ``BlindClient`` owns
    HTTP, robots.txt, caching, and page parsing. Callers can inject a client
    implementation for tests or additional data sources without importing MCP.
    """

    def __init__(
        self,
        blind_client: BlindSource | None = None,
        visa_client: MyVisaJobsSource | None = None,
        layoff_source: LayoffSource | None = None,
        company_source: CompanyResearch | None = None,
        reddit_client: RedditClient | None = None,
    ) -> None:
        self._blind = blind_client or BlindClient()
        self._culture = CultureResearch(self._blind)
        self._sponsorship = SponsorshipResearch(visa_client or MyVisaJobsClient())
        self._layoffs = layoff_source or LayoffResearch()
        self._companies = company_source or CompanyResearch()
        self._reddit = reddit_client or RedditClient()

    def get_company_topics(self, company: str) -> list[dict[str, str]]:
        """List known topic URLs without making a network request."""
        return self._blind.get_company_topics(company)

    def search_blind(
        self, company: str, topic: str, limit: int = DEFAULT_POST_LIMIT
    ) -> list[dict[str, Any]]:
        """Return locally filtered, source-linked posts from one public topic page."""
        posts = self._blind.search_blind(company, topic, limit)
        return [post_to_dict(post) for post in posts]

    def job_discovery_sources(self) -> dict[str, Any]:
        """Return curated startup and hiring discovery references without fetching posts."""
        return job_discovery_sources()

    def search_reddit(
        self, query: str, limit: int = DEFAULT_POST_LIMIT, subreddit: str | None = None,
        sort: str = "relevance",
    ) -> dict[str, Any]:
        """Search Reddit posts using approved API access, or return a manual search link."""
        return self._reddit.search_reddit(query, limit, subreddit, sort)

    def read_blind_post(self, url: str) -> dict[str, str]:
        """Return one public post and available comments, capped by the client."""
        return self._blind.read_blind_post(url)

    def visa_sponsorship(
        self, company: str, employer_profile_url: str | None = None
    ) -> dict[str, Any]:
        """Return public H-1B and green-card filing evidence for an employer."""
        return self._sponsorship.visa_sponsorship(company, employer_profile_url)

    def green_card_sponsorship(
        self, company: str, employer_profile_url: str | None = None
    ) -> dict[str, Any]:
        """Return public employer labor certification evidence."""
        return self._sponsorship.green_card_sponsorship(company, employer_profile_url)

    def layoff_history(self, company: str, *, warn_exact_employer: bool = False) -> dict[str, Any]:
        """Return dated layoff evidence, provenance, and coverage for an employer."""
        if not company.strip():
            raise ValueError("company must not be empty")
        if warn_exact_employer:
            return self._layoffs.layoff_history(company.strip(), warn_exact_employer=True)
        return self._layoffs.layoff_history(company.strip())

    def company_profile(self, company: str, include_crunchbase: bool = False) -> dict[str, Any]:
        """Return company type evidence from EDGAR and optionally Crunchbase."""
        company = company.strip()
        if not company:
            raise ValueError("company must not be empty")
        return self._companies.company_profile(company, include_crunchbase=include_crunchbase)

    def culture_reviews(
        self, company: str, max_posts_per_area: int = DEFAULT_POSTS_PER_AREA
    ) -> dict[str, Any]:
        """Return culture evidence, access statuses, and manual review sources."""
        company = company.strip()
        if not company:
            raise ValueError("company must not be empty")
        _validate_posts_per_area(max_posts_per_area)
        return self._culture.culture_reviews(company, max_posts_per_area)

    def research_company(
        self,
        company: str,
        question: str,
        max_posts: int = DEFAULT_POST_LIMIT,
    ) -> dict[str, Any]:
        """Return ranked evidence for a question; synthesis remains with the caller."""
        if not question.strip():
            raise ValueError("question must not be empty")
        if not 1 <= max_posts <= MAX_POSTS_PER_AREA:
            raise ValueError(f"max_posts must be between 1 and {MAX_POSTS_PER_AREA}")
        topics = topics_for_question(question)
        results: list[dict[str, Any]] = []
        seen_urls: set[str] = set()
        for topic in topics:
            posts = self._blind.search_blind(company, topic, max_posts, query=question)
            for result in self._rank_posts(posts, question, max_posts):
                url = str(result["url"])
                if url not in seen_urls:
                    seen_urls.add(url)
                    results.append(result)
        results.sort(key=lambda row: int(row["score"]), reverse=True)
        return {
            "company": company,
            "question": question,
            "topics_searched": topics,
            "posts": results[:max_posts],
            "evidence_note": (
                "Blind posts are anonymous and self-selected; these results are leads, "
                "not a representative survey or a factual verdict. Cite the linked threads."
            ),
        }

    def deep_dive_company(
        self,
        company: str,
        areas: list[str] | None = None,
        max_posts_per_area: int = DEFAULT_POSTS_PER_AREA,
    ) -> dict[str, Any]:
        """Return public Blind evidence grouped by requested checklist areas."""
        _validate_posts_per_area(max_posts_per_area)
        available = self._blind.get_company_topics(company)
        topic_names = [item["topic"] for item in available]
        selected = topic_names if areas is None else areas
        unknown = sorted(set(selected) - set(topic_names))
        if unknown:
            raise ValueError(
                f"Unknown areas: {', '.join(unknown)}. Choose from: {', '.join(topic_names)}"
            )
        results = {}
        for topic in selected:
            posts = self._blind.search_blind(company, topic, max_posts_per_area)
            results[topic] = [post_to_dict(post) for post in posts]
        return {
            "company": company,
            "areas": results,
            "evidence_note": (
                "Blind posts are anonymous and self-selected. Empty areas mean no matching "
                "public posts were found on that topic page, not that the company has no such policy."
            ),
        }

    @staticmethod
    def _rank_posts(
        posts: list[BlindPost], question: str, limit: int
    ) -> list[dict[str, object]]:
        """Rank evidence for a question while preserving source URLs."""
        words = [
            word for word in question.lower().replace("?", " ").split()
            if len(word) > 2
        ]
        ranked = []
        for post in posts:
            data = post_to_dict(post)
            text = f"{post.title} {post.text}".lower()
            data["score"] = post.score + sum(text.count(word) for word in set(words))
            ranked.append(data)
        return sorted(ranked, key=lambda row: int(row["score"]), reverse=True)[:limit]


def _validate_posts_per_area(limit: int) -> None:
    if not 1 <= limit <= MAX_POSTS_PER_AREA:
        raise ValueError(f"max_posts_per_area must be between 1 and {MAX_POSTS_PER_AREA}")
