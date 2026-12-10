"""Offline tests for public Blind topic-card parsing."""

from __future__ import annotations

import pytest

from client.blind_client import BlindClient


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
      <article><a href="/post/match"><h2>{matching_title}</h2></a>
        <p>Company culture discussion</p></article>
      <article><a href="/post/global"><h2>Global work culture</h2></a>
        <p>Unrelated recommendation</p></article>
    </body></html>
    """
    client = BlindClient(cache_dir=tmp_path / "cache")
    monkeypatch.setattr(client, "_get_allowed", lambda _url: html)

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
      <article><a href="/post/global"><h2>Global work culture</h2></a>
        <p>Unrelated recommendation</p></article>
    </body></html>
    """
    client = BlindClient(cache_dir=tmp_path / "cache")
    monkeypatch.setattr(client, "_get_allowed", lambda _url: html)

    posts = client.search_blind("A", "culture")

    assert posts == []
    client.close()
