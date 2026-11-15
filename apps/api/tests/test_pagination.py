"""Test suite for deep pagination engine and all 9 pagination edge cases."""

from datetime import UTC, datetime

from pydantic import HttpUrl

from jobhunt_api.modules.collection.contracts import (
    CollectionError,
    CollectionErrorCategory,
    DiscoveredJobPosting,
    JobCollectionResult,
    JobSearchRequest,
    JobSourceName,
)
from jobhunt_api.modules.collection.contracts.job_posting import build_job_identifier
from jobhunt_api.modules.collection.job_source import JobSource
from jobhunt_api.modules.collection.planning.models import CollectionMode
from jobhunt_api.modules.collection.runners.paginated_runner import (
    PaginatedSourceRunner,
)
from jobhunt_api.modules.collection.runners.pagination_policy import (
    PaginationPacing,
    PaginationPolicy,
    PaginationTerminationReason,
    default_ceiling_generator,
)

BASE_REQUEST = JobSearchRequest(
    role="Backend Engineer",
    location="India",
    hours_old=24,
    results_wanted=20,
)


def _make_job(job_id_suffix: str) -> DiscoveredJobPosting:
    url = f"https://example.com/jobs/{job_id_suffix}"
    return DiscoveredJobPosting(
        job_id=build_job_identifier(JobSourceName.LINKEDIN, url),
        source=JobSourceName.LINKEDIN,
        job_link=HttpUrl(url),
        role="Backend Engineer",
        company="TechCorp",
        collected_at=datetime.now(UTC),
    )


class ScriptedCollector(JobSource):
    """Serve a deterministic sequence of page results based on offset."""

    def __init__(self, pages: list[JobCollectionResult]) -> None:
        self._pages = pages
        self.recorded_offsets: list[int] = []

    @property
    def source_name(self) -> JobSourceName:
        return JobSourceName.LINKEDIN

    def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
        self.recorded_offsets.append(search_request.offset)
        page_index = search_request.offset // search_request.results_wanted
        if page_index < len(self._pages):
            return self._pages[page_index]
        return JobCollectionResult(jobs=())


def test_ceiling_generator_bounds_bootstrap_and_incremental() -> None:
    bootstrap_policy = PaginationPolicy(mode=CollectionMode.BOOTSTRAP)
    incremental_policy = PaginationPolicy(mode=CollectionMode.INCREMENTAL)

    for _ in range(50):
        bootstrap_ceiling = default_ceiling_generator(bootstrap_policy)
        assert 32 <= bootstrap_ceiling <= 42

        incremental_ceiling = default_ceiling_generator(incremental_policy)
        assert 7 <= incremental_ceiling <= 12


def test_edge_case_1_empty_first_page_bails_out_immediately() -> None:
    collector = ScriptedCollector([JobCollectionResult(jobs=())])
    policy = PaginationPolicy(mode=CollectionMode.INCREMENTAL)
    runner = PaginatedSourceRunner(collector, policy, ceiling_generator=lambda: 10)

    report, reason, pages = runner.paginate(BASE_REQUEST)

    assert reason == PaginationTerminationReason.EMPTY_PAGE_RETURNED
    assert pages == 1
    assert collector.recorded_offsets == [0]
    assert report.result_count == 0


def test_edge_case_2_short_result_set_stops_on_empty_page() -> None:
    page_1 = JobCollectionResult(jobs=tuple(_make_job(f"1_{i}") for i in range(20)))
    page_2 = JobCollectionResult(jobs=tuple(_make_job(f"2_{i}") for i in range(20)))
    page_3 = JobCollectionResult(jobs=())
    collector = ScriptedCollector([page_1, page_2, page_3])

    policy = PaginationPolicy(mode=CollectionMode.INCREMENTAL)
    runner = PaginatedSourceRunner(collector, policy, ceiling_generator=lambda: 10)

    report, reason, pages = runner.paginate(BASE_REQUEST)

    assert reason == PaginationTerminationReason.EMPTY_PAGE_RETURNED
    assert pages == 3
    assert report.result_count == 40
    assert collector.recorded_offsets == [0, 20, 40]


def test_edge_case_3_sub_page_threshold_stops_gracefully() -> None:
    page_1 = JobCollectionResult(jobs=tuple(_make_job(f"1_{i}") for i in range(20)))
    page_2 = JobCollectionResult(jobs=tuple(_make_job(f"2_{i}") for i in range(4)))
    collector = ScriptedCollector([page_1, page_2])

    policy = PaginationPolicy(mode=CollectionMode.INCREMENTAL, sub_page_threshold=5)
    runner = PaginatedSourceRunner(collector, policy, ceiling_generator=lambda: 10)

    report, reason, pages = runner.paginate(BASE_REQUEST)

    assert reason == PaginationTerminationReason.SUB_PAGE_THRESHOLD_REACHED
    assert pages == 2
    assert report.result_count == 24
    assert collector.recorded_offsets == [0, 20]


