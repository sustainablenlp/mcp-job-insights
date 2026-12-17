"""Exercise the real MCP stdio transport against public Blind company pages."""

from __future__ import annotations

import asyncio
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from client.blind_client import PERMISSION_MESSAGE, blind_requests_enabled

SERVER_PATH = os.path.join(os.path.dirname(__file__), "server", "server.py")
SERVER_PARAMETERS = StdioServerParameters(
    command=sys.executable,
    args=[SERVER_PATH],
    env=os.environ.copy(),
)
EXPECTED_TOOLS = {
    "company_profile",
    "culture_reviews",
    "search_blind",
    "get_company_topics",
    "read_blind_post",
    "research_company",
    "deep_dive_company",
    "layoff_history",
    "green_card_sponsorship",
}
SMOKE_COMPANY = "Tekion Corp"


async def main() -> None:
    """List tools and make representative live MCP calls over stdio."""
    async with stdio_client(SERVER_PARAMETERS) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            tools = await session.list_tools()
            tool_names = {tool.name for tool in tools.tools}
            missing_tools = EXPECTED_TOOLS - tool_names
            if missing_tools:
                raise RuntimeError(f"Server is missing tools: {sorted(missing_tools)}")
            print("Registered tools:", ", ".join(sorted(tool_names)))

            topics = await session.call_tool(
                "get_company_topics", {"company": SMOKE_COMPANY}
            )
            topic_data = _decode_result(topics)
            print("Topic pages:", len(topic_data))
            if not isinstance(topic_data, list) or len(topic_data) != 10:
                raise RuntimeError("Expected ten topic pages")

            research = await session.call_tool(
                "research_company",
                {"company": SMOKE_COMPANY, "question": "culture and work-life balance", "max_posts": 3},
            )
            research_data = _decode_result(research)
            print("Research result:", json.dumps(research_data, ensure_ascii=False))
            posts = research_data.get("posts", [])
            if posts:
                post = await session.call_tool("read_blind_post", {"url": posts[0]["url"]})
                post_data = _decode_result(post)
                print("Read post:", post_data.get("title", ""))
                post_text = post_data.get("text", "")
                if not post_text.strip():
                    raise RuntimeError("Post result did not include public post text")
                if len(post_text) > 6_000:
                    raise RuntimeError("Post result exceeded the 6,000-character cap")

            deep_dive = await session.call_tool(
                "deep_dive_company",
                {"company": SMOKE_COMPANY, "areas": ["culture", "work-life-balance", "immigration-sponsorship"], "max_posts_per_area": 2},
            )
            deep_dive_data = _decode_result(deep_dive)
            area_results = deep_dive_data.get("areas", {})
            if set(area_results) != {"culture", "work-life-balance", "immigration-sponsorship"}:
                raise RuntimeError("Deep dive did not return the requested areas")
            print("Deep dive areas:", json.dumps({key: len(value) for key, value in area_results.items()}))


def _decode_result(result: object):
    """Convert an MCP tool result's text content to a Python value."""
    if getattr(result, "isError", False):
        contents = getattr(result, "content", [])
        message = "\n".join(getattr(item, "text", "") for item in contents)
        raise RuntimeError(message or "MCP tool call failed")
    structured = getattr(result, "structuredContent", None)
    if structured is not None:
        if isinstance(structured, dict) and set(structured) == {"result"}:
            return structured["result"]
        if isinstance(structured, dict) and set(structured) == {"items"}:
            return structured["items"]
        return structured
    contents = getattr(result, "content", [])
    text = "\n".join(getattr(item, "text", "") for item in contents)
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        raise RuntimeError(f"Expected JSON-like MCP result, got: {text[:200]}") from None
    if isinstance(value, dict):
        return value
    return value


if __name__ == "__main__":
    if not blind_requests_enabled():
        raise SystemExit(PERMISSION_MESSAGE)
    asyncio.run(main())
