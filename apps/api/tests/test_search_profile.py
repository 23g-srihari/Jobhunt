"""Search profile contract and service tests."""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from jobhunt_api.modules.collection.contracts import (
    SearchKeywords,
    SearchProfile,
    SearchProfileResponse,
)
from jobhunt_api.modules.collection.search_profile.service import SearchProfileService


def test_search_keywords_normalizes_comma_separated_terms() -> None:
    keywords = SearchKeywords(keywords="Python,  Backend , Django")

    assert keywords.keywords == "Python, Backend, Django"


def test_search_keywords_removes_empty_terms() -> None:
    keywords = SearchKeywords(keywords="Python, , Backend,  ")

    assert keywords.keywords == "Python, Backend"


def test_search_keywords_rejects_whitespace_only() -> None:
    with pytest.raises(ValidationError):
        SearchKeywords(keywords="   ")


def test_search_profile_generates_unique_profile_id() -> None:
    profile1 = SearchProfile(
        name="Backend",
        keywords_list=(SearchKeywords(keywords="Python, Backend"),),
        location="Bengaluru",
    )
    profile2 = SearchProfile(
        name="Backend",
        keywords_list=(SearchKeywords(keywords="Python, Backend"),),
        location="Bengaluru",
    )

    assert profile1.profile_id != profile2.profile_id


def test_search_profile_defaults_to_active_and_india() -> None:
    profile = SearchProfile(
        name="Backend",
        keywords_list=(SearchKeywords(keywords="Python"),),
        location="Bengaluru",
    )

    assert profile.active is True
    assert profile.country_code == "india"


def test_search_profile_timestamps_are_utc() -> None:
    profile = SearchProfile(
        name="Backend",
        keywords_list=(SearchKeywords(keywords="Python"),),
        location="Bengaluru",
        created_at=datetime(2026, 11, 13, 18, 0, tzinfo=UTC),
    )

    assert profile.created_at.tzinfo == UTC


def test_search_profile_rejects_naive_timestamps() -> None:
    with pytest.raises(ValidationError):
        SearchProfile(
            name="Backend",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
            created_at=datetime(2026, 11, 13, 18, 0),
        )


def test_search_profile_requires_at_least_one_keyword_group() -> None:
    with pytest.raises(ValidationError):
        SearchProfile(
            name="Backend",
            keywords_list=(),
            location="Bengaluru",
        )


def test_search_profile_service_creates_and_retrieves_profiles() -> None:
    service = SearchProfileService()
    profile = SearchProfile(
        name="Backend Python",
        keywords_list=(SearchKeywords(keywords="Python, Backend"),),
        location="Bengaluru",
    )

    created = service.create_profile(profile)

    assert created.profile_id == profile.profile_id
    assert created.name == "Backend Python"
    retrieved = service.get_profile(profile.profile_id)
    assert retrieved.profile_id == created.profile_id


def test_search_profile_service_rejects_duplicate_profile_id() -> None:
    service = SearchProfileService()
    profile = SearchProfile(
        name="Backend",
        keywords_list=(SearchKeywords(keywords="Python"),),
        location="Bengaluru",
    )
    service.create_profile(profile)

    with pytest.raises(ValueError, match="already exists"):
        service.create_profile(profile)


def test_search_profile_service_lists_all_profiles() -> None:
    service = SearchProfileService()
    profile1 = SearchProfile(
        name="Backend",
        keywords_list=(SearchKeywords(keywords="Python"),),
        location="Bengaluru",
    )
    profile2 = SearchProfile(
        name="Frontend",
        keywords_list=(SearchKeywords(keywords="React"),),
        location="Bengaluru",
    )

    service.create_profile(profile1)
    service.create_profile(profile2)
    profiles = service.list_profiles(active_only=False)

    assert len(profiles) == 2


def test_search_profile_service_filters_inactive_profiles() -> None:
    service = SearchProfileService()
    active = SearchProfile(
        name="Active",
        keywords_list=(SearchKeywords(keywords="Python"),),
        location="Bengaluru",
        active=True,
    )
    inactive = SearchProfile(
        name="Inactive",
        keywords_list=(SearchKeywords(keywords="Python"),),
        location="Bengaluru",
        active=False,
    )

    service.create_profile(active)
    service.create_profile(inactive)
    active_profiles = service.list_profiles(active_only=True)

    assert len(active_profiles) == 1
    assert active_profiles[0].name == "Active"


def test_search_profile_service_updates_profile() -> None:
    service = SearchProfileService()
    original = SearchProfile(
        name="Backend",
        keywords_list=(SearchKeywords(keywords="Python"),),
        location="Bengaluru",
    )
    service.create_profile(original)

    updated = SearchProfile(
        profile_id=original.profile_id,
        name="Backend Updated",
        keywords_list=(SearchKeywords(keywords="Python, Django"),),
        location="Hyderabad",
        created_at=original.created_at,
    )
    result = service.update_profile(original.profile_id, updated)

    assert result.name == "Backend Updated"
    assert result.location == "Hyderabad"


def test_search_profile_service_deletes_profile() -> None:
    service = SearchProfileService()
    profile = SearchProfile(
        name="Backend",
        keywords_list=(SearchKeywords(keywords="Python"),),
        location="Bengaluru",
    )
    service.create_profile(profile)

    service.delete_profile(profile.profile_id)

    with pytest.raises(KeyError):
        service.get_profile(profile.profile_id)


def test_search_profile_service_converts_to_response() -> None:
    profile = SearchProfile(
        name="Backend",
        keywords_list=(SearchKeywords(keywords="Python, Django"),),
        location="Bengaluru",
    )

    response = SearchProfileService._to_response(profile)

    assert isinstance(response, SearchProfileResponse)
    assert response.profile_id == profile.profile_id
    assert response.name == profile.name
    assert response.location == profile.location


def test_search_profile_with_multiple_keyword_groups() -> None:
    profile = SearchProfile(
        name="Complex Search",
        keywords_list=(
            SearchKeywords(keywords="Python, Backend"),
            SearchKeywords(keywords="Django, FastAPI"),
            SearchKeywords(keywords="AWS, Docker"),
        ),
        location="Bengaluru",
    )

    assert len(profile.keywords_list) == 3
    assert profile.keywords_list[0].keywords == "Python, Backend"
    assert profile.keywords_list[1].keywords == "Django, FastAPI"
    assert profile.keywords_list[2].keywords == "AWS, Docker"
