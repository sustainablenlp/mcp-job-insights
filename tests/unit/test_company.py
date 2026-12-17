"""Offline checks for company profile orchestration and opt-in credentials."""

import pytest

import job_insights.company as company_module
from job_insights import JobInsightsAPI


@pytest.mark.unit
def test_company_profile_requires_crunchbase_opt_in_even_when_key_is_configured(monkeypatch):
    monkeypatch.delenv("JOB_INSIGHTS_SEC_CONTACT_EMAIL", raising=False)
    monkeypatch.setenv("JOB_INSIGHTS_CRUNCHBASE_API_KEY", "fixture-api-key")
    calls = []

    def lookup(company, api_key, http):
        calls.append((company, api_key))
        return {
            "company_type": "private", "company": company,
            "source_url": "https://www.crunchbase.com/organization/acme",
        }

    monkeypatch.setattr(company_module, "crunchbase_company_profile", lookup)
    api = JobInsightsAPI()
    assert api.company_profile("Acme")["company_type"] == "unknown"
    assert calls == []
    profile = api.company_profile(" Acme ", include_crunchbase=True)
    assert profile["company_type"] == "private"
    assert profile["profiles"][0]["source"] == "Crunchbase"
    assert calls == [("Acme", "fixture-api-key")]
    assert "fixture-api-key" not in str(profile)


@pytest.mark.unit
def test_company_profile_does_not_mix_a_ticker_with_an_unrelated_company_name(monkeypatch):
    monkeypatch.setenv("JOB_INSIGHTS_SEC_CONTACT_EMAIL", "operator@example.test")
    monkeypatch.setenv("JOB_INSIGHTS_CRUNCHBASE_API_KEY", "fixture-api-key")
    monkeypatch.setattr(
        company_module, "edgar_company_profile",
        lambda company, fetch: {"company": "Different Issuer Inc.", "company_type": "unknown"},
    )
    monkeypatch.setattr(
        company_module, "crunchbase_company_profile",
        lambda company, key, http: {"company": "ABC", "company_type": "private"},
    )

    result = JobInsightsAPI().company_profile("ABC", include_crunchbase=True)

    assert result["company_type"] == "unknown"
    assert result["identity_conflict"] is True
    assert [(row["source"], row["company_type"]) for row in result["profiles"]] == [
        ("SEC EDGAR", "unknown"), ("Crunchbase", "private"),
    ]
