"""Tests for AI Approved Jobs list, detail, applied, stage, and notes endpoints."""

from datetime import UTC, datetime
from http import HTTPStatus
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import HttpUrl

from jobhunt_api.api.app import create_app
from jobhunt_api.modules.collection.contracts import (
    DiscoveredJobPosting,
    JobSourceName,
    build_job_identifier,
)
from jobhunt_api.modules.collection.storage import (
    ApprovedJobRecord,
    JobHuntRepository,
    init_database,
)
from jobhunt_api.modules.matching import (
    JobMatchingBatchEngine,
    MatchingEngineConfig,
    MatchingSettingsManager,
)
from jobhunt_api.modules.resumes import ResumeStorageManager


@pytest.fixture
def test_env(tmp_path: Path) -> dict[str, Any]:
    db_path = tmp_path / "test_jobhunt.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    resumes_dir = tmp_path / "resumes"
    resumes_dir.mkdir(parents=True, exist_ok=True)
    resume_mgr = ResumeStorageManager(db_path=db_path, storage_dir=resumes_dir)
    settings_path = tmp_path / "matching_settings.json"
    settings_mgr = MatchingSettingsManager(settings_path=settings_path)
    engine = JobMatchingBatchEngine(
        repository=repo,
        resume_manager=resume_mgr,
        config=MatchingEngineConfig(settings_manager=settings_mgr),
    )
    app = create_app(
        repository=repo,
        resume_manager=resume_mgr,
        matching_settings_manager=settings_mgr,
        matching_batch_engine=engine,
    )
    client = TestClient(app)
    return {
        "client": client,
        "repo": repo,
    }


def _seed_job(
    repo: JobHuntRepository,
    raw_id: str,
    role: str = "Backend Engineer",
    company: str = "TechCorp",
) -> str:
    url = f"https://example.com/job/{raw_id}"
    jid = build_job_identifier(JobSourceName.LINKEDIN, url)
    job = DiscoveredJobPosting(
        job_id=jid,
        source=JobSourceName.LINKEDIN,
        role=role,
        company=company,
        location="Bengaluru, India",
        job_link=HttpUrl(url),
        description="Full description text for backend engineer role " * 2,
        collected_at=datetime.now(UTC),
    )
    repo.save_jobs([job])
    return jid


def test_approved_jobs_empty(test_env: dict[str, Any]) -> None:
    client: TestClient = test_env["client"]
    resp = client.get("/api/matching/approved-jobs")
    assert resp.status_code == HTTPStatus.OK
    data = resp.json()
    assert data["total_count"] == 0
    assert data["jobs"] == []


def test_approved_jobs_listing_and_filtering(test_env: dict[str, Any]) -> None:
    client: TestClient = test_env["client"]
    repo: JobHuntRepository = test_env["repo"]

    jid = _seed_job(repo, "301")
    record = ApprovedJobRecord(
        matched_slot=1,
        matched_name="Senior Backend",
        score=88,
        rationale="Strong fit for microservices",
        all_scores_json="[]",
        salary_estimate="₹25L - ₹35L CTC",
    )
    repo.save_ai_evaluation_result(jid, "APPROVED", approved_record=record)

    # 1. Fetch default
    r1 = client.get("/api/matching/approved-jobs?min_score=80")
    assert r1.status_code == HTTPStatus.OK
    assert r1.json()["total_count"] == 1
    job_item = r1.json()["jobs"][0]
    assert job_item["job_id"] == jid
    assert job_item["score"] == 88
    assert job_item["pipeline_stage"] == "TAILORED"
    assert job_item["is_applied"] is False

    # 2. Filter with min_score above 88 -> 0 jobs
    r2 = client.get("/api/matching/approved-jobs?min_score=90")
    assert r2.json()["total_count"] == 0

    # 3. Filter by slot match
    r3 = client.get("/api/matching/approved-jobs?matched_slot=1")
    assert r3.json()["total_count"] == 1
    r4 = client.get("/api/matching/approved-jobs?matched_slot=2")
    assert r4.json()["total_count"] == 0


