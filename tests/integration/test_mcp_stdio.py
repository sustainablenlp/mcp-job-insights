"""Offline integration test for the public MCP stdio adapter."""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SERVER_PATH = REPOSITORY_ROOT / "server" / "server.py"
EXPECTED_TOOLS = {
    "authenticate_source",
    "release_auth_session",
    "check_browser_handoff",
    "company_profile",
    "culture_reviews",
    "deep_dive_company",
    "get_company_topics",
    "green_card_sponsorship",
    "layoff_history",
    "job_discovery_sources",
    "read_blind_post",
    "research_company",
    "search_blind",
    "search_reddit",
    "visa_sponsorship",
}


@pytest.mark.integration
def test_stdio_lists_tools_and_calls_local_topic_api() -> None:
    if image := os.getenv("JOB_INSIGHTS_TEST_IMAGE"):
        args = ["run", "--rm", "-i", "--network", "none", "--pull", "never"]
        if platform := os.getenv("JOB_INSIGHTS_TEST_PLATFORM"):
            args.extend(["--platform", platform])
        parameters = StdioServerParameters(
            command="docker",
            args=[*args, image],
        )
        asyncio.run(_check_stdio(parameters))
        return

    with tempfile.TemporaryDirectory(prefix="job-insights-cache-") as cache_dir:
        environment = os.environ.copy()
        environment["JOB_INSIGHTS_CACHE_DIR"] = cache_dir
        environment["JOB_INSIGHTS_BROWSER_AUTH"] = "0"
        environment["JOB_INSIGHTS_BLIND_PERMISSION"] = "0"
        environment["JOB_INSIGHTS_TRUEUP_PERMISSION"] = "0"
        environment["JOB_INSIGHTS_REDDIT_PERMISSION"] = "0"
        environment.pop("JOB_INSIGHTS_SEC_CONTACT_EMAIL", None)
        parameters = StdioServerParameters(
            command=sys.executable,
            args=[str(SERVER_PATH)],
            env=environment,
        )
        asyncio.run(_check_stdio(parameters))


async def _check_stdio(parameters: StdioServerParameters) -> None:
    async with stdio_client(parameters) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            initialized = await session.initialize()
            assert "use the job-insights research tools directly" in initialized.instructions
            assert "separate browser" in initialized.instructions
            assert "call job_discovery_sources first" in initialized.instructions
            discovery = await session.call_tool("job_discovery_sources", {})
            assert not discovery.isError
            assert {row["id"] for row in discovery.structuredContent["sources"]} == {
                "venture_with_grace", "harmonic", "grace_gong",
            }
            assert all(row["status"] == "browser_only" for row in discovery.structuredContent["sources"])
            diagnostic = await session.call_tool("check_browser_handoff", {})
            assert not diagnostic.isError
            assert diagnostic.structuredContent["enabled"] is False
            assert diagnostic.structuredContent["status"] == "disabled"
            assert diagnostic.structuredContent["provider_requests"] == 0
            providers = await session.call_tool("authenticate_source", {})
            assert not providers.isError
            assert providers.structuredContent["status"] == "providers"
            assert {p["provider"] for p in providers.structuredContent["providers"]} == {
                "blind", "trueup", "myvisajobs", "indiana_warn",
            }
            disabled = await session.call_tool("authenticate_source", {"provider": "blind", "company": "Tekion"})
            assert not disabled.isError
            assert disabled.structuredContent["status"] == "unavailable"
            assert "auth_session_id" not in disabled.structuredContent
            invalid_provider = await session.call_tool("authenticate_source", {"provider": "https://example.com"})
            assert invalid_provider.isError
            invalid_session = await session.call_tool(
                "search_blind", {"company": "Tekion", "topic": "culture", "auth_session_id": "invalid"}
            )
            assert invalid_session.isError
            assert "expired" in invalid_session.content[0].text
            released = await session.call_tool("release_auth_session", {"auth_session_id": "invalid"})
            assert not released.isError
            assert released.structuredContent["status"] == "not_found"
            tools = await session.list_tools()
            assert {tool.name for tool in tools.tools} == EXPECTED_TOOLS
            for tool in tools.tools:
                if tool.name == "layoff_history":
                    assert tool.inputSchema["properties"]["warn_exact_employer"]["default"] is False
                if tool.name in {"visa_sponsorship", "green_card_sponsorship"}:
                    assert "employer_profile_url" in tool.inputSchema["properties"]
                    assert "employer_profile_url" not in tool.inputSchema["required"]
            result = await session.call_tool(
                "get_company_topics", {"company": "Tekion"}
            )
            assert not result.isError
            topics = result.structuredContent["result"]
            assert len(topics) == 10
            profile = await session.call_tool("company_profile", {"company": "Tekion"})
            assert not profile.isError
            assert profile.structuredContent["company_type"] == "unknown"
            assert {source["source"]: source["status"] for source in profile.structuredContent["sources"]} == {
                "SEC EDGAR": "unavailable",
                "Crunchbase": "disabled",
            }
            for tool, arguments in (
                ("search_blind", {"company": "Tekion", "topic": "culture"}),
                ("read_blind_post", {"url": "https://www.teamblind.com/post/example"}),
                ("research_company", {"company": "Tekion", "question": "What is the culture like?"}),
                ("deep_dive_company", {"company": "Tekion", "areas": ["culture"]}),
            ):
                denied = await session.call_tool(tool, arguments)
                assert denied.isError, tool
                assert "Teamblind permission" in denied.content[0].text, tool
            invalid = await session.call_tool("layoff_history", {"company": " "})
            assert invalid.isError
            assert "company must not be empty" in invalid.content[0].text
            invalid = await session.call_tool("green_card_sponsorship", {"company": " "})
            assert invalid.isError
            assert "company must not be empty" in invalid.content[0].text
            invalid = await session.call_tool("culture_reviews", {"company": " "})
            assert invalid.isError
            assert "company must not be empty" in invalid.content[0].text
            reddit = await session.call_tool("search_reddit", {"query": "Tekion culture", "subreddit": "cscareerquestions"})
            assert not reddit.isError
            assert reddit.structuredContent["status"] == "browser_only"
            assert reddit.structuredContent["posts"] == []
            assert "reddit.com/r/cscareerquestions/search" in reddit.structuredContent["browser_fallback_url"]
            invalid = await session.call_tool("search_reddit", {"query": " "})
            assert invalid.isError
            assert "query must contain" in invalid.content[0].text
            reviews = await session.call_tool("culture_reviews", {"company": "Tekion"})
            assert not reviews.isError
            assert reviews.structuredContent["areas"]["culture"]["status"] == "browser_only"
            assert any(
                source["source"] == "Glassdoor" and source["status"] == "browser_only"
                for source in reviews.structuredContent["sources"]
            )
