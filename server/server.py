"""FastMCP server exposing public company research evidence."""

from __future__ import annotations

import asyncio
import threading
from typing import Any

from mcp.server.fastmcp import FastMCP

from client.browser_auth import browser_auth_scope

from job_insights import JobInsightsAPI
from job_insights.api import DEFAULT_POSTS_PER_AREA

SERVER_NAME = "job-insights"
DEFAULT_POST_LIMIT = 10

mcp = FastMCP(SERVER_NAME)
api = JobInsightsAPI()
_research_lock = threading.Lock()


def _browser_research(operation, cancelled, *args, **kwargs):
    # Keep synchronous Playwright on one worker thread; never read MCP stdin.
    # Serialize access to the shared source clients and local browser prompt.
    with _research_lock, browser_auth_scope(cancelled):
        if cancelled.is_set():
            raise RuntimeError("MCP tool call cancelled.")
        return operation(*args, **kwargs)


async def _research(operation, *args, **kwargs):
    cancelled = threading.Event()
    try:
        return await asyncio.to_thread(_browser_research, operation, cancelled, *args, **kwargs)
    except asyncio.CancelledError:
        cancelled.set()
        raise


@mcp.tool()
async def get_company_topics(company: str) -> list[dict[str, str]]:
    """List the 10 known Blind topic page URLs for a company; makes no network request."""
    return await _research(api.get_company_topics, company)


@mcp.tool()
async def search_blind(
    company: str, topic: str, limit: int = DEFAULT_POST_LIMIT
) -> list[dict[str, Any]]:
    """Search one permitted Blind topic; local calls offer sign-in or public-only evidence first. Never calls Blind /search/."""
    return await _research(api.search_blind, company, topic, limit)


@mcp.tool()
async def search_reddit(
    query: str, limit: int = DEFAULT_POST_LIMIT, subreddit: str | None = None,
    sort: str = "relevance",
) -> dict[str, Any]:
    """Search Reddit public posts for job and company evidence via approved API access; otherwise return a manual search link."""
    return await _research(api.search_reddit, query, limit, subreddit, sort)


@mcp.tool()
async def read_blind_post(url: str) -> dict[str, str]:
    """Read one permitted Blind post and comments (about 6,000 chars); local calls offer sign-in or public-only first."""
    return await _research(api.read_blind_post, url)


@mcp.tool()
async def research_company(
    company: str,
    question: str,
    max_posts: int = DEFAULT_POST_LIMIT,
) -> dict[str, Any]:
    """Return topic-matched Blind evidence, not a verdict; local calls offer sign-in or public-only first."""
    return await _research(api.research_company, company, question, max_posts)


@mcp.tool()
async def deep_dive_company(
    company: str,
    areas: list[str] | None = None,
    max_posts_per_area: int = DEFAULT_POSTS_PER_AREA,
) -> dict[str, Any]:
    """Return permitted Blind evidence by checklist area (all 10 by default); local calls offer sign-in or public-only first."""
    return await _research(api.deep_dive_company, company, areas, max_posts_per_area)


@mcp.tool()
async def culture_reviews(
    company: str, max_posts_per_area: int = DEFAULT_POSTS_PER_AREA
) -> dict[str, Any]:
    """Find culture, work-life balance, benefits and red flags; local eligible sources offer sign-in or public-only first."""
    return await _research(api.culture_reviews, company, max_posts_per_area)


@mcp.tool()
async def visa_sponsorship(
    company: str, employer_profile_url: str | None = None
) -> dict[str, Any]:
    """Return H-1B/green-card filings; local MyVisaJobs access offers sign-in or public-only first. To select a candidate, pass its source URL."""
    return await _research(api.visa_sponsorship, company, employer_profile_url)


@mcp.tool()
async def green_card_sponsorship(
    company: str, employer_profile_url: str | None = None
) -> dict[str, Any]:
    """Return green-card labor certifications; local MyVisaJobs access offers sign-in or public-only first. Select a candidate by its source URL."""
    return await _research(api.green_card_sponsorship, company, employer_profile_url)


@mcp.tool()
async def layoff_history(company: str, warn_exact_employer: bool = False) -> dict[str, Any]:
    """Find WARN, SEC and permission-gated TrueUp layoff evidence; eligible local HTML sources offer sign-in or public-only first. Use exact WARN matching to select a published employer."""
    return await _research(api.layoff_history, company, warn_exact_employer=warn_exact_employer)


@mcp.tool()
async def company_profile(company: str, include_crunchbase: bool = False) -> dict[str, Any]:
    """Research company type with SEC EDGAR and opt-in Crunchbase API access."""
    return await _research(api.company_profile, company, include_crunchbase)


def main() -> None:
    """Run the public MCP stdio adapter."""
    mcp.run()


if __name__ == "__main__":
    main()
