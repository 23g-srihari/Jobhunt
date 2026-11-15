"""Controlled sequential multi-source runner with polite breathers."""

import time
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from time import perf_counter

from ..contracts import (
    CollectionError,
    CollectionErrorCategory,
    JobCollectionResult,
    JobSearchRequest,
    JobSourceName,
)
from ..job_source import JobSource
from .reporting import SmokeRunReport, SourceSmokeReport

CollectionClock = Callable[[], datetime]
MonotonicClock = Callable[[], float]
SleepFunction = Callable[[float], None]
JitterGenerator = Callable[[], float]


class SourceSmokeRunner:
    """Run one search request sequentially across sources with polite breathers."""

    def __init__(
        self,
        collectors: Sequence[JobSource],
        *,
        collection_clock: CollectionClock | None = None,
        monotonic_clock: MonotonicClock = perf_counter,
        sleep_fn: SleepFunction = time.sleep,
        breather_jitter: JitterGenerator | float = 0.0,
    ) -> None:
        self._collectors = tuple(collectors)
        self._collection_clock = collection_clock or (lambda: datetime.now(UTC))
        self._monotonic_clock = monotonic_clock
        self._sleep_fn = sleep_fn
        if callable(breather_jitter):
            self._breather_jitter = breather_jitter
        else:
            self._breather_jitter = lambda: float(breather_jitter)
        source_names = [collector.source_name for collector in self._collectors]
        if not self._collectors:
            raise ValueError("At least one source collector is required.")
        if len(source_names) != len(set(source_names)):
            raise ValueError("Smoke collectors must represent distinct sources.")

    def run(
        self,
        search_request: JobSearchRequest,
        *,
        sources: frozenset[JobSourceName] | None = None,
    ) -> SmokeRunReport:
        """Run all selected sources for one search request."""
        selected_collectors = self._select_collectors(sources)
        requests = {
            collector.source_name: search_request for collector in selected_collectors
        }
        return self.run_requests(requests)

    def run_requests(
        self,
        requests: Mapping[JobSourceName, JobSearchRequest],
    ) -> SmokeRunReport:
        """Run each requested source sequentially with a breather between sources."""
        selected_collectors = tuple(
            collector
            for collector in self._collectors
            if collector.source_name in requests
        )
        started_at = self._collection_clock()
        started_timer = self._monotonic_clock()
        reports: list[SourceSmokeReport] = []

        for index, collector in enumerate(selected_collectors):
            if index > 0:
                delay = self._breather_jitter()
                if delay > 0.0:
                    self._sleep_fn(delay)
            report = self._collect_source(collector, requests[collector.source_name])
            reports.append(report)

        return SmokeRunReport(
            started_at=started_at,
            elapsed_seconds=round(self._monotonic_clock() - started_timer, 3),
            source_reports=tuple(reports),
        )

    def _select_collectors(
        self,
        sources: frozenset[JobSourceName] | None,
    ) -> tuple[JobSource, ...]:
        if sources is None:
            return self._collectors
        return tuple(
            collector
            for collector in self._collectors
            if collector.source_name in sources
        )

    def _collect_source(
        self, collector: JobSource, search_request: JobSearchRequest
    ) -> SourceSmokeReport:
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


def build_default_smoke_runner(
    breather_jitter: JitterGenerator | float | None = None,
) -> SourceSmokeRunner:
    """Compose the three approved JobSpy sources for sequential runs."""
    from ....shared.jitter import default_platform_breather_jitter
    from ..adapters.jobspy.indeed.collector import IndeedJobCollector
    from ..adapters.jobspy.linkedin.collector import LinkedInJobCollector
    from ..adapters.jobspy.naukri.collector import NaukriJobCollector

    active_jitter = (
        breather_jitter
        if breather_jitter is not None
        else default_platform_breather_jitter
    )
    return SourceSmokeRunner(
        collectors=(
            LinkedInJobCollector(),
            IndeedJobCollector(),
            NaukriJobCollector(),
        ),
        breather_jitter=active_jitter,
    )


def build_role_smoke_report(
    runner: SourceSmokeRunner,
    search_request: JobSearchRequest,
) -> SmokeRunReport:
    return runner.run(search_request)
