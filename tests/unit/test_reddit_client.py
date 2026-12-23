"""Offline Reddit API search tests: no real credentials or provider requests."""

import httpx
import pytest

from client import browser_auth
from client.layoff_http import LayoffHTTP
from client.reddit_client import RedditClient, PERMISSION_ENV, TOKEN_ENV, USER_AGENT_ENV
from job_insights import JobInsightsAPI

pytestmark = pytest.mark.unit


def listing(*posts):
    return {"kind": "Listing", "data": {"children": [{"kind": "t3", "data": post} for post in posts]}}


def post(**updates):
    return {
        "title": "Working at Acme",
        "permalink": "/r/cscareerquestions/comments/abc123/working_at_acme/",
        "subreddit": "cscareerquestions",
        "subreddit_type": "public",
        "selftext": "Anecdotal experience at Acme.",
        **updates,
    }


@pytest.fixture
def approved(monkeypatch):
    monkeypatch.setenv(PERMISSION_ENV, "1")
    monkeypatch.setenv(TOKEN_ENV, "synthetic-token")
    monkeypatch.setenv(USER_AGENT_ENV, "desktop:example:0.1 (by /u/synthetic)")
    monkeypatch.setenv("JOB_INSIGHTS_BROWSER_AUTH", "1")
    monkeypatch.setattr("client.layoff_http.REQUEST_INTERVAL_SECONDS", 0)
    monkeypatch.setattr(browser_auth.BrowserHandoff, "offer_sign_in",
                        lambda *_: pytest.fail("Reddit API must not open a browser"))


@pytest.mark.parametrize("missing", [PERMISSION_ENV, TOKEN_ENV, USER_AGENT_ENV])
def test_missing_approval_or_credentials_returns_manual_link(approved, monkeypatch, missing):
    monkeypatch.delenv(missing)
    client = RedditClient(LayoffHTTP(transport=httpx.MockTransport(
        lambda _: pytest.fail("Unapproved Reddit request")
    )))
    with browser_auth.browser_auth_scope():
        result = client.search_reddit("Acme & work culture", subreddit="cscareerquestions")
    assert result["status"] == "browser_only"
    assert "q=Acme+%26+work+culture" in result["browser_fallback_url"]
    assert result["posts"] == []


def test_approved_search_is_bounded_source_linked_and_not_cached(approved):
    calls = []

    def reply(request):
        calls.append(request)
        assert request.url.host == "oauth.reddit.com"
        if request.url.path == "/robots.txt":
            assert "authorization" not in request.headers
            return httpx.Response(200, text="User-agent: *\nDisallow:")
        assert request.url.path == "/r/cscareerquestions/search"
        assert request.url.params["q"] == "Acme & culture"
        assert request.url.params["restrict_sr"] == "true"
        assert request.url.params["sort"] == "new"
        assert request.url.params["limit"] == "2"
        assert request.headers["authorization"] == "Bearer synthetic-token"
        assert request.headers["user-agent"] == "desktop:example:0.1 (by /u/synthetic)"
        return httpx.Response(200, json=listing(
            post(subreddit_type="private"),
            post(over_18=True),
            post(subreddit="other", permalink="/r/other/comments/xxx/other/"),
            post(selftext="a" * 800),
            post(),  # duplicate
            post(title="Second", permalink="/r/cscareerquestions/comments/def456/second/"),
        ))

    http = LayoffHTTP(transport=httpx.MockTransport(reply))
    api = JobInsightsAPI(reddit_client=RedditClient(http))
    with browser_auth.browser_auth_scope():
        for _ in range(2):
            result = api.search_reddit("Acme & culture", 2, "cscareerquestions", "new")
            assert result["status"] == "searched"
            assert [p["title"] for p in result["posts"]] == ["Working at Acme", "Second"]
            assert result["posts"][0]["url"] == "https://www.reddit.com/r/cscareerquestions/comments/abc123/working_at_acme/"
            assert len(result["posts"][0]["excerpt"]) == 500
            assert "synthetic-token" not in str(result)
    assert len(calls) == 3
    assert all(key[0].endswith("/robots.txt") for key in http._cache)


@pytest.mark.parametrize("body,status,expected", [
    (listing(), 200, "searched"),
    ({"data": {"children": []}}, 200, "unavailable"),
    (listing(post(permalink="https://evil.example/post")), 200, "unavailable"),
    (listing(post(permalink="/r/cscareerquestions/comments/abc/../../")), 200, "unavailable"),
    ({}, 401, "unavailable"),
    ({}, 403, "unavailable"),
    ({}, 429, "unavailable"),
    ({}, 503, "unavailable"),
])
def test_empty_and_failed_responses_are_distinct(approved, body, status, expected):
    def reply(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow:")
        return httpx.Response(status, json=body)
    with browser_auth.browser_auth_scope():
        result = RedditClient(LayoffHTTP(transport=httpx.MockTransport(reply))).search_reddit("Acme")
    assert result["status"] == expected
    assert result["posts"] == []
    assert "synthetic-token" not in str(result)


def test_robots_denial_stops_before_authorized_search(approved):
    def reply(request):
        assert request.url.path == "/robots.txt"
        assert "authorization" not in request.headers
        return httpx.Response(200, text="User-agent: *\nDisallow: /search")
    result = RedditClient(LayoffHTTP(transport=httpx.MockTransport(reply))).search_reddit("Acme")
    assert result["status"] == "unavailable"
    assert "robots.txt disallows" in result["note"]


@pytest.mark.parametrize("kwargs", [
    {"query": " "}, {"query": "a" * 513}, {"limit": 0}, {"limit": 26},
    {"subreddit": "../account"}, {"subreddit": "r/jobs"}, {"sort": "unknown"},
])
def test_search_arguments_validated_before_network(approved, kwargs):
    client = RedditClient(LayoffHTTP(transport=httpx.MockTransport(
        lambda _: pytest.fail("Invalid search reached network")
    )))
    with pytest.raises(ValueError):
        client.search_reddit(**({"query": "Acme"} | kwargs))
