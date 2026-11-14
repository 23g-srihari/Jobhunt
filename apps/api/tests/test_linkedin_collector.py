from collections.abc import Callable
from datetime import UTC, datetime
from typing import cast

import pandas as pd
import pytest

from jobhunt_api.modules.collection.adapters.jobspy.linkedin.collector import (
    JobSpyClient,
    LinkedInJobCollector,
)
from jobhunt_api.modules.collection.contracts import (
    CollectionErrorCategory,
    JobSearchRequest,
    JobSourceName,
)
from jobhunt_api.modules.collection.job_source import JobSource
from tests.fixtures.linkedin_job_rows import linkedin_row

FrameFactory = Callable[..., pd.DataFrame]


def test_adapter_satisfies_source_contract(
    valid_jobspy_frame: pd.DataFrame,
    fixed_clock: Callable[[], datetime],
) -> None:
    source: JobSource = LinkedInJobCollector(
        jobspy_client=lambda **kwargs: valid_jobspy_frame,
        collection_clock=fixed_clock,
    )

    assert source.source_name is JobSourceName.LINKEDIN


def test_passes_only_bounded_linkedin_query_to_jobspy(
    job_search_request: JobSearchRequest,
    valid_jobspy_frame: pd.DataFrame,
    fixed_clock: Callable[[], datetime],
) -> None:
    calls: list[dict[str, object]] = []

    def fake_client(**kwargs: object) -> pd.DataFrame:
        calls.append(kwargs)
        return valid_jobspy_frame

    result = LinkedInJobCollector(
        jobspy_client=fake_client, collection_clock=fixed_clock
    ).collect_jobs(job_search_request)

    assert result.is_complete
    assert calls == [
        {
            "site_name": ["linkedin"],
            "search_term": "Python Developer",
            "location": "Bengaluru",
            "hours_old": 336,
            "results_wanted": 20,
            "offset": 0,
            "fetch_description": False,
            "description_format": "markdown",
            "country_indeed": "india",
            "verbose": 0,
        }
    ]


def test_one_collection_timestamp_is_shared_by_the_batch(
    jobspy_frame: FrameFactory,
    job_search_request: JobSearchRequest,
) -> None:
    timestamps = iter(
        [
            datetime(2026, 11, 13, 12, 0, tzinfo=UTC),
            datetime(2026, 11, 13, 12, 1, tzinfo=UTC),
        ]
    )
    frame = jobspy_frame(
        rows=[linkedin_row(id="li-first"), linkedin_row(id="li-second")]
    )

    result = LinkedInJobCollector(
        jobspy_client=lambda **kwargs: frame,
        collection_clock=lambda: next(timestamps),
    ).collect_jobs(job_search_request)

    assert len({job.collected_at for job in result.jobs}) == 1


def test_real_jobspy_model_row_is_compatible_with_normalizer(
    fixed_clock: Callable[[], datetime],
) -> None:
    jobspy = pytest.importorskip("jobspy")
    job_post = jobspy.model.JobPost(
        id="li-4312345678",
        title="Python Developer",
        company="Example Technologies",
        location=jobspy.model.Location(city="Bengaluru", country="India"),
        date_posted=datetime(2026, 11, 13).date(),
        job_url="https://www.linkedin.com/jobs/view/4312345678",
    )
    jobs_df = pd.DataFrame([job_post.model_dump()])
    jobs_df.attrs = {"errors": {}, "warnings": {}}

    result = LinkedInJobCollector(
        jobspy_client=lambda **kwargs: jobs_df,
        collection_clock=fixed_clock,
    ).collect_jobs(
        JobSearchRequest(role="Python Developer", location="Bengaluru", hours_old=336)
    )

    assert result.is_complete
    assert result.jobs[0].job_id.startswith("linkedin:")
    assert result.jobs[0].location == "Bengaluru, India"


