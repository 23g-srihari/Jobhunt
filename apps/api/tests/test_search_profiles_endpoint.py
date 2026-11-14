"""FastAPI search profile endpoint tests — one fresh service per test."""

from http import HTTPStatus
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from jobhunt_api.api.app import create_app
from jobhunt_api.modules.collection.search_profile.service import SearchProfileService


@pytest.fixture
def client() -> TestClient:
    """Fresh app + fresh in-memory service per test; no shared state."""
    return TestClient(create_app(service=SearchProfileService()))


@pytest.fixture
def sample_profile() -> dict[str, object]:
    return {
        "name": "Backend Python Bengaluru",
        "keywords_list": [
            {"keywords": "Python, Backend"},
            {"keywords": "Django, FastAPI"},
        ],
        "location": "Bengaluru",
        "country_code": "india",
        "active": True,
    }


# ── Create ────────────────────────────────────────────────────────────────────


def test_create_returns_201_with_profile_id(
    client: TestClient, sample_profile: dict[str, object]
) -> None:
    response = client.post("/api/search-profiles", json=sample_profile)

    assert response.status_code == HTTPStatus.CREATED
    data = response.json()
    assert data["name"] == "Backend Python Bengaluru"
    assert data["location"] == "Bengaluru"
    assert data["country_code"] == "india"
    assert data["active"] is True
    assert data["profile_id"] is not None
    assert data["created_at"] is not None
    assert data["updated_at"] is not None
    assert len(data["keywords_list"]) == 2


def test_create_minimal_profile_uses_defaults(client: TestClient) -> None:
    response = client.post(
        "/api/search-profiles",
        json={
            "name": "Minimal",
            "keywords_list": [{"keywords": "Python"}],
            "location": "Bengaluru",
        },
    )

    assert response.status_code == HTTPStatus.CREATED
    data = response.json()
    assert data["active"] is True
    assert data["country_code"] == "india"


def test_create_inactive_profile(client: TestClient) -> None:
    response = client.post(
        "/api/search-profiles",
        json={
            "name": "Paused",
            "keywords_list": [{"keywords": "Python"}],
            "location": "Bengaluru",
            "active": False,
        },
    )

    assert response.status_code == HTTPStatus.CREATED
    assert response.json()["active"] is False


def test_create_rejects_empty_keywords_list(client: TestClient) -> None:
    response = client.post(
        "/api/search-profiles",
        json={"name": "Bad", "keywords_list": [], "location": "Bengaluru"},
    )

    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


def test_create_rejects_missing_name(client: TestClient) -> None:
    response = client.post(
        "/api/search-profiles",
        json={"keywords_list": [{"keywords": "Python"}], "location": "Bengaluru"},
    )

    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


def test_create_rejects_missing_location(client: TestClient) -> None:
    response = client.post(
        "/api/search-profiles",
        json={"name": "Test", "keywords_list": [{"keywords": "Python"}]},
    )

    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


def test_create_rejects_missing_keywords_list(client: TestClient) -> None:
    response = client.post(
        "/api/search-profiles",
        json={"name": "Test", "location": "Bengaluru"},
    )

    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


def test_create_rejects_whitespace_only_name(client: TestClient) -> None:
    response = client.post(
        "/api/search-profiles",
        json={
            "name": "   ",
            "keywords_list": [{"keywords": "Python"}],
            "location": "Bengaluru",
        },
    )

    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


def test_create_rejects_whitespace_only_keywords(client: TestClient) -> None:
    response = client.post(
        "/api/search-profiles",
        json={
            "name": "Test",
            "keywords_list": [{"keywords": "   "}],
            "location": "Bengaluru",
        },
    )

    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


def test_create_rejects_commas_only_keywords(client: TestClient) -> None:
    response = client.post(
        "/api/search-profiles",
        json={
            "name": "Test",
            "keywords_list": [{"keywords": ",,,"}],
            "location": "Bengaluru",
        },
    )

    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


def test_create_normalizes_keywords(client: TestClient) -> None:
    response = client.post(
        "/api/search-profiles",
        json={
            "name": "Test",
            "keywords_list": [{"keywords": "Python,  Backend,   Django"}],
            "location": "Bengaluru",
        },
    )

    assert response.status_code == HTTPStatus.CREATED
    assert response.json()["keywords_list"][0]["keywords"] == "Python, Backend, Django"


def test_create_normalizes_country_code(client: TestClient) -> None:
    response = client.post(
        "/api/search-profiles",
        json={
            "name": "Test",
            "keywords_list": [{"keywords": "Python"}],
            "location": "Bengaluru",
            "country_code": "  USA  ",
        },
    )

    assert response.status_code == HTTPStatus.CREATED
    assert response.json()["country_code"] == "usa"


# ── Get ───────────────────────────────────────────────────────────────────────


