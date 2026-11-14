"""Indeed request, normalization, identity, and diagnostic contract tests."""

from datetime import UTC, datetime

import pandas as pd

from jobhunt_api.modules.collection.adapters.jobspy.common.job_posting_mapper import (
    JobSpyJobPostingMapper,
)
from jobhunt_api.modules.collection.adapters.jobspy.indeed.collector import (
    IndeedJobCollector,
)
from jobhunt_api.modules.collection.contracts import (
    CollectionErrorCategory,
    JobSearchRequest,
    JobSourceName,
)
from jobhunt_api.modules.collection.job_source import JobSource
from tests.conftest import make_jobspy_frame
from tests.fixtures.indeed_job_rows import indeed_job_row

FIXED_TIME = datetime(2026, 11, 13, 12, 30, tzinfo=UTC)
SEARCH_REQUEST = JobSearchRequest(
    role="Python Developer",
    location="Bengaluru",
    hours_old=336,
    results_wanted=5,
)


def test_indeed_adapter_satisfies_source_contract() -> None:
    collector: JobSource = IndeedJobCollector(
        jobspy_client=lambda **kwargs: make_jobspy_frame(rows=[]),
        collection_clock=lambda: FIXED_TIME,
    )

    assert collector.source_name is JobSourceName.INDEED


def test_indeed_forwards_india_and_bounded_search_parameters() -> None:
    calls: list[dict[str, object]] = []

    def fake_client(**kwargs: object) -> pd.DataFrame:
        calls.append(kwargs)
        return make_jobspy_frame(rows=[])

    IndeedJobCollector(
        jobspy_client=fake_client, collection_clock=lambda: FIXED_TIME
    ).collect_jobs(SEARCH_REQUEST)

    assert calls == [
        {
            "site_name": ["indeed"],
            "search_term": "Python Developer",
            "location": "Bengaluru",
            "hours_old": 336,
            "results_wanted": 5,
            "offset": 0,
            "fetch_description": False,
            "description_format": "markdown",
            "country_indeed": "india",
            "verbose": 0,
        }
    ]


def test_indeed_prefix_and_jk_url_are_normalized_without_identity_loss() -> None:
    job = JobSpyJobPostingMapper().map_job_posting(
        indeed_job_row(), source=JobSourceName.INDEED, collected_at=FIXED_TIME
    )

    assert job.job_id.startswith("indeed:")

    assert str(job.job_link) == "https://in.indeed.com/viewjob?jk=india-python-001"
    assert str(job.direct_job_link) == "https://careers.example.com/jobs/python-001"


def test_different_jk_parameters_do_not_share_fallback_identity() -> None:
    mapper = JobSpyJobPostingMapper()
    first = mapper.map_job_posting(
        indeed_job_row(id=None, job_url="https://in.indeed.com/viewjob?jk=first"),
        source=JobSourceName.INDEED,
        collected_at=FIXED_TIME,
    )
    second = mapper.map_job_posting(
        indeed_job_row(id=None, job_url="https://in.indeed.com/viewjob?jk=second"),
        source=JobSourceName.INDEED,
        collected_at=FIXED_TIME,
    )

    assert first.job_id != second.job_id


def test_indeed_empty_response_is_complete_only_without_errors() -> None:
    result = IndeedJobCollector(
        jobspy_client=lambda **kwargs: make_jobspy_frame(rows=[]),
        collection_clock=lambda: FIXED_TIME,
    ).collect_jobs(SEARCH_REQUEST)

    assert result.jobs == ()
    assert result.is_complete


def test_indeed_rate_limit_is_typed_and_sanitized() -> None:
    provider_payload = "response status code 429 sensitive-provider-token"
    frame = make_jobspy_frame(rows=[], errors={"indeed": provider_payload})

    result = IndeedJobCollector(
        jobspy_client=lambda **kwargs: frame,
        collection_clock=lambda: FIXED_TIME,
    ).collect_jobs(SEARCH_REQUEST)

    assert result.errors[0].category is CollectionErrorCategory.RATE_LIMITED
    assert result.errors[0].retryable is True
    assert "sensitive-provider-token" not in result.errors[0].message


def test_valid_indeed_jobs_survive_partial_provider_failure() -> None:
    frame = make_jobspy_frame(
        rows=[indeed_job_row()], errors={"indeed": "response status code 500"}
    )

    result = IndeedJobCollector(
        jobspy_client=lambda **kwargs: frame,
        collection_clock=lambda: FIXED_TIME,
    ).collect_jobs(SEARCH_REQUEST)

    assert len(result.jobs) == 1
    assert result.errors[0].category is CollectionErrorCategory.PROVIDER_ERROR
    assert result.is_complete is False
