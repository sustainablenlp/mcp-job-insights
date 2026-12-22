"""FastMCP server exposing public company research evidence."""

from __future__ import annotations

import asyncio
import logging
import sys
import threading
from typing import Any

from mcp.server.fastmcp import FastMCP

from client.browser_auth import browser_auth_scope, handoff_status

from job_insights import JobInsightsAPI
from job_insights.api import DEFAULT_POSTS_PER_AREA

SERVER_NAME = "job-insights"
DEFAULT_POST_LIMIT = 10

SERVER_INSTRUCTIONS = (
    "For company/job research involving Blind, TrueUp or other registered HTML sources, use "
    "the job-insights research tools directly (search_blind, culture_reviews, research_company, "
    "deep_dive_company, read_blind_post, layoff_history, visa_sponsorship or green_card_sponsorship). "
    "Do not first ask the user to request sign-in or try the coding agent's separate browser tools. "
    "If native browser authentication is enabled, the MCP server itself automatically opens the "
    "local Chrome access-choice prompt after permission and robots checks and waits for the "
    "operator's sign-in/public-only decision. Let the tool call finish; do not start a second "
    "browser session. If access fails, report the exact source status and note; do not bypass "
    "permission or robots denials or claim the user signed in. "
    "Use check_browser_handoff to diagnose the MCP process; interactive=True opens an offline "
    "local Chrome test with no website access. For a company report, use the relevant evidence "
    "tools rather than only listing offline links. API and manual-only sources use their own access rules."
)
mcp = FastMCP(SERVER_NAME, instructions=SERVER_INSTRUCTIONS)
api = JobInsightsAPI()
logger = logging.getLogger(__name__)
_research_lock = threading.Lock()


def _browser_research(operation, cancelled, *args, **kwargs):
    # Keep synchronous Playwright on one worker thread; never read MCP stdin.
    # Serialize access to the shared source clients and local browser prompt.
    with _research_lock, browser_auth_scope(cancelled):
        logger.info("Job Insights MCP tool: %s (local browser handoff enabled: %s)",
                    operation.__name__, handoff_status()["enabled"])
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
async def check_browser_handoff(interactive: bool = False) -> dict[str, object]:
    """Diagnose the job-insights MCP server (not the agent browser). If interactive, wait for human confirmation in an offline local Chrome window without visiting a provider or granting permission."""
    if interactive:
        return await _research(handoff_status, interactive=True)
    return handoff_status()


@mcp.tool()
async def get_company_topics(company: str) -> list[dict[str, str]]:
    """List the 10 known Blind topic page URLs for a company; makes no network request."""
    return await _research(api.get_company_topics, company)


@mcp.tool()
async def search_blind(
    company: str, topic: str, limit: int = DEFAULT_POST_LIMIT
) -> list[dict[str, Any]]:
    """Search one permitted Blind topic. Call this directly for Blind research: the native MCP server automatically opens its own local Chrome sign-in/public-only prompt after permission and robots checks. Wait for the tool; do not use a separate browser tool. Never calls Blind /search/."""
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
    if sys.stdin.isatty():
        raise SystemExit(
            "Job Insights is an MCP stdio server; do not type into it. "
            "Configure your MCP client to launch make run. "
            "To test the local Chrome prompt manually, run make check-browser-handoff."
        )
    mcp.run()


if __name__ == "__main__":
    main()
