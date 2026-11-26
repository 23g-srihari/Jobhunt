"""Search profile contract and service tests."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from jobhunt_api.api.app import create_app
from jobhunt_api.modules.collection.contracts import (
    SearchKeywords,
    SearchProfile,
    SearchProfileResponse,
    SearchProfileUpdate,
)
from jobhunt_api.modules.collection.profiles.service import SearchProfileService
from jobhunt_api.modules.collection.storage import JobHuntRepository, init_database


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

    result = service.update_profile(
        original.profile_id,
        SearchProfileUpdate(
            name="Backend Updated",
            keywords_list=(SearchKeywords(keywords="Python, Django"),),
            location="Hyderabad",
        ),
    )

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


def test_search_profile_sqlite_persistence_across_restarts(tmp_path: Path) -> None:
    db_file = tmp_path / "profiles.db"
    init_database(db_file)
    svc1 = SearchProfileService(db_path=db_file)

    created = svc1.create_profile(
        SearchProfile(
            name="Platform Engineer",
            keywords_list=(
                SearchKeywords(keywords="Go, Kubernetes"),
                SearchKeywords(keywords="Python, FastAPI"),
            ),
            location="Bengaluru",
        )
    )

    with pytest.raises(ValueError, match="already exists"):
        svc1.create_profile(
            SearchProfile(
                profile_id=created.profile_id,
                name="Duplicate",
                keywords_list=(SearchKeywords(keywords="Go"),),
                location="Bengaluru",
            )
        )

    # New service instance simulating process restart must load persisted profiles
    svc2 = SearchProfileService(db_path=db_file)
    fetched = svc2.get_profile(created.profile_id)
    assert fetched.name == "Platform Engineer"
    assert len(fetched.keywords_list) == 2

    svc2.update_profile(
        created.profile_id,
        SearchProfileUpdate(
            name="Staff Platform Engineer",
            keywords_list=(SearchKeywords(keywords="Go, Rust"),),
            location="Remote",
            active=False,
        ),
    )

    svc3 = SearchProfileService(db_path=db_file)
    assert svc3.list_profiles(active_only=True) == ()
    inactive_list = svc3.list_profiles(active_only=False)
    assert len(inactive_list) == 1
    assert inactive_list[0].name == "Staff Platform Engineer"
    assert inactive_list[0].location == "Remote"

    svc3.delete_profile(created.profile_id)
    with pytest.raises(KeyError):
        svc3.get_profile(created.profile_id)


def test_search_profiles_persist_across_fastapi_restarts(tmp_path: Path) -> None:
    db_file = tmp_path / "app_profiles.db"
    init_database(db_file)
    client1 = TestClient(create_app(repository=JobHuntRepository(db_file)))

    res = client1.post(
        "/api/search-profiles",
        json={
            "name": "Backend Engineer",
            "keywords_list": [{"keywords": "Python, FastAPI"}],
            "location": "Bengaluru",
        },
    )
    assert res.status_code == 201

    client2 = TestClient(create_app(repository=JobHuntRepository(db_file)))
    listed = client2.get("/api/search-profiles").json()
    assert len(listed) == 1
    assert listed[0]["name"] == "Backend Engineer"


def test_search_profiles_api_enforces_maximum_five_slots(tmp_path: Path) -> None:
    """POST /api/search-profiles allows up to 5 cards and rejects a 6th."""
    db_file = tmp_path / "cap_profiles.db"
    init_database(db_file)
    client = TestClient(create_app(repository=JobHuntRepository(db_file)))

    created_ids: list[str] = []
    for i in range(5):
        res = client.post(
            "/api/search-profiles",
            json={
                "name": f"Role {i + 1}",
                "keywords_list": [{"keywords": f"Python, Role{i + 1}"}],
                "location": "Bengaluru",
            },
        )
        assert res.status_code == 201
        created_ids.append(res.json()["profile_id"])

    sixth = client.post(
        "/api/search-profiles",
        json={
            "name": "Role 6",
            "keywords_list": [{"keywords": "Go, Cloud"}],
            "location": "Hyderabad",
        },
    )
    assert sixth.status_code == 400
    assert "Maximum 5" in sixth.json()["detail"]

    # Deleting one frees a slot for a new 5th card
    del_res = client.delete(f"/api/search-profiles/{created_ids[0]}")
    assert del_res.status_code == 204

    replacement = client.post(
        "/api/search-profiles",
        json={
            "name": "Replacement Role",
            "keywords_list": [{"keywords": "Rust, Systems"}],
            "location": "Pune",
        },
    )
    assert replacement.status_code == 201
