"""Offline tests for public Blind topic-card parsing."""

from __future__ import annotations

import pytest

from client.blind_client import (
    BASE_URL,
    BlindBlocked,
    BlindClient,
    BlindPermissionRequired,
    BlindUnavailable,
)
from job_insights import JobInsightsAPI


@pytest.mark.unit
def test_blind_permission_required_before_reading_robots_or_cached_content(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("JOB_INSIGHTS_BLIND_PERMISSION", raising=False)
    monkeypatch.setenv("JOB_INSIGHTS_CULTURE_BLIND_PERMISSION", "1")
    client = BlindClient(cache_dir=tmp_path)

    def unexpected_access(_url: str) -> str:
        pytest.fail("A denied Blind lookup tried to read cached or network content")

    monkeypatch.setattr(client, "_request", unexpected_access)
    try:
        assert len(client.get_company_topics("Tekion")) == 10
        with pytest.raises(BlindPermissionRequired, match="Teamblind permission"):
            client.search_blind("Tekion", "culture")
        with pytest.raises(BlindPermissionRequired, match="Teamblind permission"):
            client.read_blind_post("https://www.teamblind.com/post/example")
    finally:
        client.close()


@pytest.mark.unit
@pytest.mark.parametrize(
    "company,matching_title",
    [
        ("HP", "HP work culture"),
        ("3M", "3M work culture"),
        ("AT&T", "AT&T work culture"),
    ],
)
def test_topic_search_keeps_short_company_names_and_excludes_global_cards(
    company: str,
    matching_title: str,
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    html = f"""
    <html><body>
      <h1>{company} Culture Discussions</h1>
      <article><a href="/post/match"><h2>{matching_title}</h2></a>
        <p>Company culture discussion</p></article>
      <article><a href="/post/global"><h2>Global work culture</h2></a>
        <p>Unrelated recommendation</p></article>
    </body></html>
    """
    client = BlindClient(cache_dir=tmp_path / "cache")
    monkeypatch.setenv("JOB_INSIGHTS_BLIND_PERMISSION", "1")
    client._write_cache(f"{BASE_URL}/robots.txt", "User-agent: *\nDisallow:")
    client._write_cache(client.topic_url(company, "culture"), html)

    posts = client.search_blind(company, "culture")

    assert [post.title for post in posts] == [matching_title]
    client.close()


@pytest.mark.unit
def test_topic_search_fails_closed_when_company_name_has_no_matchable_tokens(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    html = """
    <html><body>
      <h1>A Culture Discussions</h1>
      <article><a href="/post/global"><h2>Global work culture</h2></a>
        <p>Unrelated recommendation</p></article>
    </body></html>
    """
    client = BlindClient(cache_dir=tmp_path / "cache")
    monkeypatch.setattr(client, "_get_allowed", lambda _url: html)

    posts = client.search_blind("A", "culture")

    assert posts == []
    client.close()


@pytest.mark.unit
@pytest.mark.parametrize(("html", "error", "status"), [
    ("<title>Sign in to continue</title>", BlindBlocked, "blocked"),
    ("<h1>Service temporarily unavailable</h1>", BlindUnavailable, "unavailable"),
    ("<h1>Acme Culture Discussions</h1><p>Loading</p>", BlindUnavailable, "unavailable"),
])
def test_culture_reviews_does_not_report_a_non_topic_response_as_searched(
    tmp_path, monkeypatch: pytest.MonkeyPatch, html: str,
    error: type[RuntimeError], status: str,
) -> None:
    client = BlindClient(cache_dir=tmp_path)
    monkeypatch.setenv("JOB_INSIGHTS_BLIND_PERMISSION", "1")
    monkeypatch.setattr(client, "_get_allowed", lambda _url: html)
    try:
        with pytest.raises(error):
            client.search_blind("Acme", "culture")
        area = JobInsightsAPI(blind_client=client).culture_reviews("Acme")["areas"]["culture"]
        assert area["status"] == status
        assert area["posts"] == []
    finally:
        client.close()


@pytest.mark.unit
def test_topic_search_accepts_an_explicit_empty_topic(
    tmp_path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = BlindClient(cache_dir=tmp_path)
    monkeypatch.setattr(
        client, "_get_allowed",
        lambda _url: "<h1>Acme Culture Discussions</h1><p>No posts yet.</p>",
    )
    try:
        assert client.search_blind("Acme", "culture") == []
    finally:
        client.close()


@pytest.mark.unit
def test_topic_search_accepts_the_rendered_empty_tekion_topic(
    tmp_path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Minimal structure from the cached public topic: title, canonical company
    # posts URL, and topic tabs were present even though no cards were rendered.
    html = """
    <title>Tekion Corp Immigration Sponsorship Discussions - Blind</title>
    <link rel="canonical" href="https://www.teamblind.com/company/Tekion-Corp/posts"/>
    <div>
      <h1>Tekion Corp Immigration Sponsorship Discussions</h1>
      <div><a href="/company/Tekion-Corp/posts/tekion-corp-culture">Culture</a></div>
    </div>
    """
    client = BlindClient(cache_dir=tmp_path)
    monkeypatch.setattr(client, "_get_allowed", lambda _url: html)
    try:
        assert client.search_blind("Tekion Corp", "immigration-sponsorship") == []
    finally:
        client.close()
