"""Controlled multi-source smoke runner behavior without network requests."""

from datetime import UTC, datetime
from time import sleep

import pytest

from jobhunt_api.modules.collection.contracts import (
    CollectionError,
    CollectionErrorCategory,
    JobCollectionResult,
    JobSearchRequest,
    JobSourceName,
)
from jobhunt_api.modules.collection.job_source import JobSource
from jobhunt_api.modules.collection.smoke.reporting import SmokeSourceStatus
from jobhunt_api.modules.collection.smoke.runner import (
    SourceSmokeRunner,
    build_default_smoke_runner,
    build_role_smoke_report,
)
from tests.test_collection_contracts import make_discovered_job

FIXED_TIME = datetime(2026, 11, 13, 12, 30, tzinfo=UTC)
SEARCH_REQUEST = JobSearchRequest(
    role="Python Developer",
    location="Bengaluru",
    hours_old=336,
    results_wanted=5,
)


class FakeJobSource(JobSource):
    def __init__(
        self,
        source_name: JobSourceName,
        result: JobCollectionResult | None = None,
        delay_seconds: float = 0,
        exception: Exception | None = None,
    ) -> None:
        self._source_name = source_name
        self._result = result or JobCollectionResult()
        self._delay_seconds = delay_seconds
        self._exception = exception

    @property
    def source_name(self) -> JobSourceName:
        return self._source_name

    def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
        self.last_search_request = search_request
        sleep(self._delay_seconds)
        if self._exception:
            raise self._exception
        return self._result


def test_distinct_sources_run_concurrently_and_preserve_result_order() -> None:
    delay_seconds = 0.05
    runner = SourceSmokeRunner(
        collectors=(
            FakeJobSource(JobSourceName.LINKEDIN, delay_seconds=delay_seconds),
            FakeJobSource(JobSourceName.INDEED, delay_seconds=delay_seconds),
            FakeJobSource(JobSourceName.NAUKRI, delay_seconds=delay_seconds),
        ),
        collection_clock=lambda: FIXED_TIME,
    )

    report = runner.run(SEARCH_REQUEST)

    assert [source.source for source in report.source_reports] == [
        JobSourceName.LINKEDIN,
        JobSourceName.INDEED,
        JobSourceName.NAUKRI,
    ]
    assert report.elapsed_seconds < delay_seconds * 3
    assert report.completed_source_count == 3


def test_one_failing_source_does_not_erase_other_sources() -> None:
    valid_result = JobCollectionResult(jobs=(make_discovered_job(),))
    runner = SourceSmokeRunner(
        collectors=(
            FakeJobSource(JobSourceName.LINKEDIN, result=valid_result),
            FakeJobSource(
                JobSourceName.INDEED,
                exception=RuntimeError("Sensitive provider payload"),
            ),
            FakeJobSource(JobSourceName.NAUKRI),
        )
    )

    report = runner.run(SEARCH_REQUEST)
    reports = {source.source: source for source in report.source_reports}

    assert reports[JobSourceName.LINKEDIN].status is SmokeSourceStatus.COMPLETED
    assert len(reports[JobSourceName.LINKEDIN].jobs) == 1
    assert reports[JobSourceName.INDEED].status is SmokeSourceStatus.FAILED
    assert reports[JobSourceName.INDEED].errors[0].category is (
        CollectionErrorCategory.ADAPTER_ERROR
    )
    assert "Sensitive provider payload" not in (
        reports[JobSourceName.INDEED].errors[0].message
    )
    assert reports[JobSourceName.NAUKRI].status is SmokeSourceStatus.COMPLETED


def test_partial_source_retains_valid_jobs_and_is_not_completed() -> None:
    partial_result = JobCollectionResult(
        jobs=(make_discovered_job(),),
        errors=(
            CollectionError(
                category=CollectionErrorCategory.RATE_LIMITED,
                message="Source throttled.",
                retryable=True,
            ),
        ),
    )
    runner = SourceSmokeRunner(
        collectors=(FakeJobSource(JobSourceName.INDEED, result=partial_result),)
    )

    source_report = runner.run(SEARCH_REQUEST).source_reports[0]

    assert source_report.status is SmokeSourceStatus.PARTIAL
    assert source_report.result_count == 1
    assert source_report.errors[0].retryable is True


def test_clean_empty_source_is_completed_not_failed() -> None:
    runner = SourceSmokeRunner(collectors=(FakeJobSource(JobSourceName.NAUKRI),))

    source_report = runner.run(SEARCH_REQUEST).source_reports[0]

    assert source_report.status is SmokeSourceStatus.COMPLETED
    assert source_report.result_count == 0


def test_report_counts_duplicate_ids_and_missing_optional_fields() -> None:
    duplicate_jobs = (
        make_discovered_job(company=None, location=None, description=None),
        make_discovered_job(company=None, location=None, description=None),
    )
    runner = SourceSmokeRunner(
        collectors=(
            FakeJobSource(
                JobSourceName.LINKEDIN,
                result=JobCollectionResult(jobs=duplicate_jobs),
            ),
        )
    )

    source_report = runner.run(SEARCH_REQUEST).source_reports[0]

    assert source_report.duplicate_job_id_count == 1
    assert source_report.missing_company_count == 2
    assert source_report.missing_location_count == 2
    assert source_report.missing_description_count == 2


def test_duplicate_source_collectors_are_rejected() -> None:
    with pytest.raises(ValueError, match="distinct sources"):
        SourceSmokeRunner(
            collectors=(
                FakeJobSource(JobSourceName.LINKEDIN),
                FakeJobSource(JobSourceName.LINKEDIN),
            )
        )


def test_empty_collector_set_is_rejected() -> None:
    with pytest.raises(ValueError, match="At least one"):
        SourceSmokeRunner(collectors=())


@pytest.mark.parametrize("fetch_descriptions", [False, True])
def test_role_smoke_builder_forwards_description_enrichment_choice(
    fetch_descriptions: bool,
) -> None:
    collector = FakeJobSource(JobSourceName.LINKEDIN)
    runner = SourceSmokeRunner(collectors=(collector,))

    build_role_smoke_report(
        runner,
        JobSearchRequest(
            role="Python Developer",
            location="Bengaluru",
            hours_old=336,
            results_wanted=5,
            fetch_descriptions=fetch_descriptions,
        ),
    )

    assert collector.last_search_request.fetch_descriptions is fetch_descriptions


def test_default_composition_contains_each_approved_source_once() -> None:
    runner = build_default_smoke_runner()

    source_names = {collector.source_name for collector in runner._collectors}
    assert source_names == {
        JobSourceName.LINKEDIN,
        JobSourceName.INDEED,
        JobSourceName.NAUKRI,
    }
