"""Exercise the pinned Indeed scraper using sanitized fake GraphQL responses."""

from datetime import UTC, datetime
from typing import Any
from unittest.mock import patch

import jobspy.indeed as indeed

from jobhunt_api.modules.collection.adapters.jobspy.indeed.collector import (
    IndeedJobCollector,
)
from jobhunt_api.modules.collection.contracts import (
    CollectionErrorCategory,
    JobSearchRequest,
)
from tests.fixtures.indeed_job_rows import (
    indeed_graphql_job,
    indeed_graphql_response,
)

FIXED_TIME = datetime(2026, 11, 13, 12, 30, tzinfo=UTC)
SEARCH_REQUEST = JobSearchRequest(
    role="Python Developer",
    location="Bengaluru",
    hours_old=336,
    results_wanted=1,
)


class FakeGraphQLResponse:
    def __init__(self, payload: Any, *, status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code

    def json(self) -> Any:
        return self._payload


class FakeGraphQLSession:
    def __init__(self, responses: list[FakeGraphQLResponse]) -> None:
        self._responses = responses
        self.headers: dict[str, str] = {}
        self.requests: list[dict[str, object]] = []

    def post(self, url: str, **kwargs: Any) -> FakeGraphQLResponse:
        self.requests.append({"url": url, **kwargs})
        return self._responses.pop(0)


def collect_with_fake_responses(
    responses: list[FakeGraphQLResponse],
    search_request: JobSearchRequest = SEARCH_REQUEST,
) -> tuple[Any, FakeGraphQLSession]:
    session = FakeGraphQLSession(responses)
    with patch.object(indeed, "create_session", return_value=session):
        result = IndeedJobCollector(collection_clock=lambda: FIXED_TIME).collect_jobs(
            search_request
        )
    return result, session


def test_real_indeed_scraper_normalizes_india_job_and_inline_description() -> None:
    result, session = collect_with_fake_responses(
        [FakeGraphQLResponse(indeed_graphql_response([indeed_graphql_job()]))]
    )

    assert result.is_complete
    assert len(result.jobs) == 1
    job = result.jobs[0]
    assert job.job_id.startswith("indeed:")
    assert job.location == "Bengaluru, KA, India"
    assert job.description == "Build Python and FastAPI services."
    assert str(job.job_link) == "https://in.indeed.com/viewjob?jk=india-python-001"
    assert str(job.direct_job_link) == "https://careers.example.com/jobs/python-001"
    assert len(session.requests) == 1  # No separate description-fetch request.
    request = session.requests[0]
    assert request["url"] == "https://apis.indeed.com/graphql"
    graphql_query = request["json"]["query"]  # type: ignore[index]
    assert 'what: "Python Developer"' in graphql_query
    assert "Bengaluru" in graphql_query
    assert 'start: "336h"' in graphql_query


def test_real_indeed_scraper_builds_india_session_headers() -> None:
    captured_headers: list[dict[str, str]] = []

    def capture_session_headers(
        session: object,
        scraper_input: object,
        headers: dict[str, str],
    ) -> FakeGraphQLSession:
        captured_headers.append(headers)
        return FakeGraphQLSession(
            [FakeGraphQLResponse(indeed_graphql_response([indeed_graphql_job()]))]
        )

    with patch.object(indeed, "create_session", side_effect=capture_session_headers):
        result = IndeedJobCollector(collection_clock=lambda: FIXED_TIME).collect_jobs(
            SEARCH_REQUEST
        )

    assert result.is_complete
    assert captured_headers[0]["indeed-co"] == "IN"
    assert captured_headers[0]["indeed-locale"] == "en-IN"


def test_real_indeed_scraper_skipped_row_is_incomplete() -> None:
    invalid_job = indeed_graphql_job(key="missing-title", title=None)
    result, _ = collect_with_fake_responses(
        [FakeGraphQLResponse(indeed_graphql_response([invalid_job]))]
    )

    assert result.jobs == ()
    assert result.errors[0].category is CollectionErrorCategory.INVALID_RESPONSE
    assert "skipped 1 job record" in result.errors[0].message


def test_real_indeed_scraper_retains_valid_sibling_when_another_row_fails() -> None:
    invalid_job = indeed_graphql_job(key="missing-title", title=None)
    result, _ = collect_with_fake_responses(
        [
            FakeGraphQLResponse(
                indeed_graphql_response([invalid_job, indeed_graphql_job()])
            )
        ]
    )

    assert len(result.jobs) == 1
    assert result.errors[0].category is CollectionErrorCategory.INVALID_RESPONSE
    assert result.is_complete is False


def test_real_indeed_scraper_legitimate_empty_response_is_complete() -> None:
    result, session = collect_with_fake_responses(
        [FakeGraphQLResponse(indeed_graphql_response([]))]
    )

    assert result.jobs == ()
    assert result.is_complete
    assert len(session.requests) == 1


def test_real_indeed_scraper_blocked_response_is_sanitized_and_not_empty_success() -> (
    None
):
    result, _ = collect_with_fake_responses(
        [FakeGraphQLResponse({"sensitive": "payload"}, status_code=429)]
    )

    assert result.jobs == ()
    assert result.errors[0].category is CollectionErrorCategory.RATE_LIMITED
    assert "sensitive" not in result.errors[0].message
