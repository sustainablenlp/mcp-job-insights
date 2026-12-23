"""Browser destinations for culture sources that need permission for automation."""

from urllib.parse import urlencode

BROWSER_ONLY = "browser_only"
REDDIT_SEARCH_URL = "https://www.reddit.com/search/"
GLASSDOOR_ACCESS_NOTE = "Glassdoor's terms require express written permission for automated collection."

_BROWSER_SOURCES = (
    (
        "Glassdoor",
        "https://www.glassdoor.com/",
        "Employer reviews, category ratings, and benefits pages.",
        GLASSDOOR_ACCESS_NOTE,
    ),
    (
        "Fishbowl",
        "https://www.fishbowlapp.com/",
        "Professional community discussions about employers, jobs, and work culture.",
        GLASSDOOR_ACCESS_NOTE,
    ),
    (
        "Comparably",
        "https://www.comparably.com/",
        "Company culture ratings, employee feedback, and perks and benefits.",
        "Comparably's terms restrict scraping and automated use of its site.",
    ),
    (
        "Indeed",
        "https://www.indeed.com/companies/search",
        "Employer reviews and ratings for culture, work-life balance, and pay and benefits.",
        "Indeed limits automated access and data extraction. Use company search in your browser.",
    ),
)


def review_browser_sources(company: str) -> list[dict[str, str]]:
    """Return source links for manual review without sending network requests."""
    sources = [
        {
            "source": source,
            "status": BROWSER_ONLY,
            "browser_fallback_url": url,
            "coverage": coverage,
            "note": note,
        }
        for source, url, coverage, note in _BROWSER_SOURCES
    ]
    sources.append(
        {
            "source": "Reddit",
            "status": BROWSER_ONLY,
            "browser_fallback_url": f"{REDDIT_SEARCH_URL}?{urlencode({'q': company})}",
            "coverage": "Community posts and discussions about working at an employer.",
            "note": "Call search_reddit for approved compatible API access; otherwise search manually.",
        }
    )
    return sources
