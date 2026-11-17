"""Exhaustive automated tests for the local markdown resume manager and storage."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jobhunt_api.api.app import create_app
from jobhunt_api.modules.collection.storage import init_database
from jobhunt_api.modules.resumes import (
    ResumeStorageManager,
    ResumeUploadRequest,
)


@pytest.fixture
def test_env(tmp_path: Path) -> tuple[Path, Path, ResumeStorageManager]:
    db_path = tmp_path / "jobhunt.db"
    resumes_dir = tmp_path / "resumes"
    init_database(db_path)
    mgr = ResumeStorageManager(db_path=db_path, storage_dir=resumes_dir)
    return db_path, resumes_dir, mgr


@pytest.fixture
def client(test_env: tuple[Path, Path, ResumeStorageManager]) -> TestClient:
    _, _, mgr = test_env
    app = create_app(resume_manager=mgr)
    return TestClient(app)


def test_resume_contracts_validation() -> None:
    """Pydantic validation enforces length, experience range, and non-empty text."""
    with pytest.raises(ValueError):
        ResumeUploadRequest(
            custom_name="   ",
            years_of_experience=5.0,
            raw_markdown="# Senior Java Dev",
        )

    with pytest.raises(ValueError):
        ResumeUploadRequest(
            custom_name="Java Dev",
            years_of_experience=-1.0,
            raw_markdown="# Valid content here",
        )

    with pytest.raises(ValueError):
        ResumeUploadRequest(
            custom_name="Java Dev",
            years_of_experience=55.0,
            raw_markdown="# Valid content here",
        )

    with pytest.raises(ValueError):
        ResumeUploadRequest(
            custom_name="Java Dev",
            years_of_experience=5.0,
            raw_markdown="tiny",
        )

    valid = ResumeUploadRequest(
        custom_name="  Senior Java Fullstack  ",
        years_of_experience=7.5,
        raw_markdown="# Experience\n- 8+ years with Spring Boot and AWS.",
    )
    assert valid.custom_name == "Senior Java Fullstack"
    assert valid.years_of_experience == 7.5
    assert "Spring Boot" in valid.raw_markdown


def test_save_and_retrieve_resume(
    test_env: tuple[Path, Path, ResumeStorageManager],
) -> None:
    """Saving writes to disk and database; retrieving returns full content."""
    _, resumes_dir, mgr = test_env

    detail = mgr.save_resume(
        slot=1,
        custom_name="Senior Java Fullstack",
        raw_markdown="# Skills\nJava, Spring Boot, Microservices",
        years_of_experience=6.5,
    )
    assert detail.slot == 1
    assert detail.custom_name == "Senior Java Fullstack"
    assert detail.years_of_experience == 6.5
    assert detail.file_name == "resume_1.md"
    assert detail.char_count > 20

    saved_file = resumes_dir / "resume_1.md"
    assert saved_file.exists()
    assert (
        saved_file.read_text(encoding="utf-8")
        == "# Skills\nJava, Spring Boot, Microservices"
    )

    retrieved = mgr.get_resume(1)
    assert retrieved is not None
    assert retrieved.custom_name == "Senior Java Fullstack"
    assert retrieved.years_of_experience == 6.5
    assert retrieved.raw_markdown == "# Skills\nJava, Spring Boot, Microservices"


def test_slot_and_experience_boundary_enforcement(
    test_env: tuple[Path, Path, ResumeStorageManager],
) -> None:
    """Slot values outside 1-4 and experience outside 0-50 raise ValueError."""
    _, _, mgr = test_env
    with pytest.raises(ValueError, match="Slot must be between 1 and 4"):
        mgr.save_resume(0, "Invalid Slot", "# Some text for test", 5.0)

    with pytest.raises(ValueError, match="Slot must be between 1 and 4"):
        mgr.save_resume(5, "Invalid Slot", "# Some text for test", 5.0)

    with pytest.raises(ValueError, match=r"between 0\.0 and 50\.0"):
        mgr.save_resume(1, "Negative Exp", "# Some text for test", -2.0)

    with pytest.raises(ValueError, match=r"between 0\.0 and 50\.0"):
        mgr.save_resume(1, "Huge Exp", "# Some text for test", 99.0)


def test_overwrite_existing_slot_preserves_created_at(
    test_env: tuple[Path, Path, ResumeStorageManager],
) -> None:
    """Overwriting updates content and updated_at while preserving created_at."""
    _, resumes_dir, mgr = test_env
    first = mgr.save_resume(2, "AI Engineer v1", "# Initial content", 2.0)
    created_at = first.created_at

    second = mgr.save_resume(2, "AI Lead v2", "# Completely updated resume", 3.5)
    assert second.slot == 2
    assert second.custom_name == "AI Lead v2"
    assert second.years_of_experience == 3.5
    assert second.created_at == created_at
    assert second.raw_markdown == "# Completely updated resume"

    assert (resumes_dir / "resume_2.md").read_text(
        encoding="utf-8"
    ) == "# Completely updated resume"


def test_delete_resume_removes_from_db_and_disk(
    test_env: tuple[Path, Path, ResumeStorageManager],
) -> None:
    """Deleting a resume slot unlinks the file and removes the DB row."""
    _, resumes_dir, mgr = test_env
    mgr.save_resume(3, "Platform Architect", "# Architect content here", 10.0)
    assert (resumes_dir / "resume_3.md").exists()
    assert mgr.get_resume(3) is not None

    deleted = mgr.delete_resume(3)
    assert deleted is True
    assert not (resumes_dir / "resume_3.md").exists()
    assert mgr.get_resume(3) is None
    assert mgr.delete_resume(3) is False


def test_has_any_resumes_readiness(
    test_env: tuple[Path, Path, ResumeStorageManager],
) -> None:
    """Readiness guard returns False when 0 resumes exist, True when >= 1."""
    _, _, mgr = test_env
    assert mgr.has_any_resumes() is False

    mgr.save_resume(4, "DevOps Engineer", "# Terraform & Kubernetes", 4.0)
    assert mgr.has_any_resumes() is True

    mgr.delete_resume(4)
    assert mgr.has_any_resumes() is False


def test_api_list_resumes_empty_and_populated(client: TestClient) -> None:
    """GET /api/resumes returns list and start readiness."""
    resp = client.get("/api/resumes")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_resumes"] == 0
    assert data["can_start_collection"] is False
    assert data["resumes"] == []

    # Upload via API JSON
    post_resp = client.post(
        "/api/resumes/1",
        json={
            "custom_name": "Fullstack Lead",
            "years_of_experience": 8.0,
            "raw_markdown": "# 10 years experience in React & Node.",
        },
    )
    assert post_resp.status_code == 200
    post_data = post_resp.json()
    assert post_data["slot"] == 1
    assert post_data["custom_name"] == "Fullstack Lead"
    assert post_data["years_of_experience"] == 8.0

    resp2 = client.get("/api/resumes")
    assert resp2.status_code == 200
    data2 = resp2.json()
    assert data2["total_resumes"] == 1
    assert data2["can_start_collection"] is True
    assert data2["resumes"][0]["years_of_experience"] == 8.0


def test_api_get_resume_detail_and_not_found(client: TestClient) -> None:
    """GET /api/resumes/{slot} returns 404 if missing, 422 if invalid slot."""
    assert client.get("/api/resumes/0").status_code == 422
    assert client.get("/api/resumes/5").status_code == 422
    assert client.get("/api/resumes/2").status_code == 404

    client.post(
        "/api/resumes/2",
        json={
            "custom_name": "Backend Python",
            "years_of_experience": 4.5,
            "raw_markdown": "# FastAPI & PostgreSQL",
        },
    )
    detail_resp = client.get("/api/resumes/2")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["custom_name"] == "Backend Python"
    assert detail_resp.json()["years_of_experience"] == 4.5


def test_api_delete_resume(client: TestClient) -> None:
    """DELETE /api/resumes/{slot} deletes resume or returns 404."""
    assert client.delete("/api/resumes/3").status_code == 404

    client.post(
        "/api/resumes/3",
        json={
            "custom_name": "Cloud Eng",
            "years_of_experience": 6.0,
            "raw_markdown": "# AWS Certified Solutions Architect",
        },
    )
    del_resp = client.delete("/api/resumes/3")
    assert del_resp.status_code == 204
    assert client.get("/api/resumes/3").status_code == 404


def test_api_upload_file_strictly_enforces_markdown(client: TestClient) -> None:
    """POST /api/resumes/{slot}/upload accepts .md files and rejects non-.md."""
    pdf_resp = client.post(
        "/api/resumes/1/upload",
        data={"custom_name": "My PDF Resume", "years_of_experience": "3.0"},
        files={"file": ("resume.pdf", b"%PDF-1.4 binary", "application/pdf")},
    )
    assert pdf_resp.status_code == 400
    assert "Strictly only Markdown (.md)" in pdf_resp.json()["detail"]

    md_content = b"# Experience\n- 8+ years Senior Fullstack Engineer in Java & React."
    valid_resp = client.post(
        "/api/resumes/1/upload",
        data={"custom_name": "Fullstack Java Lead", "years_of_experience": "8.0"},
        files={"file": ("my_resume.md", md_content, "text/markdown")},
    )
    assert valid_resp.status_code == 200
    data = valid_resp.json()
    assert data["slot"] == 1
    assert data["years_of_experience"] == 8.0

    get_resp = client.get("/api/resumes/1")
    assert get_resp.status_code == 200
    assert get_resp.json()["years_of_experience"] == 8.0


def test_api_upload_file_validations(client: TestClient) -> None:
    """POST /api/resumes/{slot}/upload enforces bounds and non-empty content."""
    blank_name = client.post(
        "/api/resumes/1/upload",
        data={"custom_name": "   ", "years_of_experience": "3.0"},
        files={"file": ("r.md", b"# 1234567890", "text/markdown")},
    )
    assert blank_name.status_code == 400

    neg_exp = client.post(
        "/api/resumes/1/upload",
        data={"custom_name": "Dev", "years_of_experience": "-2.0"},
        files={"file": ("r.md", b"# 1234567890", "text/markdown")},
    )
    assert neg_exp.status_code == 422
