"""Read bounded Reddit post search results through explicitly approved API access."""

from __future__ import annotations

import json
import os
import re
from typing import Any
from urllib.parse import urlencode

from client.layoff_http import LayoffHTTP, SourceAccessError

PERMISSION_ENV = "JOB_INSIGHTS_REDDIT_PERMISSION"
TOKEN_ENV = "JOB_INSIGHTS_REDDIT_ACCESS_TOKEN"
USER_AGENT_ENV = "JOB_INSIGHTS_REDDIT_USER_AGENT"
API_ORIGIN = "https://oauth.reddit.com"
WEB_ORIGIN = "https://www.reddit.com"
_SORTS = {"relevance", "new", "top", "hot", "comments"}
_PERMALINK = re.compile(r"/r/([A-Za-z0-9_]{2,21})/comments/[A-Za-z0-9]+(?:/[A-Za-z0-9_-]+)?/?")
_NOTE = "Reddit discussions are self-selected anecdotes, not representative employer evidence."


class RedditClient:
    """Use the documented search endpoint for compatible, approved Data API access.

    A website login does not authorize automated collection. Without an
    authorized API token and honest client identifier, return a manual link.
    Requests never use the browser or cache Reddit response content.
    """

    def __init__(self, http: LayoffHTTP | None = None) -> None:
        self._http = http or LayoffHTTP()

    def search_reddit(
        self, query: str, limit: int = 10, subreddit: str | None = None, sort: str = "relevance",
    ) -> dict[str, Any]:
        query = query.strip()
        if not query or len(query) > 512:
            raise ValueError("query must contain 1 to 512 characters")
        if not 1 <= limit <= 25:
            raise ValueError("limit must be between 1 and 25")
        if sort not in _SORTS:
            raise ValueError("sort must be relevance, new, top, hot, or comments")
        if subreddit is not None and not re.fullmatch(r"[A-Za-z0-9_]{2,21}", subreddit):
            raise ValueError("subreddit must be a bare community name (e.g. cscareerquestions)")
        path = f"/r/{subreddit}/search" if subreddit else "/search"
        params = {"q": query, "sort": sort, "type": "link"}
        if subreddit:
            params["restrict_sr"] = "true"
        browser_url = f"{WEB_ORIGIN}{path}/?{urlencode(params)}"
        result: dict[str, Any] = {
            "source": "Reddit",
            "query": query,
            "subreddit": subreddit,
            "browser_fallback_url": browser_url,
            "posts": [],
            "coverage": "One page of public post search results; no comment search or complete history.",
            "evidence_note": _NOTE,
        }
        token = os.getenv(TOKEN_ENV, "").strip()
        agent = os.getenv(USER_AGENT_ENV, "").strip()
        if os.getenv(PERMISSION_ENV) != "1" or not token or not agent:
            return {
                **result, "status": "browser_only",
                "note": f"Approved compatible Reddit API access is required: {PERMISSION_ENV}=1, "
                        f"{TOKEN_ENV}, and {USER_AGENT_ENV}. Open the search link manually otherwise.",
            }
        # Prevent malformed header values and avoid logging credential contents.
        if not token.isascii() or any(c.isspace() or ord(c) < 33 or ord(c) == 127 for c in token):
            return {**result, "status": "unavailable", "note": "Invalid Reddit API token configuration."}
        if not agent.isascii() or any(ord(c) < 32 or ord(c) == 127 for c in agent):
            return {**result, "status": "unavailable", "note": "Invalid Reddit API User-Agent configuration."}
        api_url = f"{API_ORIGIN}{path}?{urlencode({**params, 'limit': limit, 'raw_json': 1})}"
        try:
            body = self._http.fetch(
                api_url, user_agent=agent,
                headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                cache_response=False,
            )
            posts = _parse_posts(body, limit, subreddit)
        except SourceAccessError as exc:
            return {**result, "status": "unavailable", "note": str(exc)}
        return {**result, "status": "searched", "posts": posts}


def _parse_posts(body: str, limit: int, subreddit: str | None) -> list[dict[str, Any]]:
    """Return only recognized public posts with canonical source URLs."""
    try:
        data = json.loads(body)
        if not isinstance(data, dict) or data.get("kind") != "Listing":
            raise ValueError
        children = data["data"]["children"]
        if not isinstance(children, list):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise SourceAccessError("Reddit returned an unrecognized search response.") from None

    posts = []
    seen = set()
    for row in children:
        if not isinstance(row, dict) or row.get("kind") != "t3" or not isinstance(row.get("data"), dict):
            raise SourceAccessError("Reddit returned an unrecognized post listing.")
        post = row["data"]
        community = post.get("subreddit")
        title = post.get("title")
        permalink = post.get("permalink")
        if not all(isinstance(value, str) and value for value in (community, title, permalink)):
            raise SourceAccessError("Reddit post response is missing source fields.")
        match = _PERMALINK.fullmatch(permalink)
        if match is None or match[1].casefold() != community.casefold():
            raise SourceAccessError("Reddit returned an invalid post permalink.")
        if (
            post.get("subreddit_type") != "public"
            or post.get("over_18") or post.get("quarantine")
            or (subreddit is not None and community.casefold() != subreddit.casefold())
        ):
            continue
        url = WEB_ORIGIN + permalink
        if url in seen:
            continue
        seen.add(url)
        excerpt = post.get("selftext")
        posts.append({
            "title": title[:512],
            "url": url,
            "subreddit": community,
            "excerpt": excerpt[:500] if isinstance(excerpt, str) else "",
        })
        if len(posts) >= limit:
            break
    return posts
