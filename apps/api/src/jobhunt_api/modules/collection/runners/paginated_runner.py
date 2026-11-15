"""Orchestrate bounded, human-paced multi-page collection for one job source."""

from collections.abc import Callable

from ..contracts import (
    DiscoveredJobPosting,
    JobCollectionResult,
    JobSearchRequest,
    JobSourceName,
)
from ..job_source import JobSource
from .pagination_policy import (
    PaginationPacing,
    PaginationPolicy,
    PaginationTerminationReason,
    default_ceiling_generator,
)
from .reporting import SourceSmokeReport


class PaginatedSourceRunner:
    """Execute bounded multi-page crawling with loop detection and micro-breathers."""

    def __init__(
        self,
        collector: JobSource,
        policy: PaginationPolicy,
        *,
        ceiling_generator: Callable[[], int] | None = None,
        pacing: PaginationPacing | None = None,
    ) -> None:
        pacing_config = pacing or PaginationPacing()
        self._collector = collector
        self._policy = policy
        self._ceiling = (
            ceiling_generator()
            if ceiling_generator is not None
            else default_ceiling_generator(policy)
        )
        self._page_jitter = pacing_config.page_jitter or (lambda: 0.0)
        self._micro_breather_jitter = pacing_config.micro_breather_jitter or (
            lambda: 0.0
        )
        self._sleep_fn = pacing_config.sleep_fn or (lambda _delay: None)
        self._monotonic_clock = pacing_config.monotonic_clock

    @property
    def source_name(self) -> JobSourceName:
        return self._collector.source_name

    @property
    def target_ceiling(self) -> int:
        return self._ceiling

    def paginate(
        self, base_request: JobSearchRequest
    ) -> tuple[SourceSmokeReport, PaginationTerminationReason, int]:
        """Collect pages up to target ceiling or until early-exit invariant is met."""
        started_timer = self._monotonic_clock()
        accumulated_jobs: list[DiscoveredJobPosting] = []
        seen_job_ids: set[str] = set()
        pages_crawled = 0
        final_reason = PaginationTerminationReason.CEILING_REACHED

        for page in range(self._ceiling):
            page_request = base_request.model_copy(
                update={
                    "offset": page * self._policy.page_size,
                    "results_wanted": self._policy.page_size,
                }
            )

            if page > 0:
                self._apply_inter_page_delay(page)

            try:
                page_result = self._collector.collect_jobs(page_request)
            except Exception:
                final_reason = PaginationTerminationReason.PROVIDER_ERROR_PRESERVED
                break

            if page_result.errors:
                final_reason = PaginationTerminationReason.PROVIDER_ERROR_PRESERVED
                accumulated_jobs.extend(page_result.jobs)
                pages_crawled += 1
                break

            jobs_on_page = page_result.jobs
            if not jobs_on_page:
                final_reason = PaginationTerminationReason.EMPTY_PAGE_RETURNED
                pages_crawled += 1
                break

            organic_jobs = [j for j in jobs_on_page if j.job_id not in seen_job_ids]
            if not organic_jobs:
                final_reason = (
                    PaginationTerminationReason.LOOP_MIRROR_DETECTED
                    if len(jobs_on_page) >= self._policy.page_size
                    else PaginationTerminationReason.NO_ORGANIC_JOBS
                )
                pages_crawled += 1
                break

            for job in organic_jobs:
                seen_job_ids.add(job.job_id)
                accumulated_jobs.append(job)

            pages_crawled += 1

            if len(jobs_on_page) < self._policy.sub_page_threshold:
                final_reason = PaginationTerminationReason.SUB_PAGE_THRESHOLD_REACHED
                break

        elapsed_seconds = self._monotonic_clock() - started_timer
        combined_result = JobCollectionResult(jobs=tuple(accumulated_jobs))
        report = SourceSmokeReport.from_collection_result(
            search_request=base_request,
            source=self.source_name,
            elapsed_seconds=elapsed_seconds,
            result=combined_result,
        )
        return report, final_reason, pages_crawled

    def _apply_inter_page_delay(self, current_page: int) -> None:
        """Apply a micro-breather at batch milestones or Gaussian page-flip delay."""
        if current_page % self._policy.batch_milestone_interval == 0:
            breather = self._micro_breather_jitter()
            if breather > 0.0:
                self._sleep_fn(breather)
        else:
            delay = self._page_jitter()
            if delay > 0.0:
                self._sleep_fn(delay)