def test_forwards_offset_and_description_choice(
    valid_jobspy_frame: pd.DataFrame,
    fixed_clock: Callable[[], datetime],
) -> None:
    calls: list[dict[str, object]] = []

    def fake_client(**kwargs: object) -> pd.DataFrame:
        calls.append(kwargs)
        return valid_jobspy_frame

    query = JobSearchRequest(
        role="Backend Developer",
        location="India",
        hours_old=2,
        results_wanted=50,
        offset=25,
        fetch_descriptions=True,
    )
    LinkedInJobCollector(
        jobspy_client=fake_client, collection_clock=fixed_clock
    ).collect_jobs(query)

    assert calls[0]["offset"] == 25
    assert calls[0]["fetch_description"] is True


def test_empty_frame_without_provider_errors_is_complete(
    jobspy_frame: FrameFactory,
    fixed_clock: Callable[[], datetime],
    job_search_request: JobSearchRequest,
) -> None:
    frame = jobspy_frame(rows=[])

    result = LinkedInJobCollector(
        jobspy_client=lambda **kwargs: frame,
        collection_clock=fixed_clock,
    ).collect_jobs(job_search_request)

    assert result.jobs == ()
    assert result.errors == ()
    assert result.is_complete


def test_rate_limit_is_typed_retryable_and_does_not_expose_provider_payload(
    jobspy_frame: FrameFactory,
    fixed_clock: Callable[[], datetime],
    job_search_request: JobSearchRequest,
) -> None:
    secret_payload = "429 sensitive-provider-response-token"
    frame = jobspy_frame(rows=[], errors={"linkedin": secret_payload})

    result = LinkedInJobCollector(
        jobspy_client=lambda **kwargs: frame,
        collection_clock=fixed_clock,
    ).collect_jobs(job_search_request)

    assert result.jobs == ()
    assert result.errors[0].category is CollectionErrorCategory.RATE_LIMITED
    assert result.errors[0].retryable is True
    assert secret_payload not in result.errors[0].message


@pytest.mark.parametrize(
    ("provider_message", "expected_category", "retryable"),
    [
        (
            "response status code 429 (blocked: use a proxy)",
            CollectionErrorCategory.RATE_LIMITED,
            True,
        ),
        ("response status code 403", CollectionErrorCategory.BLOCKED, False),
        ("response status code 500", CollectionErrorCategory.PROVIDER_ERROR, True),
    ],
)
def test_provider_failure_categories(
    provider_message: str,
    expected_category: CollectionErrorCategory,
    retryable: bool,
    jobspy_frame: FrameFactory,
    fixed_clock: Callable[[], datetime],
    job_search_request: JobSearchRequest,
) -> None:
    frame = jobspy_frame(rows=[], errors={"linkedin": provider_message})

    result = LinkedInJobCollector(
        jobspy_client=lambda **kwargs: frame,
        collection_clock=fixed_clock,
    ).collect_jobs(job_search_request)

    assert result.errors[0].category is expected_category
    assert result.errors[0].retryable is retryable


def test_valid_partial_jobs_survive_provider_failure(
    jobspy_frame: FrameFactory,
    fixed_clock: Callable[[], datetime],
    job_search_request: JobSearchRequest,
) -> None:
    frame = jobspy_frame(
        rows=[linkedin_row()],
        errors={"linkedin": "response status code 429"},
    )

    result = LinkedInJobCollector(
        jobspy_client=lambda **kwargs: frame,
        collection_clock=fixed_clock,
    ).collect_jobs(job_search_request)

    assert len(result.jobs) == 1
    assert result.errors[0].category is CollectionErrorCategory.RATE_LIMITED
    assert result.is_complete is False


def test_malformed_record_does_not_discard_valid_sibling_record(
    jobspy_frame: FrameFactory,
    fixed_clock: Callable[[], datetime],
    job_search_request: JobSearchRequest,
) -> None:
    frame = jobspy_frame(
        rows=[
            linkedin_row(id="li-invalid", title=None),
            linkedin_row(id="li-valid"),
        ]
    )

    result = LinkedInJobCollector(
        jobspy_client=lambda **kwargs: frame,
        collection_clock=fixed_clock,
    ).collect_jobs(job_search_request)

    assert len(result.jobs) == 1
    assert result.errors[0].category is CollectionErrorCategory.INVALID_RESPONSE

    assert result.is_complete is False


