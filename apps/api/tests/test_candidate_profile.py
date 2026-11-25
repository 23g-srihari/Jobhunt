"""Tests for candidate profile domain, persistence, and REST endpoints."""

from pathlib import Path

from fastapi.testclient import TestClient

from jobhunt_api.api.app import create_app
from jobhunt_api.modules.candidate import (
    CandidateProfile,
    CandidateProfileService,
    CandidateProfileUpdate,
    EducationItem,
    ExperienceItem,
)
from jobhunt_api.modules.collection.storage.database import init_database


def test_service_returns_empty_profile_on_fresh_database(tmp_path: Path) -> None:
    """Service returns an empty default profile if table is uninitialized."""
    db_file = tmp_path / "test.db"
    init_database(db_file)
    service = CandidateProfileService(db_file)

    profile = service.get_profile()
    assert isinstance(profile, CandidateProfile)
    assert profile.full_name == ""
    assert profile.email == ""
    assert profile.experiences == []
    assert profile.education == []


def test_service_saves_and_retrieves_profile(tmp_path: Path) -> None:
    """Service successfully persists all fields and parses JSON lists."""
    db_file = tmp_path / "test.db"
    init_database(db_file)
    service = CandidateProfileService(db_file)

    payload = CandidateProfileUpdate(
        full_name="Alex Mercer",
        headline="Senior Backend Engineer",
        email="alex@example.com",
        phone="+1 555-0199",
        location="Remote, US",
        avatar_url="https://example.com/avatar.jpg",
        linkedin_url="https://linkedin.com/in/alex",
        github_url="https://github.com/alex",
        portfolio_url="https://alex.dev",
        leetcode_url="https://leetcode.com/alex",
        experiences=[
            ExperienceItem(
                id="exp-1",
                title="Lead Architect",
                company="Nexus",
                location="Remote",
                start_date="2022-01",
                end_date=None,
                is_current=True,
                description="Designed distributed scrapers.",
            )
        ],
        education=[
            EducationItem(
                id="edu-1",
                institution="MIT",
                degree="B.S.",
                field="Computer Science",
                graduation_date="2020",
                gpa="3.9",
            )
        ],
    )

    saved = service.save_profile(payload)
    assert saved.full_name == "Alex Mercer"
    assert saved.created_at is not None
    assert saved.updated_at is not None

    loaded = service.get_profile()
    assert loaded.full_name == "Alex Mercer"
    assert loaded.headline == "Senior Backend Engineer"
    assert len(loaded.experiences) == 1
    assert loaded.experiences[0].title == "Lead Architect"
    assert len(loaded.education) == 1
    assert loaded.education[0].institution == "MIT"


def test_endpoint_get_and_put_candidate_profile(tmp_path: Path) -> None:
    """Endpoints permit retrieval of default and idempotent update."""
    db_file = tmp_path / "api_test.db"
    init_database(db_file)
    service = CandidateProfileService(db_file)
    app = create_app(candidate_service=service)
    client = TestClient(app)

    # 1. Fetch initial default
    res = client.get("/api/candidate-profile")
    assert res.status_code == 200
    data = res.json()
    assert data["full_name"] == ""
    assert data["experiences"] == []

    # 2. Update profile
    update_payload = {
        "full_name": "Jordan Lee",
        "headline": "Systems Developer",
        "email": "jordan@example.com",
        "phone": "+44 20 7946 0991",
        "location": "London, UK",
        "avatar_url": "",
        "linkedin_url": "",
        "github_url": "",
        "portfolio_url": "",
        "leetcode_url": "",
        "experiences": [
            {
                "id": "e-1",
                "title": "Software Engineer",
                "company": "Apex",
                "location": "London",
                "start_date": "2021-03",
                "end_date": "2023-08",
                "is_current": False,
                "description": "Backend services",
            }
        ],
        "education": [],
    }

    put_res = client.put("/api/candidate-profile", json=update_payload)
    assert put_res.status_code == 200
    saved_data = put_res.json()
    assert saved_data["full_name"] == "Jordan Lee"
    assert len(saved_data["experiences"]) == 1

    # 3. Verify subsequent GET
    get_res = client.get("/api/candidate-profile")
    assert get_res.status_code == 200
    fetched = get_res.json()
    assert fetched["full_name"] == "Jordan Lee"
    assert fetched["experiences"][0]["company"] == "Apex"
