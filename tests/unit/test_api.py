"""Offline tests for the reusable library API."""

from __future__ import annotations

import pytest

from client.blind_client import BlindBlocked, BlindPost, BlindUnavailable, TOPIC_SLUGS
from job_insights import JobInsightsAPI
from client.myvisajobs_client import LIMITATION_NOTE, SPONSORSHIP_NOTE


class FakeBlindClient:
    """Small in-memory source client so API tests never access the network."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, int, str]] = []

    def get_company_topics(self, company: str) -> list[dict[str, str]]:
        return [
            {"topic": topic, "url": f"https://blind.invalid/{company}/{topic}"}
            for topic in TOPIC_SLUGS
        ]

    def search_blind(
        self, company: str, topic: str, limit: int = 10, query: str = ""
    ) -> list[BlindPost]:
        self.calls.append((company, topic, limit, query))
        if topic in {"culture", "work-life-balance"}:
            return [BlindPost("Tekion work culture", "https://blind.invalid/post/1", "culture and wlb", score=2)]
        return []

    def read_blind_post(self, url: str) -> dict[str, str]:
        return {"url": url, "title": "Example", "text": "post and comments"}


class FakeVisaClient:
    """In-memory MyVisaJobs source for offline API tests."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def visa_sponsorship(self, company: str) -> dict:
        self.calls.append(company)
        return {
            "company": company,
            "employers": [],
            "source_url": "https://www.myvisajobs.com/employers/search.aspx",
            "browser_fallback_url": "https://www.myvisajobs.com/employers/search.aspx",
            "evidence_note": SPONSORSHIP_NOTE,
            "l1_o1": {"available": False, "note": LIMITATION_NOTE},
        }