def test_client_exception_is_sanitized_adapter_failure(
    fixed_clock: Callable[[], datetime],
    job_search_request: JobSearchRequest,
) -> None:
    def failing_client(**kwargs: object) -> pd.DataFrame:
        raise RuntimeError("Sensitive upstream payload")

    result = LinkedInJobCollector(
        jobspy_client=failing_client, collection_clock=fixed_clock
    ).collect_jobs(job_search_request)

    assert result.jobs == ()
    assert result.errors[0].category is CollectionErrorCategory.ADAPTER_ERROR
    assert "Sensitive upstream payload" not in result.errors[0].message


def test_timeout_is_retryable_without_exposing_provider_details(
    fixed_clock: Callable[[], datetime],
    job_search_request: JobSearchRequest,
) -> None:
    def timeout_client(**kwargs: object) -> pd.DataFrame:
        raise TimeoutError("Sensitive socket information")

    result = LinkedInJobCollector(
        jobspy_client=timeout_client, collection_clock=fixed_clock
    ).collect_jobs(job_search_request)

    assert result.errors[0].retryable is True
    assert "Sensitive socket information" not in result.errors[0].message


def test_non_dataframe_client_result_is_a_typed_adapter_failure(
    fixed_clock: Callable[[], datetime],
    job_search_request: JobSearchRequest,
) -> None:
    result = LinkedInJobCollector(
        jobspy_client=cast("JobSpyClient", lambda **kwargs: None),
        collection_clock=fixed_clock,
    ).collect_jobs(job_search_request)

    assert result.errors[0].category is CollectionErrorCategory.ADAPTER_ERROR
    assert "invalid result type" in result.errors[0].message


def test_naive_clock_is_rejected_even_for_empty_results(
    jobspy_frame: FrameFactory,
    job_search_request: JobSearchRequest,
) -> None:
    result = LinkedInJobCollector(
        jobspy_client=lambda **kwargs: jobspy_frame(rows=[]),
        collection_clock=lambda: datetime(2026, 11, 13, 12, 0),
    ).collect_jobs(job_search_request)

    assert result.errors[0].category is CollectionErrorCategory.ADAPTER_ERROR
    assert "naive timestamp" in result.errors[0].message


def test_unknown_warning_is_sanitized(
    jobspy_frame: FrameFactory,
    fixed_clock: Callable[[], datetime],
    job_search_request: JobSearchRequest,
) -> None:
    sensitive_warning = "provider warning with secret-token"
    frame = jobspy_frame(rows=[], warnings={"linkedin": [sensitive_warning]})

    result = LinkedInJobCollector(
        jobspy_client=lambda **kwargs: frame,
        collection_clock=fixed_clock,
    ).collect_jobs(job_search_request)

    assert result.warnings[0].message == "JobSpy reported a non-fatal provider warning."
    assert sensitive_warning not in result.warnings[0].message


def test_provider_warnings_are_preserved_without_marking_run_failed(
    jobspy_frame: FrameFactory,
    fixed_clock: Callable[[], datetime],
    job_search_request: JobSearchRequest,
) -> None:
    frame = jobspy_frame(
        rows=[],
        warnings={"linkedin": ["is_remote isn't supported, ignoring it"]},
    )

    result = LinkedInJobCollector(
        jobspy_client=lambda **kwargs: frame,
        collection_clock=fixed_clock,
    ).collect_jobs(job_search_request)

    assert result.is_complete
    assert result.warnings[0].message == "LinkedIn ignored the remote-only filter."


@pytest.mark.parametrize("diagnostic_key", ["errors", "warnings"])
def test_malformed_provider_diagnostics_do_not_become_empty_success(
    diagnostic_key: str,
    fixed_clock: Callable[[], datetime],
    job_search_request: JobSearchRequest,
) -> None:
    frame = pd.DataFrame([])
    frame.attrs["errors"] = {}
    frame.attrs["warnings"] = {}
    frame.attrs[diagnostic_key] = ["unexpected structure"]

    result = LinkedInJobCollector(
        jobspy_client=lambda **kwargs: frame,
        collection_clock=fixed_clock,
    ).collect_jobs(job_search_request)

    if diagnostic_key == "errors":
        assert result.errors[0].category is CollectionErrorCategory.INVALID_RESPONSE
        assert result.is_complete is False
    else:
        assert result.is_complete
        assert "malformed" in result.warnings[0].message
