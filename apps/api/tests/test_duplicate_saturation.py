"""Test suite for Step 3: Duplicate saturation early-exit circuit and fatigue pacing."""

from datetime import UTC, datetime
from time import perf_counter

from pydantic import HttpUrl

from jobhunt_api.modules.collection.contracts import (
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
)
from jobhunt_api.shared.jitter import (
    progressive_milestone_breather_jitter,
    progressive_page_flip_jitter,
)

BASE_REQUEST = JobSearchRequest(
    role="Backend Engineer",
    location="India",
    hours_old=24,
    results_wanted=20,
)


def _make_job(suffix: str) -> DiscoveredJobPosting:
    url = f"https://example.com/jobs/{suffix}"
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


def test_saturation_two_consecutive_pages_at_ninety_percent_trips_circuit() -> None:
    p1_jobs = tuple(_make_job(f"new_1_{i}") for i in range(20))

    known_p2 = tuple(_make_job(f"old_2_{i}") for i in range(18))
    fresh_p2 = tuple(_make_job(f"new_2_{i}") for i in range(2))
    p2_jobs = (*known_p2, *fresh_p2)

    known_p3 = tuple(_make_job(f"old_3_{i}") for i in range(19))
    fresh_p3 = tuple(_make_job(f"new_3_{i}") for i in range(1))
    p3_jobs = (*known_p3, *fresh_p3)

    p4_jobs = tuple(_make_job(f"unreached_{i}") for i in range(20))

    known_ids = {j.job_id for j in (*known_p2, *known_p3)}
    collector = ScriptedCollector(
        [
            JobCollectionResult(jobs=p1_jobs),
            JobCollectionResult(jobs=p2_jobs),
            JobCollectionResult(jobs=p3_jobs),
            JobCollectionResult(jobs=p4_jobs),
        ]
    )

    policy = PaginationPolicy(
        mode=CollectionMode.INCREMENTAL,
        duplicate_saturation_threshold=0.90,
        consecutive_saturated_pages_threshold=2,
    )
    runner = PaginatedSourceRunner(collector, policy, ceiling_generator=lambda: 10)

    report, reason, pages = runner.paginate(BASE_REQUEST, known_job_ids=known_ids)

    assert reason == PaginationTerminationReason.DUPLICATE_SATURATION_REACHED
    assert pages == 3
    assert collector.recorded_offsets == [0, 20, 40]
    assert report.result_count == 20 + 20 + 20


def test_saturation_false_alarm_drops_below_ninety_percent_resets_counter() -> None:
    p1 = JobCollectionResult(jobs=tuple(_make_job(f"1_{i}") for i in range(20)))

    old_p2 = tuple(_make_job(f"old_2_{i}") for i in range(18))
    p2 = JobCollectionResult(jobs=(*old_p2, *(_make_job(f"2_{i}") for i in range(2))))

    old_p3 = tuple(_make_job(f"old_3_{i}") for i in range(14))
    p3 = JobCollectionResult(jobs=(*old_p3, *(_make_job(f"3_{i}") for i in range(6))))

    p4 = JobCollectionResult(jobs=())

    known_ids = {j.job_id for j in (*old_p2, *old_p3)}
    collector = ScriptedCollector([p1, p2, p3, p4])
    policy = PaginationPolicy(
        mode=CollectionMode.INCREMENTAL,
        duplicate_saturation_threshold=0.90,
    )
    runner = PaginatedSourceRunner(collector, policy, ceiling_generator=lambda: 10)

    report, reason, pages = runner.paginate(BASE_REQUEST, known_job_ids=known_ids)

    assert reason == PaginationTerminationReason.EMPTY_PAGE_RETURNED
    assert pages == 4
    assert collector.recorded_offsets == [0, 20, 40, 60]
    assert report.result_count == 60


def test_saturation_sub_page_threshold_does_not_trip_saturation() -> None:
    p1 = JobCollectionResult(jobs=tuple(_make_job(f"1_{i}") for i in range(20)))
    old_jobs = tuple(_make_job(f"old_{i}") for i in range(2))
    p2 = JobCollectionResult(jobs=old_jobs)
    known_ids = {j.job_id for j in old_jobs}

    collector = ScriptedCollector([p1, p2])
    policy = PaginationPolicy(
        mode=CollectionMode.INCREMENTAL,
        sub_page_threshold=5,
        duplicate_saturation_threshold=0.90,
    )
    runner = PaginatedSourceRunner(collector, policy, ceiling_generator=lambda: 10)

    report, reason, pages = runner.paginate(BASE_REQUEST, known_job_ids=known_ids)

    assert reason == PaginationTerminationReason.SUB_PAGE_THRESHOLD_REACHED
    assert pages == 2
    assert report.result_count == 22


def test_saturation_cold_start_empty_known_ids_works_normally() -> None:
    pages = [
        JobCollectionResult(jobs=tuple(_make_job(f"{p}_{i}") for i in range(20)))
        for p in range(3)
    ]
    pages.append(JobCollectionResult(jobs=()))
    collector = ScriptedCollector(pages)
    policy = PaginationPolicy(mode=CollectionMode.INCREMENTAL)
    runner = PaginatedSourceRunner(collector, policy, ceiling_generator=lambda: 10)

    report, reason, pages_crawled = runner.paginate(BASE_REQUEST, known_job_ids=None)

    assert reason == PaginationTerminationReason.EMPTY_PAGE_RETURNED
    assert pages_crawled == 4
    assert report.result_count == 60


