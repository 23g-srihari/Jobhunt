"""Exercise pinned JobSpy logged-only failures without live portal requests."""

from datetime import UTC, datetime
from typing import Any
from unittest.mock import patch

import jobspy.linkedin as linkedin

from jobhunt_api.modules.collection.adapters.jobspy.linkedin.collector import (
    LinkedInJobCollector,
)
from jobhunt_api.modules.collection.contracts import (
    CollectionErrorCategory,
    JobSearchRequest,
)

FIXED_TIME = datetime(2026, 11, 13, 12, 30, tzinfo=UTC)
QUERY = JobSearchRequest(
    role="Python Developer",
    location="Bengaluru",
    hours_old=336,
    results_wanted=1,
)
PAGINATED_QUERY = JobSearchRequest(
    role="Python Developer",
    location="Bengaluru",
    hours_old=336,
    results_wanted=25,
)


class FakeResponse:
    def __init__(self, text: str, *, status_code: int = 200, url: str = "") -> None:
        self.text = text
        self.status_code = status_code
        self.url = url


class FakeSession:
    def __init__(self, responses: list[FakeResponse]) -> None:
        self._responses = responses
        self.headers: dict[str, str] = {}

    def get(self, url: str, **kwargs: Any) -> FakeResponse:
        return self._responses.pop(0)


def test_real_jobspy_skipped_card_becomes_incomplete_result() -> None:
    response = FakeResponse(
        """
        <div class="base-search-card" data-entity-urn="urn:li:jobPosting:123">
          <h4 class="base-search-card__subtitle">Example Technologies</h4>
          <span class="job-search-card__location">Bengaluru, India</span>
        </div>
        """
    )

    with (
        patch.object(linkedin, "create_session", return_value=FakeSession([response])),
        patch.object(
            linkedin.LinkedIn, "_process_job", side_effect=ValueError("no title")
        ),
    ):
        result = LinkedInJobCollector(collection_clock=lambda: FIXED_TIME).collect_jobs(
            QUERY
        )

    assert result.jobs == ()
    assert result.errors[0].category is CollectionErrorCategory.INVALID_RESPONSE
    assert "skipped 1 job record" in result.errors[0].message


def test_real_jobspy_ambiguous_terminal_page_becomes_incomplete_result() -> None:
    from jobspy.linkedin.constant import empty_page, jobs_per_page

    full_page = "".join(valid_job_card(index) for index in range(jobs_per_page))
    session = FakeSession([FakeResponse(full_page), FakeResponse(empty_page)])

    with (
        patch.object(linkedin, "create_session", return_value=session),
        patch("jobspy.linkedin.time.sleep"),
    ):
        result = LinkedInJobCollector(collection_clock=lambda: FIXED_TIME).collect_jobs(
            PAGINATED_QUERY
        )

    assert len(result.jobs) == jobs_per_page
    assert result.errors[0].category is CollectionErrorCategory.PROVIDER_ERROR
    assert "ambiguous terminal page" in result.errors[0].message


def test_real_jobspy_description_failure_becomes_incomplete_result() -> None:
    session = FakeSession(
        [
            FakeResponse(valid_job_card()),
            FakeResponse("Failure", status_code=429, url="https://linkedin.com"),
        ]
    )
    query = JobSearchRequest(
        role="Python Developer",
        location="Bengaluru",
        hours_old=336,
        results_wanted=1,
        fetch_descriptions=True,
    )

    with patch.object(linkedin, "create_session", return_value=session):
        result = LinkedInJobCollector(collection_clock=lambda: FIXED_TIME).collect_jobs(
            query
        )

    assert len(result.jobs) == 1
    assert result.jobs[0].description is None
    assert result.errors[0].category is CollectionErrorCategory.PROVIDER_ERROR
    assert "description enrichment failed for 1 job" in result.errors[0].message


def valid_job_card(job_id: int = 123) -> str:
    return f"""
    <div class="base-search-card" data-entity-urn="urn:li:jobPosting:{job_id}">
      <h3 class="base-search-card__title">Python Developer</h3>
      <h4 class="base-search-card__subtitle">Example Technologies</h4>
      <span class="job-search-card__location">Bengaluru, India</span>
      <time datetime="2026-11-13"></time>
    </div>
    """
