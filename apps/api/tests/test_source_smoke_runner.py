"""Controlled multi-source smoke runner behavior without network requests."""

from datetime import UTC, datetime

import pytest

from jobhunt_api.modules.collection.contracts import (
    CollectionError,
    CollectionErrorCategory,
    JobCollectionResult,
    JobSearchRequest,
    JobSourceName,
)
from jobhunt_api.modules.collection.job_source import JobSource
from jobhunt_api.modules.collection.runners.reporting import SmokeSourceStatus
from jobhunt_api.modules.collection.runners.runner import (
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
        exception: Exception | None = None,
        recorder: list[str] | None = None,
    ) -> None:
        self._source_name = source_name
        self._result = result or JobCollectionResult()
        self._exception = exception
        self._recorder = recorder

    @property
    def source_name(self) -> JobSourceName:
        return self._source_name

    def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
        self.last_search_request = search_request
        if self._recorder is not None:
            self._recorder.append(f"collect_{self._source_name.value}")
        if self._exception:
            raise self._exception
        return self._result


def test_sources_run_sequentially_with_breathers_and_preserve_order() -> None:
    call_order: list[str] = []
    sleeps: list[float] = []

    def fake_sleep(duration: float) -> None:
        call_order.append(f"sleep_{duration}")
        sleeps.append(duration)

    jitter_values = [14.5, 17.2]
    runner = SourceSmokeRunner(
        collectors=(
            FakeJobSource(JobSourceName.LINKEDIN, recorder=call_order),
            FakeJobSource(JobSourceName.INDEED, recorder=call_order),
            FakeJobSource(JobSourceName.NAUKRI, recorder=call_order),
        ),
        collection_clock=lambda: FIXED_TIME,
        sleep_fn=fake_sleep,
        breather_jitter=lambda: jitter_values.pop(0),
    )

    report = runner.run(SEARCH_REQUEST)

    assert [source.source for source in report.source_reports] == [
        JobSourceName.LINKEDIN,
        JobSourceName.INDEED,
        JobSourceName.NAUKRI,
    ]
    assert call_order == [
        "collect_linkedin",
        "sleep_14.5",
        "collect_indeed",
        "sleep_17.2",
        "collect_naukri",
    ]
    assert sleeps == [14.5, 17.2]
    assert report.completed_source_count == 3


def test_single_source_run_does_not_trigger_breather_sleep() -> None:
    sleeps: list[float] = []

    runner = SourceSmokeRunner(
        collectors=(FakeJobSource(JobSourceName.LINKEDIN),),
        sleep_fn=sleeps.append,
        breather_jitter=15.0,
    )

    report = runner.run(SEARCH_REQUEST)

    assert len(report.source_reports) == 1
    assert not sleeps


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
    runner = build_default_smoke_runner(breather_jitter=0.0)

    source_names = {collector.source_name for collector in runner._collectors}
    assert source_names == {
        JobSourceName.LINKEDIN,
        JobSourceName.INDEED,
        JobSourceName.NAUKRI,
    }
