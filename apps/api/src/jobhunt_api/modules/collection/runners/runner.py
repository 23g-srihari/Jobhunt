"""Sequential, fail-safe collection runner with Gaussian platform breathers."""

from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from time import perf_counter

from ....shared.jitter import JitterGenerator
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


class SourceSmokeRunner:
    """Execute smoke searches strictly sequentially with human platform breathers."""

    def __init__(
        self,
        collectors: Sequence[JobSource],
        *,
        sleep_fn: Callable[[float], None] | None = None,
        monotonic_clock: Callable[[], float] = perf_counter,
        collection_clock: CollectionClock | None = None,
        breather_jitter: JitterGenerator | float = 0.0,
    ) -> None:
        self._collectors = tuple(collectors)
        if not self._collectors:
            raise ValueError("At least one source collector is required.")
        source_names = [collector.source_name for collector in self._collectors]
        if len(source_names) != len(set(source_names)):
            raise ValueError("Smoke collectors must represent distinct sources.")

        self._sleep_fn = sleep_fn or (lambda _delay: None)
        self._monotonic_clock = monotonic_clock
        self._collection_clock = collection_clock or (lambda: datetime.now(UTC))
        self._breather_jitter = (
            breather_jitter
            if callable(breather_jitter)
            else (lambda: float(breather_jitter))
        )

    @property
    def collectors(self) -> tuple[JobSource, ...]:
        return self._collectors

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
                self._apply_platform_breather()
            report = self._run_single_source(collector, requests[collector.source_name])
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

    def _apply_platform_breather(self) -> None:
        """Apply an unpredictable Gaussian breather between separate platforms."""
        delay = self._breather_jitter()
        if delay > 0.0:
            self._sleep_fn(delay)

    def _run_single_source(
        self, collector: JobSource, search_request: JobSearchRequest
    ) -> SourceSmokeReport:
        """Collect one source inside a fail-safe boundary."""
        started_timer = self._monotonic_clock()
        try:
            result = collector.collect_jobs(search_request)
        except Exception as exc:
            result = JobCollectionResult(
                errors=(
                    CollectionError(
                        category=CollectionErrorCategory.ADAPTER_ERROR,
                        message=(
                            f"{collector.source_name.display_name} smoke collection "
                            f"failed unexpectedly [{exc.__class__.__name__}]."
                        ),
                    ),
                ),
            )
        except BaseException as exc:
            result = JobCollectionResult(
                errors=(
                    CollectionError(
                        category=CollectionErrorCategory.ADAPTER_ERROR,
                        message=(
                            f"{collector.source_name.display_name} smoke collection "
                            f"failed unexpectedly [{exc.__class__.__name__}]."
                        ),
                    ),
                ),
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
    user_agent: str | None = None,
) -> SourceSmokeRunner:
    """Compose the three approved JobSpy sources for sequential runs."""
    from ....shared.jitter import default_platform_breather_jitter
    from ..adapters.jobspy.indeed.collector import IndeedJobCollector
    from ..adapters.jobspy.linkedin.collector import LinkedInJobCollector
    from ..adapters.jobspy.naukri.collector import NaukriJobCollector
    from .browser_headers import build_browser_profile

    active_jitter = (
        breather_jitter
        if breather_jitter is not None
        else default_platform_breather_jitter
    )
    active_ua = user_agent or build_browser_profile().user_agent
    return SourceSmokeRunner(
        collectors=(
            LinkedInJobCollector(user_agent=active_ua),
            IndeedJobCollector(user_agent=active_ua),
            NaukriJobCollector(user_agent=active_ua),
        ),
        breather_jitter=active_jitter,
    )


def build_role_smoke_report(
    runner: SourceSmokeRunner,
    search_request: JobSearchRequest,
) -> SmokeRunReport:
    return runner.run(search_request)
