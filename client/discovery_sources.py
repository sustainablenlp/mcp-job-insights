"""Curated startup and hiring discovery references, not scraped evidence."""

from client.culture_sources import BROWSER_ONLY

_ACCESS_NOTE = (
    "Review the linked LinkedIn source manually or use an independently authorized "
    "search provider. This tool does not fetch posts, automate LinkedIn sign-in, "
    "or verify that a particular opening is current."
)

# Keep exact user-selected destinations; related publications may overlap.
_SOURCES = (
    (
        "venture_with_grace",
        "Venture With Grace",
        "https://www.linkedin.com/company/venturewithgrace/posts/",
        "publication",
        "Startup ecosystem news, hiring announcements and company leads.",
        "venture_with_grace",
    ),
    (
        "harmonic",
        "Harmonic",
        "https://www.linkedin.com/company/harmonicai/home/",
        "company",
        "Startup intelligence, emerging-company discovery and funding or growth leads.",
        "harmonic",
    ),
    (
        "grace_gong",
        "Grace Gong",
        "https://www.linkedin.com/in/gracegong/",
        "individual",
        "Founder, investor and startup-network updates that may surface hiring leads.",
        "venture_with_grace",
    ),
)


def job_discovery_sources() -> dict:
    """List user-curated discovery leads offline, with explicit access limitations."""
    return {
        "sources": [
            {
                "id": source_id,
                "source": name,
                "source_type": source_type,
                "source_group": group,
                "status": BROWSER_ONLY,
                "browser_fallback_url": url,
                "coverage": coverage,
                "note": _ACCESS_NOTE,
            }
            for source_id, name, url, source_type, coverage, group in _SOURCES
        ],
        "evidence_note": (
            "These are curated discovery leads, not retrieved job listings or verified "
            "employer evidence. Related sources can repeat the same announcement; "
            "deduplicate by company, role and original source before corroborating. "
            "Verify active openings, role location and compensation on employer career "
            "pages, and confirm H-1B transfer and I-485 Supplement J support with the "
            "employer. Use the sponsorship, culture and layoff tools for separate evidence; "
            "historical filings do not establish current sponsorship willingness."
        ),
    }
