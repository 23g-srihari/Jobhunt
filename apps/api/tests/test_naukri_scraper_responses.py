"""Exercise the pinned Naukri scraper using sanitized fake API responses."""

from datetime import UTC, datetime
from typing import Any
from unittest.mock import patch

import jobspy.naukri as naukri

from jobhunt_api.modules.collection.adapters.jobspy.naukri.collector import (
    NaukriJobCollector,
)
from jobhunt_api.modules.collection.contracts import (
    CollectionErrorCategory,
    JobCollectionResult,
    JobSearchRequest,
)
from tests.fixtures.naukri_job_rows import (
    naukri_details_response,
    naukri_search_job,
    naukri_search_response,
)

FIXED_TIME = datetime(2026, 11, 13, 12, 30, tzinfo=UTC)
SEARCH_REQUEST = JobSearchRequest(
    role="Python Developer",
    location="Bengaluru",
    hours_old=336,
    results_wanted=1,
)


class FakeNaukriResponse:
    def __init__(self, payload: Any, *, status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code

    def json(self) -> Any:
        return self._payload


class FakeNaukriSession:
    def __init__(self, responses: list[FakeNaukriResponse]) -> None:
        self._responses = responses
        self.headers: dict[str, str] = {}
        self.requests: list[dict[str, object]] = []

    def get(self, url: str, **kwargs: Any) -> FakeNaukriResponse:
        self.requests.append({"url": url, **kwargs})
        return self._responses.pop(0)


def collect_with_fake_responses(
    responses: list[FakeNaukriResponse],
    search_request: JobSearchRequest = SEARCH_REQUEST,
) -> tuple[JobCollectionResult, FakeNaukriSession]:
    session = FakeNaukriSession(responses)
    with patch.object(naukri, "create_session", return_value=session):
        result = NaukriJobCollector(collection_clock=lambda: FIXED_TIME).collect_jobs(
            search_request
        )
    return result, session


def test_real_naukri_scraper_normalizes_job_and_fourteen_day_filter() -> None:
    result, session = collect_with_fake_responses(
        [FakeNaukriResponse(naukri_search_response([naukri_search_job()]))]
    )

    assert result.is_complete
    assert len(result.jobs) == 1
    job = result.jobs[0]
    assert job.job_id.startswith("naukri:")
    assert job.location == "Bengaluru, India"
    assert job.description is None
    assert job.is_remote is False
    assert str(job.job_link) == (
        "https://naukri.com/job-listings-python-developer-example-naukri-python-001"
    )
    assert len(session.requests) == 1  # No detail request without enrichment.
    parameters = session.requests[0]["params"]
    assert isinstance(parameters, dict)
    assert parameters["keyword"] == "Python Developer"
    assert parameters["location"] == "Bengaluru"
    assert parameters["jobAge"] == 14


def test_real_naukri_scraper_skipped_row_is_incomplete() -> None:
    invalid_job = naukri_search_job(jobId="missing-title", title=None)
    result, _ = collect_with_fake_responses(
        [FakeNaukriResponse(naukri_search_response([invalid_job]))]
    )

    assert result.jobs == ()
    assert result.errors[0].category is CollectionErrorCategory.INVALID_RESPONSE
    assert "skipped 1 job record" in result.errors[0].message


def test_real_naukri_scraper_retains_valid_sibling_when_another_row_fails() -> None:
    invalid_job = naukri_search_job(jobId="missing-title", title=None)
    result, _ = collect_with_fake_responses(
        [FakeNaukriResponse(naukri_search_response([invalid_job, naukri_search_job()]))]
    )

    assert len(result.jobs) == 1
    assert result.errors[0].category is CollectionErrorCategory.INVALID_RESPONSE
    assert result.is_complete is False


def test_real_naukri_scraper_406_is_not_reported_as_empty_success() -> None:
    result, _ = collect_with_fake_responses(
        [FakeNaukriResponse({"sensitive": "payload"}, status_code=406)]
    )

    assert result.jobs == ()
    assert result.errors[0].category is CollectionErrorCategory.RATE_LIMITED
    assert "sensitive" not in result.errors[0].message


def test_real_naukri_scraper_legitimate_empty_response_is_complete() -> None:
    result, session = collect_with_fake_responses(
        [FakeNaukriResponse(naukri_search_response([]))]
    )

    assert result.jobs == ()
    assert result.is_complete
    assert len(session.requests) == 1


def test_real_naukri_description_enrichment_adds_description() -> None:
    result, session = collect_with_fake_responses(
        [
            FakeNaukriResponse(naukri_search_response([naukri_search_job()])),
            FakeNaukriResponse(naukri_details_response()),
        ],
        JobSearchRequest(
            role="Python Developer",
            location="Bengaluru",
            hours_old=336,
            results_wanted=1,
            fetch_descriptions=True,
        ),
    )

    assert result.is_complete
    assert result.jobs[0].description == "Build Python and FastAPI services."
    assert len(session.requests) == 2


def test_real_naukri_description_failure_is_incomplete_not_missing_metadata() -> None:
    result, _ = collect_with_fake_responses(
        [
            FakeNaukriResponse(naukri_search_response([naukri_search_job()])),
            FakeNaukriResponse({"sensitive": "payload"}, status_code=406),
        ],
        JobSearchRequest(
            role="Python Developer",
            location="Bengaluru",
            hours_old=336,
            results_wanted=1,
            fetch_descriptions=True,
        ),
    )

    assert len(result.jobs) == 1
    assert result.jobs[0].description is None
    assert any(
        error.category is CollectionErrorCategory.PROVIDER_ERROR
        and "description enrichment failed for 1 job" in error.message
        for error in result.errors
    )


def test_real_naukri_remote_job_preserves_remote_location() -> None:
    remote_job = naukri_search_job(
        placeholders=[
            {"type": "location", "label": "Remote"},
            {"type": "salary", "label": "Not disclosed"},
        ]
    )
    result, _ = collect_with_fake_responses(
        [FakeNaukriResponse(naukri_search_response([remote_job]))]
    )

    assert result.is_complete
    assert result.jobs[0].location == "India"
    assert result.jobs[0].is_remote is True
