"""FastMCP server exposing public company research evidence."""

from __future__ import annotations

import sys
from typing import Any

from mcp.server.fastmcp import FastMCP

from client.auth_sessions import AuthenticationBroker
from client.browser_auth import handoff_status

from job_insights import JobInsightsAPI
from job_insights.api import DEFAULT_POSTS_PER_AREA

SERVER_NAME = "job-insights"
DEFAULT_POST_LIMIT = 10

SERVER_INSTRUCTIONS = (
    "For job, startup or hiring-company discovery, call job_discovery_sources first. "
    "Consult its curated sources as leads, not as fetched evidence; verify active roles "
    "on official employer career pages and research sponsorship, culture and layoffs separately. "
    "Manual-only links are not permission to automate LinkedIn or its sign-in. "
    "For company/job research involving Blind, TrueUp or other registered HTML sources, use "
    "the job-insights research tools directly (search_blind, culture_reviews, research_company, "
    "deep_dive_company, read_blind_post, layoff_history, visa_sponsorship or green_card_sponsorship). "
    "Do not first ask the user to request sign-in or try the coding agent's separate browser tools. "
    "If native browser authentication is enabled, the MCP server itself automatically opens the "
    "local Chrome access-choice prompt after permission and robots checks and waits for the "
    "operator's sign-in/public-only decision. Let the tool call finish; do not start a second "
    "browser session. If access fails, report the exact source status and note; do not bypass "
    "permission or robots denials or claim the user signed in. "
    "For explicit pre-authentication, use the site-agnostic authenticate_source(provider, company) "
    "tool and pass its one-use auth_session_id to a matching research tool. authenticate_source() "
    "lists registered providers. This is optional; ordinary research still prompts automatically. "
    "Never put passwords, cookies, or arbitrary URLs into an authentication tool. "
    "Use check_browser_handoff to diagnose the MCP process; interactive=True opens an offline "
    "local Chrome test with no website access. For a company report, use the relevant evidence "
    "tools rather than only listing offline links. API and manual-only sources use their own access rules."
)
mcp = FastMCP(SERVER_NAME, instructions=SERVER_INSTRUCTIONS)
api = JobInsightsAPI()
_broker = AuthenticationBroker()


async def _research(operation, *args, auth_session_id: str | None = None, **kwargs):
    return await _broker.research(operation, *args, auth_session_id=auth_session_id, **kwargs)


@mcp.tool()
async def authenticate_source(provider: str | None = None, company: str | None = None) -> dict[str, Any]:
    """List supported providers or prepare human sign-in in local Chrome for one registered site. The returned auth_session_id is usable once by a matching research tool for five minutes. Choose sign-in, public-only, or cancel. No credentials or raw browsing data are returned."""
    return await _broker.authenticate(provider, company)


@mcp.tool()
async def release_auth_session(auth_session_id: str) -> dict[str, str]:
    """Close an unused authentication session and discard its temporary browser context."""
    return await _broker.release(auth_session_id)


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
    company: str, topic: str, limit: int = DEFAULT_POST_LIMIT, auth_session_id: str | None = None,
) -> list[dict[str, Any]]:
    """Search one permitted Blind topic. Call this directly for Blind research: the native MCP server automatically opens its own local Chrome sign-in/public-only prompt after permission and robots checks. Wait for the tool; do not use an external browser tool. Optionally pass a one-use auth_session_id from authenticate_source. Never calls Blind /search/."""
    return await _research(api.search_blind, company, topic, limit, auth_session_id=auth_session_id)


@mcp.tool()
async def job_discovery_sources() -> dict[str, Any]:
    """List curated startup and hiring discovery sources (Venture With Grace, Harmonic and Grace Gong), exact links and evidence limitations. Call first for job discovery. Offline, manual review only; no job posts are fetched."""
    return api.job_discovery_sources()


@mcp.tool()
async def search_reddit(
    query: str, limit: int = DEFAULT_POST_LIMIT, subreddit: str | None = None,
    sort: str = "relevance",
) -> dict[str, Any]:
    """Search Reddit public posts for job and company evidence via approved API access; otherwise return a manual search link."""
    return await _research(api.search_reddit, query, limit, subreddit, sort)


@mcp.tool()
async def read_blind_post(url: str, auth_session_id: str | None = None) -> dict[str, str]:
    """Read one permitted Blind post and comments (about 6,000 chars); local calls offer sign-in or public-only first, or accept a prepared auth_session_id."""
    return await _research(api.read_blind_post, url, auth_session_id=auth_session_id)


@mcp.tool()
async def research_company(
    company: str,
    question: str,
    max_posts: int = DEFAULT_POST_LIMIT,
    auth_session_id: str | None = None,
) -> dict[str, Any]:
    """Return topic-matched Blind evidence, not a verdict; local calls offer sign-in or public-only first, or accept a prepared auth_session_id."""
    return await _research(api.research_company, company, question, max_posts, auth_session_id=auth_session_id)


@mcp.tool()
async def deep_dive_company(
    company: str,
    areas: list[str] | None = None,
    max_posts_per_area: int = DEFAULT_POSTS_PER_AREA,
    auth_session_id: str | None = None,
) -> dict[str, Any]:
    """Return permitted Blind evidence by checklist area (all 10 by default); local calls offer sign-in or public-only first, or accept a prepared auth_session_id."""
    return await _research(api.deep_dive_company, company, areas, max_posts_per_area, auth_session_id=auth_session_id)


@mcp.tool()
async def culture_reviews(
    company: str, max_posts_per_area: int = DEFAULT_POSTS_PER_AREA, auth_session_id: str | None = None,
) -> dict[str, Any]:
    """Find culture, work-life balance, benefits and red flags; local eligible sources offer sign-in or public-only first, or accept a prepared auth_session_id."""
    return await _research(api.culture_reviews, company, max_posts_per_area, auth_session_id=auth_session_id)


@mcp.tool()
async def visa_sponsorship(
    company: str, employer_profile_url: str | None = None, auth_session_id: str | None = None,
) -> dict[str, Any]:
    """Return H-1B/green-card filings; local MyVisaJobs access offers sign-in or public-only first, or accepts a prepared auth_session_id. To select a candidate, pass its source URL."""
    return await _research(api.visa_sponsorship, company, employer_profile_url, auth_session_id=auth_session_id)


@mcp.tool()
async def green_card_sponsorship(
    company: str, employer_profile_url: str | None = None, auth_session_id: str | None = None,
) -> dict[str, Any]:
    """Return green-card labor certifications; local MyVisaJobs access offers sign-in or public-only first, or accepts a prepared auth_session_id. Select a candidate by its source URL."""
    return await _research(api.green_card_sponsorship, company, employer_profile_url, auth_session_id=auth_session_id)


@mcp.tool()
async def layoff_history(company: str, warn_exact_employer: bool = False, auth_session_id: str | None = None) -> dict[str, Any]:
    """Find WARN, SEC and permission-gated TrueUp layoff evidence; eligible local HTML sources offer sign-in or public-only first, or accept a prepared auth_session_id. Use exact WARN matching to select a published employer."""
    return await _research(api.layoff_history, company, warn_exact_employer=warn_exact_employer, auth_session_id=auth_session_id)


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
    try:
        mcp.run()
    finally:
        _broker.close()


if __name__ == "__main__":
    main()
