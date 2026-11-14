"""Naukri request, identity, URL, and provider-error contract tests."""

from datetime import UTC, datetime

import pandas as pd

from jobhunt_api.modules.collection.adapters.jobspy.common.job_posting_mapper import (
    JobSpyJobPostingMapper,
)
from jobhunt_api.modules.collection.adapters.jobspy.naukri.collector import (
    NaukriJobCollector,
)
from jobhunt_api.modules.collection.contracts import (
    CollectionErrorCategory,
    JobSearchRequest,
    JobSourceName,
)
from jobhunt_api.modules.collection.job_source import JobSource
from tests.conftest import make_jobspy_frame
from tests.fixtures.naukri_job_rows import naukri_job_row

FIXED_TIME = datetime(2026, 11, 13, 12, 30, tzinfo=UTC)
SEARCH_REQUEST = JobSearchRequest(
    role="Python Developer",
    location="Bengaluru",
    hours_old=336,
    results_wanted=5,
)


def test_naukri_adapter_satisfies_source_contract() -> None:
    collector: JobSource = NaukriJobCollector(
        jobspy_client=lambda **kwargs: make_jobspy_frame(rows=[]),
        collection_clock=lambda: FIXED_TIME,
    )

    assert collector.source_name is JobSourceName.NAUKRI


def test_naukri_forwards_bengaluru_and_fourteen_day_search() -> None:
    calls: list[dict[str, object]] = []

    def fake_client(**kwargs: object) -> pd.DataFrame:
        calls.append(kwargs)
        return make_jobspy_frame(rows=[])

    NaukriJobCollector(
        jobspy_client=fake_client, collection_clock=lambda: FIXED_TIME
    ).collect_jobs(SEARCH_REQUEST)

    assert calls == [
        {
            "site_name": ["naukri"],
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


def test_naukri_prefix_and_canonical_url_are_normalized() -> None:
    job = JobSpyJobPostingMapper().map_job_posting(
        naukri_job_row(), source=JobSourceName.NAUKRI, collected_at=FIXED_TIME
    )

    assert job.job_id.startswith("naukri:")

    assert str(job.job_link) == (
        "https://naukri.com/job-listings-python-developer-example-naukri-python-001"
    )
    assert str(job.direct_job_link) == (
        "https://careers.example.com/jobs/naukri-python-001"
    )


def test_naukri_empty_response_is_complete_only_without_errors() -> None:
    result = NaukriJobCollector(
        jobspy_client=lambda **kwargs: make_jobspy_frame(rows=[]),
        collection_clock=lambda: FIXED_TIME,
    ).collect_jobs(SEARCH_REQUEST)

    assert result.jobs == ()
    assert result.is_complete


def test_naukri_406_throttling_is_retryable_and_sanitized() -> None:
    provider_payload = "response status code 406 (recaptcha required): secret-value"
    frame = make_jobspy_frame(rows=[], errors={"naukri": provider_payload})

    result = NaukriJobCollector(
        jobspy_client=lambda **kwargs: frame,
        collection_clock=lambda: FIXED_TIME,
    ).collect_jobs(SEARCH_REQUEST)

    assert result.errors[0].category is CollectionErrorCategory.RATE_LIMITED
    assert result.errors[0].retryable is True
    assert "secret-value" not in result.errors[0].message


def test_valid_naukri_jobs_survive_partial_provider_failure() -> None:
    frame = make_jobspy_frame(
        rows=[naukri_job_row()], errors={"naukri": "response status code 500"}
    )

    result = NaukriJobCollector(
        jobspy_client=lambda **kwargs: frame,
        collection_clock=lambda: FIXED_TIME,
    ).collect_jobs(SEARCH_REQUEST)

    assert len(result.jobs) == 1
    assert result.errors[0].category is CollectionErrorCategory.PROVIDER_ERROR
    assert result.is_complete is False