def test_edge_case_4_reaches_ceiling_when_stream_is_full() -> None:
    pages = [
        JobCollectionResult(jobs=tuple(_make_job(f"{p}_{i}") for i in range(20)))
        for p in range(5)
    ]
    collector = ScriptedCollector(pages)
    policy = PaginationPolicy(mode=CollectionMode.INCREMENTAL)
    runner = PaginatedSourceRunner(collector, policy, ceiling_generator=lambda: 5)

    report, reason, pages_crawled = runner.paginate(BASE_REQUEST)

    assert reason == PaginationTerminationReason.CEILING_REACHED
    assert pages_crawled == 5
    assert report.result_count == 100


def test_edge_case_5_loop_mirror_detected_and_aborted() -> None:
    page_1_jobs = tuple(_make_job(f"1_{i}") for i in range(20))
    page_1 = JobCollectionResult(jobs=page_1_jobs)
    page_2 = JobCollectionResult(jobs=page_1_jobs)
    collector = ScriptedCollector([page_1, page_2])

    policy = PaginationPolicy(mode=CollectionMode.INCREMENTAL)
    runner = PaginatedSourceRunner(collector, policy, ceiling_generator=lambda: 10)

    report, reason, pages = runner.paginate(BASE_REQUEST)

    assert reason == PaginationTerminationReason.LOOP_MIRROR_DETECTED
    assert pages == 2
    assert report.result_count == 20
    assert collector.recorded_offsets == [0, 20]


def test_edge_case_6_mid_pagination_error_preserves_accumulated_jobs() -> None:
    page_1 = JobCollectionResult(jobs=tuple(_make_job(f"1_{i}") for i in range(20)))
    page_2 = JobCollectionResult(
        jobs=(),
        errors=(
            CollectionError(
                category=CollectionErrorCategory.PROVIDER_ERROR,
                message="Temporary HTTP 500",
            ),
        ),
    )
    collector = ScriptedCollector([page_1, page_2])

    policy = PaginationPolicy(mode=CollectionMode.INCREMENTAL)
    runner = PaginatedSourceRunner(collector, policy, ceiling_generator=lambda: 10)

    report, reason, pages = runner.paginate(BASE_REQUEST)

    assert reason == PaginationTerminationReason.PROVIDER_ERROR_PRESERVED
    assert report.result_count == 20
    assert pages == 2


def test_edge_case_7_repeating_sponsored_ad_stops_when_no_organic_jobs() -> None:
    ad_job = _make_job("sponsored_ad_99")
    page_1_jobs = (ad_job, *(_make_job(f"1_{i}") for i in range(19)))
    page_1 = JobCollectionResult(jobs=page_1_jobs)
    page_2 = JobCollectionResult(jobs=(ad_job,))
    collector = ScriptedCollector([page_1, page_2])

    policy = PaginationPolicy(mode=CollectionMode.INCREMENTAL)
    runner = PaginatedSourceRunner(collector, policy, ceiling_generator=lambda: 10)

    report, reason, pages = runner.paginate(BASE_REQUEST)

    assert reason == PaginationTerminationReason.NO_ORGANIC_JOBS
    assert pages == 2
    assert report.result_count == 20


def test_edge_case_8_micro_breather_triggers_at_batch_milestone() -> None:
    pages = [
        JobCollectionResult(jobs=tuple(_make_job(f"{p}_{i}") for i in range(20)))
        for p in range(8)
    ]
    collector = ScriptedCollector(pages)
    recorded_delays: list[tuple[str, float]] = []

    policy = PaginationPolicy(
        mode=CollectionMode.INCREMENTAL,
        batch_milestone_interval=6,
    )
    pacing = PaginationPacing(
        page_jitter=lambda: 7.0,
        micro_breather_jitter=lambda: 25.0,
        sleep_fn=lambda d: recorded_delays.append(
            ("breather" if d == 25.0 else "page", d)
        ),
    )
    runner = PaginatedSourceRunner(
        collector,
        policy,
        ceiling_generator=lambda: 8,
        pacing=pacing,
    )

    report, reason, pages_crawled = runner.paginate(BASE_REQUEST)

    assert report.result_count == 160
    assert reason == PaginationTerminationReason.CEILING_REACHED
    assert pages_crawled == 8
    delays_only = [t[0] for t in recorded_delays]
    assert delays_only == [
        "page",
        "page",
        "page",
        "page",
        "page",
        "breather",
        "page",
    ]


def test_edge_case_9_vendor_slight_page_size_jitter_does_not_abort() -> None:
    page_1 = JobCollectionResult(jobs=tuple(_make_job(f"1_{i}") for i in range(17)))
    page_2 = JobCollectionResult(jobs=tuple(_make_job(f"2_{i}") for i in range(19)))
    page_3 = JobCollectionResult(jobs=())
    collector = ScriptedCollector([page_1, page_2, page_3])

    policy = PaginationPolicy(mode=CollectionMode.INCREMENTAL, sub_page_threshold=5)
    runner = PaginatedSourceRunner(collector, policy, ceiling_generator=lambda: 10)

    report, reason, pages = runner.paginate(BASE_REQUEST)

    assert reason == PaginationTerminationReason.EMPTY_PAGE_RETURNED
    assert pages == 3
    assert report.result_count == 36
