"""Demonstrate Step 2: Deep Pagination Engine with Two-Tier Ceiling & Anti-Bot Protection."""

from datetime import UTC, datetime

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
from jobhunt_api.shared.jitter import (
    default_micro_breather_jitter,
    default_page_flip_jitter,
)
from pydantic import HttpUrl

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


class MockPagingCollector(JobSource):
    """Simulate paginated responses from a job provider."""

    def __init__(self, pages: list[JobCollectionResult]) -> None:
        self._pages = pages
        self.recorded_offsets: list[int] = []

    @property
    def source_name(self) -> JobSourceName:
        return JobSourceName.LINKEDIN

    def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
        self.recorded_offsets.append(search_request.offset)
        page_idx = search_request.offset // search_request.results_wanted
        if page_idx < len(self._pages):
            return self._pages[page_idx]
        return JobCollectionResult(jobs=())


def main() -> None:
    print("=" * 80)
    print(" STEP 2: DEEP PAGINATION ENGINE WITH TWO-TIER CEILING & ANTI-BOT PACING")
    print("=" * 80)

    # -------------------------------------------------------------------------
    # Invariant 1: Two-Tier Randomized Ceilings (Prevents Fixed-Page Fingerprinting)
    # -------------------------------------------------------------------------
    print("\n--- 1. Two-Tier Ceiling Randomization ---")
    bootstrap_policy = PaginationPolicy(mode=CollectionMode.BOOTSTRAP)
    incremental_policy = PaginationPolicy(mode=CollectionMode.INCREMENTAL)

    bootstrap_ceilings = [default_ceiling_generator(bootstrap_policy) for _ in range(20)]
    incremental_ceilings = [default_ceiling_generator(incremental_policy) for _ in range(20)]

    print(f"  Bootstrap ceilings sample (32-42 pages):    {bootstrap_ceilings[:8]}...")
    print(f"  Incremental ceilings sample (7-12 pages):   {incremental_ceilings[:8]}...")

    assert all(32 <= c <= 42 for c in bootstrap_ceilings), "Bootstrap ceilings outside [32, 42]"
    assert all(7 <= c <= 12 for c in incremental_ceilings), "Incremental ceilings outside [7, 12]"
    assert len(set(bootstrap_ceilings)) > 1, "Bootstrap ceilings must be randomized"
    assert len(set(incremental_ceilings)) > 1, "Incremental ceilings must be randomized"
    print("  [CHECK 1] Two-Tier Ceilings Randomized within Bounded Intervals -> PASS")

    # -------------------------------------------------------------------------
    # Invariant 2: Inter-Page Gaussian Jitter & Milestone Micro-Breather
    # -------------------------------------------------------------------------
    print("\n--- 2. Inter-Page Gaussian Jitter & Micro-Breather Pacing ---")
    recorded_delays: list[tuple[str, float]] = []

    def mock_sleep(d: float) -> None:
        delay_type = "micro-breather" if d >= 15.0 else "page-flip"
        print(f"  [{delay_type.upper()}] Pacing delay: {d:.2f}s")
        recorded_delays.append((delay_type, d))

    pages = [
        JobCollectionResult(jobs=tuple(_make_job(f"{p}_{i}") for i in range(20)))
        for p in range(8)
    ]
    collector = MockPagingCollector(pages)
    pacing = PaginationPacing(
        page_jitter=default_page_flip_jitter,
        micro_breather_jitter=default_micro_breather_jitter,
        sleep_fn=mock_sleep,
    )
    runner = PaginatedSourceRunner(
        collector,
        PaginationPolicy(mode=CollectionMode.INCREMENTAL, batch_milestone_interval=6),
        ceiling_generator=lambda: 8,
        pacing=pacing,
    )
    report, reason, pages_crawled = runner.paginate(BASE_REQUEST)

    print(f"  Crawled: {pages_crawled} pages | Accumulated: {report.result_count} jobs | Reason: {reason.value}")
    assert pages_crawled == 8
    assert report.result_count == 160
    assert reason == PaginationTerminationReason.CEILING_REACHED

    page_delays = [d for t, d in recorded_delays if t == "page-flip"]
    breathers = [d for t, d in recorded_delays if t == "micro-breather"]

    print(f"  Page-flip delays: {len(page_delays)} (all within [5.0s, 12.0s])")
    print(f"  Milestone micro-breathers: {len(breathers)} (at batch interval page 6, within [20.0s, 35.0s])")
    assert len(page_delays) == 6, f"Expected 6 page delays, got {len(page_delays)}"
    assert len(breathers) == 1, f"Expected 1 micro-breather at page 6, got {len(breathers)}"
    assert all(5.0 <= d <= 12.0 for d in page_delays)
    assert all(20.0 <= d <= 35.0 for d in breathers)
    print("  [CHECK 2] Human-Paced Gaussian Delays & Cloudflare-Reset Breathers -> PASS")

    # -------------------------------------------------------------------------
    # Invariant 3: Loop / Mirror Page Trap Detection (Indeed/Naukri Mirroring)
    # -------------------------------------------------------------------------
    print("\n--- 3. Anti-Bot Mirror Loop Detection ---")
    page_1_jobs = tuple(_make_job(f"mirror_{i}") for i in range(20))
    loop_collector = MockPagingCollector([
        JobCollectionResult(jobs=page_1_jobs),
        JobCollectionResult(jobs=page_1_jobs),  # Repeated page 1
    ])
    loop_runner = PaginatedSourceRunner(
        loop_collector,
        PaginationPolicy(mode=CollectionMode.INCREMENTAL),
        ceiling_generator=lambda: 10,
    )
    _, loop_reason, loop_pages = loop_runner.paginate(BASE_REQUEST)
    print(f"  Loop detected on page {loop_pages} -> Reason: {loop_reason.value}")
    assert loop_reason == PaginationTerminationReason.LOOP_MIRROR_DETECTED
    assert loop_pages == 2
    print("  [CHECK 3] Mirror Loop Trap Aborted Cleanly -> PASS")

    # -------------------------------------------------------------------------
    # Invariant 4: Sticky Sponsored Ad Early-Exit
    # -------------------------------------------------------------------------
    print("\n--- 4. Sticky Sponsored Ad Detection ---")
    ad_job = _make_job("sponsored_ad_pinned")
    ad_collector = MockPagingCollector([
        JobCollectionResult(jobs=(ad_job, *(_make_job(f"organic_{i}") for i in range(19)))),
        JobCollectionResult(jobs=(ad_job,)),  # Organic jobs finished, ad persists
    ])
    ad_runner = PaginatedSourceRunner(
        ad_collector,
        PaginationPolicy(mode=CollectionMode.INCREMENTAL),
        ceiling_generator=lambda: 10,
    )
    ad_report, ad_reason, ad_pages = ad_runner.paginate(BASE_REQUEST)
    print(f"  Non-organic page terminated on page {ad_pages} -> Reason: {ad_reason.value} | Jobs: {ad_report.result_count}")
    assert ad_reason == PaginationTerminationReason.NO_ORGANIC_JOBS
    assert ad_pages == 2
    assert ad_report.result_count == 20
    print("  [CHECK 4] Sticky Sponsored Ad Terminated Without Inflating Database -> PASS")

    # -------------------------------------------------------------------------
    # Invariant 5: Mid-Pagination Provider Failure Resilience
    # -------------------------------------------------------------------------
    print("\n--- 5. Mid-Pagination Fault Tolerance ---")
    fault_collector = MockPagingCollector([
        JobCollectionResult(jobs=tuple(_make_job(f"p1_{i}") for i in range(20))),
        JobCollectionResult(jobs=tuple(_make_job(f"p2_{i}") for i in range(20))),
        JobCollectionResult(
            jobs=(),
            errors=(
                CollectionError(
                    category=CollectionErrorCategory.PROVIDER_ERROR,
                    message="Provider rate limit 429",
                ),
            ),
        ),
    ])
    fault_runner = PaginatedSourceRunner(
        fault_collector,
        PaginationPolicy(mode=CollectionMode.INCREMENTAL),
        ceiling_generator=lambda: 10,
    )
    fault_report, fault_reason, fault_pages = fault_runner.paginate(BASE_REQUEST)
    print(f"  Failure on page {fault_pages} -> Reason: {fault_reason.value} | Preserved Jobs: {fault_report.result_count}")
    assert fault_reason == PaginationTerminationReason.PROVIDER_ERROR_PRESERVED
    assert fault_report.result_count == 40
    assert fault_pages == 3
    print("  [CHECK 5] Upstream 429/500 Preserved All Previously Accumulated Jobs -> PASS")

    print("\n" + "=" * 80)
    print(" STEP 2 VERIFICATION COMPLETE: ALL 5 INVARIANTS RIGOROUSLY SATISFIED!")
    print("=" * 80)


if __name__ == "__main__":
    main()
