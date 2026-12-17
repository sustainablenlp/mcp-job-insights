"""FastMCP server exposing public company research evidence."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from job_insights import JobInsightsAPI
from job_insights.api import DEFAULT_POSTS_PER_AREA

SERVER_NAME = "job-insights"
DEFAULT_POST_LIMIT = 10

mcp = FastMCP(SERVER_NAME)
api = JobInsightsAPI()


@mcp.tool()
def get_company_topics(company: str) -> list[dict[str, str]]:
    """List the 10 known Blind topic page URLs for a company; makes no network request."""
    return api.get_company_topics(company)


@mcp.tool()
def search_blind(
    company: str, topic: str, limit: int = DEFAULT_POST_LIMIT
) -> list[dict[str, Any]]:
    """Search one public topic page locally for one company; never calls Blind /search/."""
    return api.search_blind(company, topic, limit)


@mcp.tool()
def read_blind_post(url: str) -> dict[str, str]:
    """Read one public post and its available comments, capped at about 6,000 characters."""
    return api.read_blind_post(url)


@mcp.tool()
def research_company(
    company: str,
    question: str,
    max_posts: int = DEFAULT_POST_LIMIT,
) -> dict[str, Any]:
    """Return topic-matched Blind evidence for a natural-language question, not a verdict."""
    return api.research_company(company, question, max_posts)


@mcp.tool()
def deep_dive_company(
    company: str,
    areas: list[str] | None = None,
    max_posts_per_area: int = DEFAULT_POSTS_PER_AREA,
) -> dict[str, Any]:
    """Return public Blind evidence grouped by requested checklist areas (all 10 by default)."""
    return api.deep_dive_company(company, areas, max_posts_per_area)


@mcp.tool()
def culture_reviews(
    company: str, max_posts_per_area: int = DEFAULT_POSTS_PER_AREA
) -> dict[str, Any]:
    """Find culture, work-life balance, benefits and red flags with source access status."""
    return api.culture_reviews(company, max_posts_per_area)


@mcp.tool()
def visa_sponsorship(
    company: str, employer_profile_url: str | None = None
) -> dict[str, Any]:
    """Return H-1B/green-card filings. To select a candidate, pass its source URL."""
    return api.visa_sponsorship(company, employer_profile_url)


@mcp.tool()
def green_card_sponsorship(
    company: str, employer_profile_url: str | None = None
) -> dict[str, Any]:
    """Return green-card labor certifications. Select a candidate by its source URL."""
    return api.green_card_sponsorship(company, employer_profile_url)


@mcp.tool()
def layoff_history(company: str, warn_exact_employer: bool = False) -> dict[str, Any]:
    """Find dated layoff evidence. Use exact WARN matching to select a published employer."""
    return api.layoff_history(company, warn_exact_employer=warn_exact_employer)


@mcp.tool()
def company_profile(company: str, include_crunchbase: bool = False) -> dict[str, Any]:
    """Research company type with SEC EDGAR and opt-in Crunchbase API access."""
    return api.company_profile(company, include_crunchbase)


def main() -> None:
    """Run the public MCP stdio adapter."""
    mcp.run()


if __name__ == "__main__":
    main()