def test_get_returns_profile(
    client: TestClient, sample_profile: dict[str, object]
) -> None:
    created_id = client.post("/api/search-profiles", json=sample_profile).json()[
        "profile_id"
    ]

    response = client.get(f"/api/search-profiles/{created_id}")

    assert response.status_code == HTTPStatus.OK
    assert response.json()["profile_id"] == created_id
    assert response.json()["name"] == "Backend Python Bengaluru"


def test_get_nonexistent_returns_404(client: TestClient) -> None:
    response = client.get(f"/api/search-profiles/{uuid4()}")

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_get_invalid_uuid_returns_422(client: TestClient) -> None:
    response = client.get("/api/search-profiles/not-a-uuid")

    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


# ── List ──────────────────────────────────────────────────────────────────────


def test_list_empty_returns_empty_array(client: TestClient) -> None:
    response = client.get("/api/search-profiles")

    assert response.status_code == HTTPStatus.OK
    assert response.json() == []


def test_list_returns_created_profiles(
    client: TestClient, sample_profile: dict[str, object]
) -> None:
    client.post("/api/search-profiles", json=sample_profile)
    client.post("/api/search-profiles", json=sample_profile)

    response = client.get("/api/search-profiles?active_only=false")

    assert response.status_code == HTTPStatus.OK
    assert len(response.json()) == 2


def test_list_active_only_excludes_inactive(
    client: TestClient, sample_profile: dict[str, object]
) -> None:
    client.post("/api/search-profiles", json={**sample_profile, "active": True})
    client.post("/api/search-profiles", json={**sample_profile, "active": False})

    active = client.get("/api/search-profiles?active_only=true").json()
    all_profiles = client.get("/api/search-profiles?active_only=false").json()

    assert len(active) == 1
    assert len(all_profiles) == 2
    assert active[0]["active"] is True


def test_list_defaults_to_active_only(
    client: TestClient, sample_profile: dict[str, object]
) -> None:
    client.post("/api/search-profiles", json={**sample_profile, "active": False})

    response = client.get("/api/search-profiles")  # no param = active_only=true

    assert response.json() == []


# ── Update ────────────────────────────────────────────────────────────────────


def test_update_changes_name_and_location(
    client: TestClient, sample_profile: dict[str, object]
) -> None:
    created = client.post("/api/search-profiles", json=sample_profile).json()

    response = client.put(
        f"/api/search-profiles/{created['profile_id']}",
        json={
            **sample_profile,
            "profile_id": created["profile_id"],
            "created_at": created["created_at"],
            "name": "Updated",
            "location": "Hyderabad",
        },
    )

    assert response.status_code == HTTPStatus.OK
    assert response.json()["name"] == "Updated"
    assert response.json()["location"] == "Hyderabad"


def test_update_preserves_profile_id(
    client: TestClient, sample_profile: dict[str, object]
) -> None:
    created = client.post("/api/search-profiles", json=sample_profile).json()

    updated = client.put(
        f"/api/search-profiles/{created['profile_id']}",
        json={
            **sample_profile,
            "profile_id": created["profile_id"],
            "created_at": created["created_at"],
        },
    ).json()

    assert updated["profile_id"] == created["profile_id"]


def test_update_nonexistent_returns_404(
    client: TestClient, sample_profile: dict[str, object]
) -> None:
    response = client.put(f"/api/search-profiles/{uuid4()}", json=sample_profile)

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_update_mismatched_id_returns_400(
    client: TestClient, sample_profile: dict[str, object]
) -> None:
    created = client.post("/api/search-profiles", json=sample_profile).json()

    # Send a payload whose profile_id differs from the URL
    response = client.put(
        f"/api/search-profiles/{created['profile_id']}",
        json={
            **sample_profile,
            "profile_id": str(uuid4()),
            "created_at": created["created_at"],
        },
    )

    assert response.status_code == HTTPStatus.BAD_REQUEST


def test_update_invalid_uuid_returns_422(
    client: TestClient, sample_profile: dict[str, object]
) -> None:
    response = client.put("/api/search-profiles/not-a-uuid", json=sample_profile)

    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


# ── Delete ────────────────────────────────────────────────────────────────────


def test_delete_removes_profile(
    client: TestClient, sample_profile: dict[str, object]
) -> None:
    created_id = client.post("/api/search-profiles", json=sample_profile).json()[
        "profile_id"
    ]

    assert (
        client.delete(f"/api/search-profiles/{created_id}").status_code
        == HTTPStatus.NO_CONTENT
    )
    assert (
        client.get(f"/api/search-profiles/{created_id}").status_code
        == HTTPStatus.NOT_FOUND
    )


def test_delete_nonexistent_returns_404(client: TestClient) -> None:
    response = client.delete(f"/api/search-profiles/{uuid4()}")

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_delete_invalid_uuid_returns_422(client: TestClient) -> None:
    response = client.delete("/api/search-profiles/not-a-uuid")

    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