@pytest.mark.unit
def test_culture_reviews_keeps_partial_evidence_and_reports_manual_sources(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JOB_INSIGHTS_BLIND_PERMISSION", "1")
    class PartlyBlockedBlind(FakeBlindClient):
        def search_blind(self, company, topic, limit=10, query=""):
            if topic == "benefits":
                raise BlindBlocked("robots disallows benefits")
            return super().search_blind(company, topic, limit, query)

    api = JobInsightsAPI(PartlyBlockedBlind())
    result = api.culture_reviews("  Tekion  ", max_posts_per_area=2)

    assert result["company"] == "Tekion"
    areas = result["areas"]
    assert set(areas) == {"culture", "work-life-balance", "benefits", "red-flags"}
    assert areas["culture"]["posts"][0]["url"] == "https://blind.invalid/post/1"
    assert areas["benefits"]["status"] == "blocked"
    assert "robots disallows" in areas["benefits"]["note"]
    assert areas["red-flags"]["status"] == "searched"
    assert areas["red-flags"]["posts"] == []
    assert {row["source"]: row["status"] for row in result["sources"]} == {
        "Blind": "partial",
        "Glassdoor": "browser_only",
        "Fishbowl": "browser_only",
        "Comparably": "browser_only",
        "Indeed": "browser_only",
        "Reddit": "browser_only",
    }
    with pytest.raises(ValueError, match="company must not be empty"):
        api.culture_reviews(" ")
    with pytest.raises(ValueError, match="max_posts_per_area"):
        api.culture_reviews("Tekion", max_posts_per_area=0)


@pytest.mark.unit
def test_culture_reviews_uses_browser_sources_without_blind_permission(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("JOB_INSIGHTS_BLIND_PERMISSION", raising=False)
    blind = FakeBlindClient()
    result = JobInsightsAPI(blind).culture_reviews("Tekion")

    assert blind.calls == []
    assert all(area["status"] == "browser_only" for area in result["areas"].values())
    assert all(not area["posts"] for area in result["areas"].values())
    assert result["areas"]["culture"]["source_url"] == "https://blind.invalid/Tekion/culture"
    assert all(source["browser_fallback_url"].startswith("https://") for source in result["sources"])


@pytest.mark.unit
def test_culture_reviews_reports_unavailable_if_every_automated_lookup_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JOB_INSIGHTS_BLIND_PERMISSION", "1")

    class FailingBlind(FakeBlindClient):
        def search_blind(self, company, topic, limit=10, query=""):
            if topic == "benefits":
                raise BlindBlocked("robots disallows benefits")
            raise BlindUnavailable("request unavailable")

    result = JobInsightsAPI(FailingBlind()).culture_reviews("Tekion")

    assert result["sources"][0]["status"] == "unavailable"
    assert {area["status"] for area in result["areas"].values()} == {"blocked", "unavailable"}


@pytest.mark.unit
def test_library_api_returns_company_topics_without_mcp() -> None:
    api = JobInsightsAPI(FakeBlindClient())

    topics = api.get_company_topics("Tekion")

    assert len(topics) == 10
    assert topics[0]["topic"] == "immigration-sponsorship"


@pytest.mark.unit
def test_search_and_read_methods_delegate_to_the_source_client() -> None:
    client = FakeBlindClient()
    api = JobInsightsAPI(client)

    posts = api.search_blind("Tekion", "culture", limit=3)
    post = api.read_blind_post("https://blind.invalid/post/1")

    assert posts[0]["url"] == "https://blind.invalid/post/1"
    assert client.calls == [("Tekion", "culture", 3, "")]
    assert post["text"] == "post and comments"


@pytest.mark.unit
def test_research_company_deduplicates_posts_across_topics() -> None:
    client = FakeBlindClient()
    api = JobInsightsAPI(client)

    result = api.research_company("Tekion", "culture and work-life balance")

    assert result["topics_searched"] == ["culture", "work-life-balance"]
    assert len(result["posts"]) == 1
    assert result["posts"][0]["url"] == "https://blind.invalid/post/1"
    assert result["posts"][0]["score"] > 2
    assert len(client.calls) == 2


@pytest.mark.unit
def test_deep_dive_preserves_empty_areas_as_empty_evidence() -> None:
    api = JobInsightsAPI(FakeBlindClient())

    result = api.deep_dive_company(
        "Tekion", areas=["immigration-sponsorship", "culture"]
    )

    assert result["areas"]["immigration-sponsorship"] == []
    assert len(result["areas"]["culture"]) == 1
    assert "not that the company has no such policy" in result["evidence_note"]


@pytest.mark.unit
def test_research_rejects_empty_question() -> None:
    api = JobInsightsAPI(FakeBlindClient())

    with pytest.raises(ValueError, match="question must not be empty"):
        api.research_company("Tekion", " ")


@pytest.mark.unit
def test_visa_sponsorship_delegates_and_rejects_empty_company() -> None:
    source = FakeVisaClient()
    api = JobInsightsAPI(FakeBlindClient(), source)

    result = api.visa_sponsorship("  Acme Corp  ")

    assert source.calls == ["Acme Corp"]
    assert result["company"] == "Acme Corp"
    assert result["l1_o1"]["available"] is False
    with pytest.raises(ValueError, match="company must not be empty"):
        api.visa_sponsorship("  ")


@pytest.mark.unit
def test_sponsorship_tools_select_the_exact_entity_and_preserve_filing_scope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = FakeVisaClient()
    original_lookup = source.visa_sponsorship

    def lookup(company: str) -> dict:
        return {**original_lookup(company), "employers": [
            {
                "employer": name,
                "source_url": url,
                "h1b_lca": {"total_filed": h1b},
                "green_card_lc": {"total_filed": green_card},
            }
            for name, url, h1b, green_card in [
                ("Acme, Inc.", "https://example.test/inc", 12, 4),
                ("Acme Labs LLC", "https://example.test/labs", 40, 25),
            ]
        ]}

    monkeypatch.setattr(source, "visa_sponsorship", lookup)
    api = JobInsightsAPI(FakeBlindClient(), source)

    combined = api.visa_sponsorship(" Acme Inc ")
    green_card = api.green_card_sponsorship("Acme Inc")
    ambiguous = api.green_card_sponsorship("Acme")

    assert combined["status"] == green_card["status"] == "matched"
    assert len(combined["employers"]) == 1
    assert combined["employers"][0]["h1b_lca"] == {"total_filed": 12}
    assert green_card["employers"] == [{
        "employer": "Acme, Inc.",
        "source_url": "https://example.test/inc",
        "green_card_lc": {"total_filed": 4},
        "filing_period": None,
    }]
    assert "l1_o1" not in green_card
    assert ambiguous["status"] == "needs_employer_selection"
    assert ambiguous["employers"] == []
    assert ambiguous["employer_candidates"] == [
        {"employer": "Acme, Inc.", "source_url": "https://example.test/inc"},
        {"employer": "Acme Labs LLC", "source_url": "https://example.test/labs"},
    ]

    def same_name_lookup(company: str) -> dict:
        result = lookup(company)
        result["employers"][1]["employer"] = "Acme Inc"
        return result

    monkeypatch.setattr(source, "visa_sponsorship", same_name_lookup)
    selected = api.green_card_sponsorship(
        "Acme Inc", employer_profile_url="https://example.test/labs"
    )
    assert selected["employers"][0]["green_card_lc"] == {"total_filed": 25}
    combined = api.visa_sponsorship(
        "Acme Inc", employer_profile_url="https://example.test/labs"
    )
    assert combined["employers"][0]["h1b_lca"] == {"total_filed": 40}
    with pytest.raises(ValueError, match="candidate"):
        api.green_card_sponsorship("Acme Inc", employer_profile_url="https://example.test/other")
