"""Offline coverage for user-curated hiring references."""

import pytest

from client.discovery_sources import job_discovery_sources
from job_insights import JobInsightsAPI


@pytest.mark.unit
def test_curated_discovery_sources_are_manual_leads() -> None:
    result = job_discovery_sources()
    sources = result["sources"]
    assert [row["source"] for row in sources] == [
        "Venture With Grace", "Harmonic", "Grace Gong",
    ]
    assert [row["browser_fallback_url"] for row in sources] == [
        "https://www.linkedin.com/company/venturewithgrace/posts/",
        "https://www.linkedin.com/company/harmonicai/home/",
        "https://www.linkedin.com/in/gracegong/",
    ]
    assert len({row["id"] for row in sources}) == 3
    assert all(row["status"] == "browser_only" for row in sources)
    assert all(row["coverage"] and "does not fetch posts" in row["note"] for row in sources)
    assert sources[0]["source_group"] == sources[2]["source_group"]
    assert "not retrieved job listings" in result["evidence_note"]
    assert "I-485 Supplement J" in result["evidence_note"]


@pytest.mark.unit
def test_discovery_catalog_api_returns_fresh_sources() -> None:
    api = JobInsightsAPI()
    result = api.job_discovery_sources()
    assert result == job_discovery_sources()
    result["sources"][0]["source"] = "changed"
    result["sources"].pop()
    assert api.job_discovery_sources() == job_discovery_sources()
    assert len(api.job_discovery_sources()["sources"]) == 3