def test_approved_job_detail_success(test_env: dict[str, Any]) -> None:
    client: TestClient = test_env["client"]
    repo: JobHuntRepository = test_env["repo"]

    jid = _seed_job(repo, "401")
    round_json = '[{"round_number": 1, "round_name": "Coding", "focus_areas": "Trees"}]'
    record = ApprovedJobRecord(
        matched_slot=1,
        matched_name="Senior Backend",
        score=92,
        rationale="Top match",
        experience_required_range="3-5 Years",
        top_matching_skills_json='["Python", "FastAPI"]',
        critical_gaps_json='["Kafka"]',
        salary_estimate="₹30L CTC",
        referral_message="Hi, love your engineering team.",
        interview_prep_topics_json='["System Design"]',
        interview_rounds_json=round_json,
        all_scores_json='[{"slot": 1, "score": 92}]',
    )
    repo.save_ai_evaluation_result(jid, "APPROVED", approved_record=record)

    resp = client.get(f"/api/matching/approved-jobs/{jid}")
    assert resp.status_code == HTTPStatus.OK
    data = resp.json()
    assert data["job_id"] == jid
    assert data["score"] == 92
    assert data["pipeline_stage"] == "TAILORED"
    assert data["source"] == "linkedin"
    assert "Full description text" in data["description"]
    assert data["top_matching_skills"] == ["Python", "FastAPI"]
    assert data["critical_gaps"] == ["Kafka"]
    assert len(data["interview_rounds"]) == 1
    assert data["interview_rounds"][0]["round_name"] == "Coding"


def test_approved_job_detail_not_found(test_env: dict[str, Any]) -> None:
    client: TestClient = test_env["client"]
    resp = client.get("/api/matching/approved-jobs/linkedin:nonexistent123")
    assert resp.status_code == HTTPStatus.NOT_FOUND


def test_approved_job_detail_corrupted_json_resilience(
    test_env: dict[str, Any],
) -> None:
    client: TestClient = test_env["client"]
    repo: JobHuntRepository = test_env["repo"]

    jid = _seed_job(repo, "402")
    record = ApprovedJobRecord(
        matched_slot=1,
        matched_name="Senior Backend",
        score=85,
        rationale="Good match",
        all_scores_json="NOT_VALID_JSON",
        top_matching_skills_json="{malformed",
        interview_rounds_json="[broken",
    )
    repo.save_ai_evaluation_result(jid, "APPROVED", approved_record=record)

    resp = client.get(f"/api/matching/approved-jobs/{jid}")
    assert resp.status_code == HTTPStatus.OK
    data = resp.json()
    assert data["job_id"] == jid
    assert data["all_scores"] == []
    assert data["top_matching_skills"] == []
    assert data["interview_rounds"] == []


def test_toggle_job_applied_status(test_env: dict[str, Any]) -> None:
    client: TestClient = test_env["client"]
    repo: JobHuntRepository = test_env["repo"]

    # 404 for unknown
    r_err = client.patch(
        "/api/matching/approved-jobs/linkedin:none123/applied",
        json={"is_applied": True},
    )
    assert r_err.status_code == HTTPStatus.NOT_FOUND

    # Seed and approve
    jid = _seed_job(repo, "501")
    record = ApprovedJobRecord(
        matched_slot=1,
        matched_name="Senior Backend",
        score=85,
        rationale="Good fit",
        all_scores_json="[]",
    )
    repo.save_ai_evaluation_result(jid, "APPROVED", approved_record=record)

    # Mark as applied
    r_apply = client.patch(
        f"/api/matching/approved-jobs/{jid}/applied",
        json={"is_applied": True},
    )
    assert r_apply.status_code == HTTPStatus.OK
    assert r_apply.json()["is_applied"] is True
    assert r_apply.json()["pipeline_stage"] == "APPLIED"
    assert r_apply.json()["applied_at"] is not None

    # Filter with is_applied=true
    r_list = client.get("/api/matching/approved-jobs?is_applied=true")
    assert r_list.json()["total_count"] == 1

    # Unmark
    r_unmark = client.patch(
        f"/api/matching/approved-jobs/{jid}/applied",
        json={"is_applied": False},
    )
    assert r_unmark.status_code == HTTPStatus.OK
    assert r_unmark.json()["is_applied"] is False
    assert r_unmark.json()["pipeline_stage"] == "TAILORED"
    assert r_unmark.json()["applied_at"] is None


