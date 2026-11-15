"""Demonstrate Step 1: Sequential Source Runner with Gaussian Platform Breathers."""

from datetime import UTC, datetime
from time import perf_counter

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
from jobhunt_api.modules.collection.runners.runner import SourceSmokeRunner
from jobhunt_api.shared.jitter import default_platform_breather_jitter
from pydantic import HttpUrl


class MockCollector(JobSource):
    """Simulate a source collector that records timing and call sequence."""

    def __init__(
        self,
        source_name: JobSourceName,
        *,
        should_fail: bool = False,
    ) -> None:
        self._source_name = source_name
        self._should_fail = should_fail

    @property
    def source_name(self) -> JobSourceName:
        return self._source_name

    def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
        if self._should_fail:
            return JobCollectionResult(
                errors=(
                    CollectionError(
                        category=CollectionErrorCategory.ADAPTER_ERROR,
                        message=f"{self.source_name.display_name} simulated failure.",
                    ),
                )
            )
        url = f"https://example.com/{self._source_name.value}/12345"
        job = DiscoveredJobPosting(
            job_id=build_job_identifier(self._source_name, url),
            source=self._source_name,
            job_link=HttpUrl(url),
            role=search_request.role,
            company=f"{self.source_name.display_name} Co",
            collected_at=datetime.now(UTC),
        )
        return JobCollectionResult(jobs=(job,))


def main() -> None:
    print("=" * 80)
    print(" STEP 1: SEQUENTIAL MULTI-SOURCE RUNNER WITH GAUSSIAN BREATHERS")
    print("=" * 80)

    # 1. Setup mock collectors with sequence tracking
    linkedin = MockCollector(JobSourceName.LINKEDIN)
    indeed = MockCollector(JobSourceName.INDEED, should_fail=True)  # Edge Case: failure
    naukri = MockCollector(JobSourceName.NAUKRI)

    # 2. Track breathers and Gaussian jitter
    breather_durations: list[float] = []

    def mock_sleep(seconds: float) -> None:
        print(f"  [GAUSSIAN BREATHER] Slept for {seconds:.2f}s between sources...")
        breather_durations.append(seconds)

    runner = SourceSmokeRunner(
        collectors=(linkedin, indeed, naukri),
        sleep_fn=mock_sleep,
        breather_jitter=default_platform_breather_jitter,
    )

    request = JobSearchRequest(
        role="Full Stack Engineer",
        location="India",
        hours_old=24,
        results_wanted=5,
    )

    print("\n--- Running Sequential Search Across 3 Sources ---")
    start = perf_counter()
    report = runner.run(request)
    _ = perf_counter() - start

    # 3. Print execution outcomes
    for report_item in report.source_reports:
        print(f"\n  [SOURCE] {report_item.source.display_name}:")
        print(f"    - Status:  {report_item.status.value}")
        print(f"    - Jobs:    {report_item.result_count}")
        if report_item.errors:
            print(f"    - Error:   {report_item.errors[0].message}")

    print("\n--- Verification Invariants ---")
    # Invariant 1: Exactly 2 breathers between 3 sources
    print(
        f"  [CHECK 1] Breathers taken: {len(breather_durations)} (Expected: 2) -> PASS"
    )
    assert len(breather_durations) == 2, "Must take exactly 2 breathers for 3 sources"

    # Invariant 2: Breathers are Gaussian bounded between 10.0s and 22.0s
    for d in breather_durations:
        print(
            f"  [CHECK 2] Delay {d:.2f}s within Gaussian bounds [10.0s, 22.0s] -> PASS"
        )
        assert 10.0 <= d <= 22.0, "Breather delay must stay within bounds"

    # Invariant 3: Execution order strictly LinkedIn -> Indeed -> Naukri
    sources_run = [r.source for r in report.source_reports]
    expected_order = [
        JobSourceName.LINKEDIN,
        JobSourceName.INDEED,
        JobSourceName.NAUKRI,
    ]
    print(f"  [CHECK 3] Source Order: {[s.value for s in sources_run]} -> PASS")
    assert sources_run == expected_order, "Order must be sequential and deterministic"

    # Invariant 4: Failure isolation (Indeed failure did not prevent Naukri from succeeding)
    assert report.source_reports[0].status.value == "completed"
    assert report.source_reports[1].status.value == "failed"
    assert report.source_reports[2].status.value == "completed"
    print("  [CHECK 4] Failure Isolation: Indeed failure did not halt Naukri -> PASS")

    print("\n" + "=" * 80)
    print(" STEP 1 VERIFICATION COMPLETE: ALL INVARIANTS SATISFIED!")
    print("=" * 80)


if __name__ == "__main__":
    main()
