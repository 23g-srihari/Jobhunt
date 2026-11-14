"""Translate a search profile into concrete per-source job search requests."""

from ..contracts import JobSearchRequest
from ..contracts.search_profile import SearchKeywords, SearchProfile


def keywords_to_search_term(keywords: SearchKeywords) -> str:
    """Convert one comma-separated keyword group into a space-joined search term.

    "Python, Backend, Django" → "Python Backend Django"
    The job boards treat space-joined terms as AND logic.
    """
    return " ".join(
        term.strip() for term in keywords.keywords.split(",") if term.strip()
    )


def expand_profile_to_requests(
    profile: SearchProfile,
    *,
    hours_old: int,
    results_wanted: int = 20,
    fetch_descriptions: bool = False,
) -> tuple[JobSearchRequest, ...]:
    """Produce one JobSearchRequest per keyword group in the profile.

    A profile with 2 keyword groups produces 2 requests, each run against
    all three sources independently.
    """
    return tuple(
        JobSearchRequest(
            role=keywords_to_search_term(keyword_group),
            location=profile.location,
            hours_old=hours_old,
            results_wanted=results_wanted,
            fetch_descriptions=fetch_descriptions,
            country_code=profile.country_code,
        )
        for keyword_group in profile.keywords_list
    )
