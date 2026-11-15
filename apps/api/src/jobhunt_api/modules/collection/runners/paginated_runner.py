"""Orchestrate bounded, human-paced multi-page collection for one job source."""

import inspect
from collections.abc import Callable, Container

from ..contracts import (
    CollectionError,
    CollectionErrorCategory,
    CollectionWarning,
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


def _invoke_jitter(jitter_fn: Callable[..., float], page: int) -> float:
    """Invoke either a 0-arg or 1-arg page-aware jitter callable."""
    try:
        sig = inspect.signature(jitter_fn)
        return jitter_fn(page) if len(sig.parameters) > 0 else jitter_fn()
    except (ValueError, TypeError):
        return jitter_fn()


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
        self,
        base_request: JobSearchRequest,
        *,
        known_job_ids: Container[str] | None = None,
    ) -> tuple[SourceSmokeReport, PaginationTerminationReason, int]:
        """Collect pages up to target ceiling or until early-exit invariant is met."""
        started_timer = self._monotonic_clock()
        accumulated_jobs: list[DiscoveredJobPosting] = []
        accumulated_errors: list[CollectionError] = []
        accumulated_warnings: list[CollectionWarning] = []
        seen_job_ids: set[str] = set()
        pages_crawled = 0
        consecutive_saturated_pages = 0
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
            except Exception as exc:
                if any(
                    term in str(exc).lower()
                    for term in ("429", "too many requests", "rate limit", "throttl")
                ):
                    final_reason = PaginationTerminationReason.THROTTLE_BACKOFF
                    accumulated_errors.append(
                        CollectionError(
                            category=CollectionErrorCategory.RATE_LIMITED,
                            message=f"{self.source_name.display_name} throttled (429).",
                            retryable=True,
                        )
                    )
                else:
                    final_reason = (
                        PaginationTerminationReason.PROVIDER_ERROR_PRESERVED
                    )
                break

            if page_result.errors:
                if any(
                    e.category is CollectionErrorCategory.RATE_LIMITED
                    for e in page_result.errors
                ):
                    final_reason = PaginationTerminationReason.THROTTLE_BACKOFF
                else:
                    final_reason = (
                        PaginationTerminationReason.PROVIDER_ERROR_PRESERVED
                    )
                accumulated_jobs.extend(page_result.jobs)
                accumulated_errors.extend(page_result.errors)
                accumulated_warnings.extend(page_result.warnings)
                pages_crawled += 1
                break

            jobs_on_page = page_result.jobs
            if not jobs_on_page:
                final_reason = PaginationTerminationReason.EMPTY_PAGE_RETURNED
                pages_crawled += 1
                break

            consecutive_saturated_pages = self._track_duplicate_saturation(
                jobs_on_page=jobs_on_page,
                known_job_ids=known_job_ids,
                current_consecutive=consecutive_saturated_pages,
            )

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

            accumulated_warnings.extend(page_result.warnings)
            pages_crawled += 1

            if (
                consecutive_saturated_pages
                >= self._policy.consecutive_saturated_pages_threshold
            ):
                final_reason = PaginationTerminationReason.DUPLICATE_SATURATION_REACHED
                break

            if len(jobs_on_page) < self._policy.sub_page_threshold:
                final_reason = PaginationTerminationReason.SUB_PAGE_THRESHOLD_REACHED
                break

        elapsed_seconds = self._monotonic_clock() - started_timer
        combined_result = JobCollectionResult(
            jobs=tuple(accumulated_jobs),
            errors=tuple(accumulated_errors),
            warnings=tuple(accumulated_warnings),
        )
        report = SourceSmokeReport.from_collection_result(
            search_request=base_request,
            source=self.source_name,
            elapsed_seconds=elapsed_seconds,
            result=combined_result,
        )
        return report, final_reason, pages_crawled

    def _track_duplicate_saturation(
        self,
        *,
        jobs_on_page: tuple[DiscoveredJobPosting, ...],
        known_job_ids: Container[str] | None,
        current_consecutive: int,
    ) -> int:
        """Count consecutive pages with historical duplicate ratio >= threshold."""
        if known_job_ids is None or len(jobs_on_page) < self._policy.sub_page_threshold:
            return 0

        dup_count = sum(1 for j in jobs_on_page if j.job_id in known_job_ids)
        dup_ratio = dup_count / len(jobs_on_page)
        if dup_ratio >= self._policy.duplicate_saturation_threshold:
            return current_consecutive + 1
        return 0

    def _apply_inter_page_delay(self, current_page: int) -> None:
        """Apply a micro-breather at batch milestones or Gaussian page-flip delay."""
        if current_page % self._policy.batch_milestone_interval == 0:
            breather = _invoke_jitter(self._micro_breather_jitter, current_page)
            if breather > 0.0:
                self._sleep_fn(breather)
        else:
            delay = _invoke_jitter(self._page_jitter, current_page)
            if delay > 0.0:
                self._sleep_fn(delay)