def test_pipeline_stage_transitions_and_persistence(test_env: dict[str, Any]) -> None:
    client: TestClient = test_env["client"]
    repo: JobHuntRepository = test_env["repo"]

    jid = _seed_job(repo, "601")
    record = ApprovedJobRecord(
        matched_slot=1,
        matched_name="Senior Backend",
        score=90,
        rationale="Great fit",
        all_scores_json="[]",
    )
    repo.save_ai_evaluation_result(jid, "APPROVED", approved_record=record)

    # 404 on unknown job
    r_404 = client.patch(
        "/api/matching/approved-jobs/linkedin:missing/stage",
        json={"stage": "APPLIED"},
    )
    assert r_404.status_code == HTTPStatus.NOT_FOUND

    # 422 on invalid stage (e.g., OFFER)
    r_422 = client.patch(
        f"/api/matching/approved-jobs/{jid}/stage",
        json={"stage": "OFFER"},
    )
    assert r_422.status_code == HTTPStatus.UNPROCESSABLE_ENTITY

    # Transition across all applied pipeline stages
    first_applied_at: str | None = None
    for stage in (
        "APPLIED",
        "SCREENING",
        "TECHNICAL",
        "ACCEPTED",
        "GHOSTED",
        "REJECTED",
    ):
        res = client.patch(
            f"/api/matching/approved-jobs/{jid}/stage",
            json={"stage": stage},
        )
        assert res.status_code == HTTPStatus.OK
        payload = res.json()
        assert payload["pipeline_stage"] == stage
        assert payload["is_applied"] is True
        assert payload["applied_at"] is not None
        if first_applied_at is None:
            first_applied_at = payload["applied_at"]
        else:
            assert payload["applied_at"] == first_applied_at

    # Filter list by pipeline_stage
    r_rej = client.get("/api/matching/approved-jobs?pipeline_stage=REJECTED")
    assert r_rej.status_code == HTTPStatus.OK
    assert r_rej.json()["total_count"] == 1
    r_scr = client.get("/api/matching/approved-jobs?pipeline_stage=SCREENING")
    assert r_scr.json()["total_count"] == 0

    # Re-evaluating the job must preserve manual pipeline_stage
    repo.save_ai_evaluation_result(jid, "APPROVED", approved_record=record)
    detail = client.get(f"/api/matching/approved-jobs/{jid}").json()
    assert detail["pipeline_stage"] == "REJECTED"

    # Reset back to TAILORED clears applied state
    r_reset = client.patch(
        f"/api/matching/approved-jobs/{jid}/stage",
        json={"stage": "TAILORED"},
    )
    assert r_reset.status_code == HTTPStatus.OK
    assert r_reset.json()["pipeline_stage"] == "TAILORED"
    assert r_reset.json()["is_applied"] is False
    assert r_reset.json()["applied_at"] is None