def test_saturation_immediate_duplicate_stream_stops_after_two_pages() -> None:
    old_jobs_1 = tuple(_make_job(f"old1_{i}") for i in range(20))
    old_jobs_2 = tuple(_make_job(f"old2_{i}") for i in range(20))
    known_ids = {j.job_id for j in (*old_jobs_1, *old_jobs_2)}

    collector = ScriptedCollector(
        [
            JobCollectionResult(jobs=old_jobs_1),
            JobCollectionResult(jobs=old_jobs_2),
            JobCollectionResult(
                jobs=tuple(_make_job(f"unreached_{i}") for i in range(20))
            ),
        ]
    )
    policy = PaginationPolicy(mode=CollectionMode.INCREMENTAL)
    runner = PaginatedSourceRunner(collector, policy, ceiling_generator=lambda: 10)

    report, reason, pages = runner.paginate(BASE_REQUEST, known_job_ids=known_ids)

    assert reason == PaginationTerminationReason.DUPLICATE_SATURATION_REACHED
    assert pages == 2
    assert collector.recorded_offsets == [0, 20]
    assert report.result_count == 40


def test_progressive_fatigue_pacing_and_argument_passing() -> None:
    recorded_pages: list[int] = []

    def mock_page_jitter(p: int) -> float:
        recorded_pages.append(p)
        return 1.0

    pages = [
        JobCollectionResult(jobs=tuple(_make_job(f"{p}_{i}") for i in range(20)))
        for p in range(4)
    ]
    collector = ScriptedCollector(pages)
    pacing = PaginationPacing(page_jitter=mock_page_jitter)
    policy = PaginationPolicy(
        mode=CollectionMode.INCREMENTAL,
        batch_milestone_interval=10,
    )
    runner = PaginatedSourceRunner(
        collector,
        policy,
        ceiling_generator=lambda: 4,
        pacing=pacing,
    )

    report, reason, pages_crawled = runner.paginate(BASE_REQUEST)

    assert pages_crawled == 4
    assert recorded_pages == [1, 2, 3]
    assert reason == PaginationTerminationReason.CEILING_REACHED
    assert report.result_count == 80


def test_progressive_jitter_generators_bounds() -> None:
    for _ in range(20):
        t1 = progressive_page_flip_jitter(page=3)
        assert 5.0 <= t1 <= 10.0

        t2 = progressive_page_flip_jitter(page=8)
        assert 7.0 <= t2 <= 14.0

        t3 = progressive_page_flip_jitter(page=15)
        assert 12.0 <= t3 <= 22.0

        b1 = progressive_milestone_breather_jitter(page=6)
        assert 20.0 <= b1 <= 35.0

        b2 = progressive_milestone_breather_jitter(page=12)
        assert 35.0 <= b2 <= 55.0


def test_saturation_with_non_standard_vendor_page_sizes() -> None:
    known_1 = tuple(_make_job(f"var_old1_{i}") for i in range(16))
    fresh_1 = (_make_job("var_fresh1_0"),)
    page_1 = JobCollectionResult(jobs=(*known_1, *fresh_1))

    known_2 = tuple(_make_job(f"var_old2_{i}") for i in range(17))
    fresh_2 = (_make_job("var_fresh2_0"),)
    page_2 = JobCollectionResult(jobs=(*known_2, *fresh_2))

    known_ids = {j.job_id for j in (*known_1, *known_2)}
    collector = ScriptedCollector([page_1, page_2])
    policy = PaginationPolicy(
        mode=CollectionMode.INCREMENTAL,
        duplicate_saturation_threshold=0.90,
    )
    runner = PaginatedSourceRunner(collector, policy, ceiling_generator=lambda: 10)

    report, reason, pages = runner.paginate(BASE_REQUEST, known_job_ids=known_ids)

    assert reason == PaginationTerminationReason.DUPLICATE_SATURATION_REACHED
    assert pages == 2
    assert report.result_count == 35


def test_saturation_performance_with_one_hundred_thousand_known_ids() -> None:
    huge_known_ids = {f"linkedin:{i:064x}" for i in range(100_000)}

    page_1_jobs = tuple(_make_job(f"perf1_{i}") for i in range(20))
    for j in page_1_jobs[:18]:
        huge_known_ids.add(j.job_id)

    page_2_jobs = tuple(_make_job(f"perf2_{i}") for i in range(20))
    for j in page_2_jobs[:18]:
        huge_known_ids.add(j.job_id)

    page_1 = JobCollectionResult(jobs=page_1_jobs)
    page_2 = JobCollectionResult(jobs=page_2_jobs)
    collector = ScriptedCollector([page_1, page_2])
    policy = PaginationPolicy(mode=CollectionMode.INCREMENTAL)
    runner = PaginatedSourceRunner(collector, policy, ceiling_generator=lambda: 10)

    start = perf_counter()
    report, reason, pages = runner.paginate(BASE_REQUEST, known_job_ids=huge_known_ids)
    elapsed_ms = (perf_counter() - start) * 1000

    assert reason == PaginationTerminationReason.DUPLICATE_SATURATION_REACHED
    assert pages == 2
    assert report.result_count == 40
    assert elapsed_ms < 50.0
