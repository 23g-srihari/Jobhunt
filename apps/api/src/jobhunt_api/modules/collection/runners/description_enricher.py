"""Background human-paced description enricher for discovered job postings."""

import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from time import monotonic

from pydantic import BaseModel, Field

from ..contracts import JobSourceName
from ..job_source import JobDescriptionFetcher
from ..observability import LogEvent, LogEventBroadcaster
from ..storage import JobHuntRepository

_DEFAULT_MIN_JITTER_SECONDS = 2.0
_DEFAULT_MAX_JITTER_SECONDS = 4.0


class EnrichmentRunReport(BaseModel):
    """Execution summary of a description enrichment pass."""

    total_checked: int = Field(default=0, ge=0)
    enriched_count: int = Field(default=0, ge=0)
    unavailable_count: int = Field(default=0, ge=0)
    failed_count: int = Field(default=0, ge=0)
    duration_seconds: float = Field(default=0.0, ge=0.0)


def default_enricher_jitter() -> float:
    """Return an unpredictable human-like reading pause."""
    return random.uniform(_DEFAULT_MIN_JITTER_SECONDS, _DEFAULT_MAX_JITTER_SECONDS)


@dataclass(frozen=True, slots=True)
class EnricherPacing:
    """Configurable pacing and timing hooks for description enrichment."""

    jitter_fn: Callable[[], float] | None = None
    sleep_fn: Callable[[float], None] | None = None
    clock_fn: Callable[[], float] = monotonic


class JobDescriptionEnricher:
    """Enrich discovered jobs with full descriptions using human reading pauses."""

    def __init__(
        self,
        *,
        repository: JobHuntRepository,
        fetcher: JobDescriptionFetcher,
        pacing: EnricherPacing | None = None,
        broadcaster: LogEventBroadcaster | None = None,
    ) -> None:
        pacing_cfg = pacing or EnricherPacing()
        self._repo = repository
        self._fetcher = fetcher
        self._jitter_fn = pacing_cfg.jitter_fn or default_enricher_jitter
        self._sleep_fn = pacing_cfg.sleep_fn or time.sleep
        self._clock_fn = pacing_cfg.clock_fn
        self._broadcaster = broadcaster

    def enrich_pending_jobs(
        self,
        *,
        limit: int | None = None,
        batch_size: int = 10,
    ) -> EnrichmentRunReport:
        """Enrich all or bounded jobs that are missing full descriptions."""
        start_ts = self._clock_fn()
        total_checked = 0
        enriched_count = 0
        unavailable_count = 0
        failed_count = 0
        seen_job_ids: set[str] = set()

        while True:
            remaining = (limit - total_checked) if limit is not None else batch_size
            if remaining <= 0:
                break

            current_chunk_size = min(batch_size, remaining)
            all_pending = self._repo.get_pending_description_jobs(
                limit=current_chunk_size * 2
            )
            jobs_to_enrich = [
                j for j in all_pending if str(j["job_id"]) not in seen_job_ids
            ][:current_chunk_size]

            if not jobs_to_enrich:
                break

            for job in jobs_to_enrich:
                job_id = str(job["job_id"])
                seen_job_ids.add(job_id)

                if total_checked > 0:
                    delay = self._jitter_fn()
                    if delay > 0.0:
                        self._sleep_fn(delay)

                outcome = self._enrich_single_job(job)
                total_checked += 1

                if outcome == "enriched":
                    enriched_count += 1
                elif outcome == "unavailable":
                    unavailable_count += 1
                else:
                    failed_count += 1

        duration = round(self._clock_fn() - start_ts, 2)
        return EnrichmentRunReport(
            total_checked=total_checked,
            enriched_count=enriched_count,
            unavailable_count=unavailable_count,
            failed_count=failed_count,
            duration_seconds=duration,
        )

    def _enrich_single_job(self, job: dict[str, object]) -> str:
        job_id = str(job["job_id"])
        source_str = str(job["source"])
        job_link = str(job["job_link"])
        role = str(job.get("role", "Unknown Role"))

        try:
            source = JobSourceName(source_str)
            description = self._fetcher.fetch_description(source, job_link)
            if description:
                self._repo.update_job_description(
                    job_id, description, status="ENRICHED"
                )
                self._emit_log(
                    "INFO",
                    f"Enriched {source.display_name} job '{role}' "
                    f"({len(description)} chars).",
                )
                return "enriched"

            self._repo.update_job_description(job_id, None, status="UNAVAILABLE")
            self._emit_log(
                "WARN",
                f"Job '{role}' expired or unavailable. Marked UNAVAILABLE.",
            )
            return "unavailable"
        except Exception as exc:
            self._emit_log("ERROR", f"Enrichment error for job '{role}': {exc}")
            return "failed"

    def _emit_log(self, level: str, message: str) -> None:
        if self._broadcaster:
            self._broadcaster.publish(
                LogEvent(
                    source="ENRICHER",
                    level=level,
                    message=message,
                )
            )
        self._repo.save_log(level=level, source="ENRICHER", message=message)