def test_accepted_stage_multi_role_and_conflict_preservation(
    test_env: dict[str, Any],
) -> None:
    client: TestClient = test_env["client"]
    repo: JobHuntRepository = test_env["repo"]

    jid_one = _seed_job(repo, "651", role="Platform Engineer", company="Acme Labs")
    jid_two = _seed_job(repo, "652", role="Systems Engineer", company="Acme Labs")
    rec_one = ApprovedJobRecord(
        matched_slot=1,
        matched_name="Senior Backend",
        score=91,
        rationale="Strong platform background",
        all_scores_json="[]",
    )
    rec_two = ApprovedJobRecord(
        matched_slot=1,
        matched_name="Senior Backend",
        score=87,
        rationale="Good systems match",
        all_scores_json="[]",
    )
    repo.save_ai_evaluation_result(jid_one, "APPROVED", approved_record=rec_one)
    repo.save_ai_evaluation_result(jid_two, "APPROVED", approved_record=rec_two)

    # Move one role directly from TAILORED to ACCEPTED and the second to SCREENING
    r_acc = client.patch(
        f"/api/matching/approved-jobs/{jid_one}/stage",
        json={"stage": "ACCEPTED"},
    )
    assert r_acc.status_code == HTTPStatus.OK
    acc_data = r_acc.json()
    assert acc_data["pipeline_stage"] == "ACCEPTED"
    assert acc_data["is_applied"] is True
    assert acc_data["applied_at"] is not None

    r_scr = client.patch(
        f"/api/matching/approved-jobs/{jid_two}/stage",
        json={"stage": "SCREENING"},
    )
    assert r_scr.status_code == HTTPStatus.OK
    assert r_scr.json()["pipeline_stage"] == "SCREENING"

    # Filtering by ACCEPTED isolates the single role at that company
    r_filter_acc = client.get("/api/matching/approved-jobs?pipeline_stage=ACCEPTED")
    assert r_filter_acc.status_code == HTTPStatus.OK
    assert r_filter_acc.json()["total_count"] == 1
    assert r_filter_acc.json()["jobs"][0]["job_id"] == jid_one

    # Re-evaluating must preserve ACCEPTED stage and applied_at
    repo.save_ai_evaluation_result(jid_one, "APPROVED", approved_record=rec_one)
    detail = client.get(f"/api/matching/approved-jobs/{jid_one}").json()
    assert detail["pipeline_stage"] == "ACCEPTED"
    assert detail["is_applied"] is True
    assert detail["applied_at"] == acc_data["applied_at"]


def test_approved_jobs_pagination_over_page_limit(test_env: dict[str, Any]) -> None:
    client: TestClient = test_env["client"]
    repo: JobHuntRepository = test_env["repo"]

    total_seeded = 205
    for idx in range(total_seeded):
        jid = _seed_job(repo, f"page-{idx}", role=f"Engineer {idx}", company="ScaleCo")
        rec = ApprovedJobRecord(
            matched_slot=1,
            matched_name="Backend",
            score=70 + (idx % 31),
            rationale="Match",
            all_scores_json="[]",
        )
        repo.save_ai_evaluation_result(jid, "APPROVED", approved_record=rec)

    page1 = client.get("/api/matching/approved-jobs?min_score=0&limit=200&offset=0")
    assert page1.status_code == HTTPStatus.OK
    d1 = page1.json()
    assert d1["total_count"] == total_seeded
    assert len(d1["jobs"]) == 200

    page2 = client.get("/api/matching/approved-jobs?min_score=0&limit=200&offset=200")
    assert page2.status_code == HTTPStatus.OK
    d2 = page2.json()
    assert d2["total_count"] == total_seeded
    assert len(d2["jobs"]) == 5

    ids_1 = {item["job_id"] for item in d1["jobs"]}
    ids_2 = {item["job_id"] for item in d2["jobs"]}
    assert ids_1.isdisjoint(ids_2)
    assert len(ids_1 | ids_2) == total_seeded


def test_approved_job_notes_persistence(test_env: dict[str, Any]) -> None:
    client: TestClient = test_env["client"]
    repo: JobHuntRepository = test_env["repo"]

    r_404 = client.patch(
        "/api/matching/approved-jobs/linkedin:missing/notes",
        json={"notes": "Prep Redis internals"},
    )
    assert r_404.status_code == HTTPStatus.NOT_FOUND

    jid = _seed_job(repo, "701")
    record = ApprovedJobRecord(
        matched_slot=1,
        matched_name="Senior Backend",
        score=86,
        rationale="Strong distributed systems match",
        all_scores_json="[]",
    )
    repo.save_ai_evaluation_result(jid, "APPROVED", approved_record=record)

    r_save = client.patch(
        f"/api/matching/approved-jobs/{jid}/notes",
        json={"notes": "Ask about on-call rotation and k8s cluster scale."},
    )
    assert r_save.status_code == HTTPStatus.OK
    assert "k8s cluster scale" in r_save.json()["user_notes"]

    detail = client.get(f"/api/matching/approved-jobs/{jid}").json()
    assert detail["user_notes"] == "Ask about on-call rotation and k8s cluster scale."
