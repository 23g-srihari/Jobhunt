"""Controlled multi-source smoke runner; no scheduler or durable crawl state."""

from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from time import perf_counter

from ..adapters.jobspy.indeed.collector import IndeedJobCollector
from ..adapters.jobspy.linkedin.collector import LinkedInJobCollector
from ..adapters.jobspy.naukri.collector import NaukriJobCollector
from ..contracts import (
    CollectionError,
    CollectionErrorCategory,
    JobCollectionResult,
    JobSearchRequest,
)
from ..job_source import JobSource
from .reporting import SmokeRunReport, SourceSmokeReport

CollectionClock = Callable[[], datetime]
MonotonicClock = Callable[[], float]


class SourceSmokeRunner:
    """Run one role across distinct sources with bounded concurrency."""

    def __init__(
        self,
        collectors: Sequence[JobSource],
        *,
        collection_clock: CollectionClock | None = None,
        monotonic_clock: MonotonicClock = perf_counter,
    ) -> None:
        """Accept collectors explicitly; one worker per distinct source is the limit."""

        self._collectors = tuple(collectors)
        self._collection_clock = collection_clock or (lambda: datetime.now(UTC))
        self._monotonic_clock = monotonic_clock
        source_names = [collector.source_name for collector in self._collectors]
        if not self._collectors:
            raise ValueError("At least one source collector is required.")
        if len(source_names) != len(set(source_names)):
            raise ValueError("Smoke collectors must represent distinct sources.")

    def run(self, search_request: JobSearchRequest) -> SmokeRunReport:
        """Return all source outcomes while preserving source-specific failures."""

        started_at = self._collection_clock()
        started_timer = self._monotonic_clock()
        max_workers = len(self._collectors)
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            source_reports = tuple(
                executor.map(
                    lambda collector: self._collect_source(collector, search_request),
                    self._collectors,
                )
            )
        return SmokeRunReport(
            started_at=started_at,
            elapsed_seconds=round(self._monotonic_clock() - started_timer, 3),
            source_reports=source_reports,
        )

    def _collect_source(
        self, collector: JobSource, search_request: JobSearchRequest
    ) -> SourceSmokeReport:
        """Return one report even if a collector violates its error-result contract."""

        started_timer = self._monotonic_clock()
        try:
            result = collector.collect_jobs(search_request)
        except Exception:
            result = JobCollectionResult(
                errors=(
                    CollectionError(
                        category=CollectionErrorCategory.ADAPTER_ERROR,
                        message=(
                            f"{collector.source_name.display_name} smoke collection "
                            "failed unexpectedly."
                        ),
                    ),
                )
            )
        elapsed_seconds = self._monotonic_clock() - started_timer
        return SourceSmokeReport.from_collection_result(
            search_request=search_request,
            source=collector.source_name,
            elapsed_seconds=elapsed_seconds,
            result=result,
        )


def build_default_smoke_runner() -> SourceSmokeRunner:
    """Compose exactly the three approved JobSpy sources for manual smoke runs."""

    return SourceSmokeRunner(
        collectors=(
            LinkedInJobCollector(),
            IndeedJobCollector(),
            NaukriJobCollector(),
        )
    )


def build_role_smoke_report(
    runner: SourceSmokeRunner,
    role: str,
    *,
    location: str,
    hours_old: int,
    results_wanted: int,
    fetch_descriptions: bool = False,
) -> SmokeRunReport:
    """Execute one bounded role request with explicit description enrichment."""

    search_request = JobSearchRequest(
        role=role,
        location=location,
        hours_old=hours_old,
        results_wanted=results_wanted,
        fetch_descriptions=fetch_descriptions,
    )
    return runner.run(search_request)
