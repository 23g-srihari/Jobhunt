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
        should_stop: Callable[[], bool] | None = None,
    ) -> EnrichmentRunReport:
        """Enrich all or bounded jobs missing descriptions unless stopped."""
        start_ts = self._clock_fn()
        counts = {"checked": 0, "enriched": 0, "unavailable": 0, "failed": 0}
        seen_job_ids: set[str] = set()
        stopped_early = False

        while not (should_stop and should_stop()):
            remaining = (limit - counts["checked"]) if limit is not None else batch_size
            if remaining <= 0:
                break
            chunk_size = min(batch_size, remaining)
            pending = self._repo.get_pending_description_jobs(limit=chunk_size * 2)
            batch = [j for j in pending if str(j["job_id"]) not in seen_job_ids][
                :chunk_size
            ]
            if not batch:
                break
            for job in batch:
                if should_stop and should_stop():
                    stopped_early = True
                    break
                seen_job_ids.add(str(job["job_id"]))
                if counts["checked"] > 0 and not self._wait_with_stop(should_stop):
                    stopped_early = True
                    break
                outcome = self._enrich_single_job(job)
                counts["checked"] += 1
                counts[outcome] += 1
            if stopped_early:
                break

        if should_stop and should_stop() and counts["checked"] > 0:
            stopped_early = True

        report = EnrichmentRunReport(
            total_checked=counts["checked"],
            enriched_count=counts["enriched"],
            unavailable_count=counts["unavailable"],
            failed_count=counts["failed"],
            duration_seconds=round(self._clock_fn() - start_ts, 2),
        )
        self._emit_summary(report, stopped_early=stopped_early)
        return report

    def _emit_summary(
        self, report: EnrichmentRunReport, *, stopped_early: bool = False
    ) -> None:
        if report.total_checked == 0:
            return
        lvl = "WARNING" if report.failed_count > 0 or stopped_early else "INFO"
        stop_note = ", interrupted early" if stopped_early else ""
        self._emit_log(
            lvl,
            f"Enriched pass summary ({report.duration_seconds}s{stop_note}): "
            f"{report.total_checked} checked ({report.enriched_count} enriched, "
            f"{report.unavailable_count} unavailable, {report.failed_count} failed).",
        )

    def _wait_with_stop(self, should_stop: Callable[[], bool] | None) -> bool:
        delay = self._jitter_fn()
        if delay <= 0.0:
            return not (should_stop and should_stop())
        if self._sleep_fn is time.sleep and should_stop is not None:
            remaining = delay
            while remaining > 0.0:
                if should_stop():
                    return False
                step = min(0.25, remaining)
                self._sleep_fn(step)
                remaining -= step
            return not should_stop()
        self._sleep_fn(delay)
        return not (should_stop and should_stop())

    def _enrich_single_job(self, job: dict[str, object]) -> str:
        job_id = str(job["job_id"])
        source_str = str(job["source"])
        job_link = str(job["job_link"])
        role = str(job.get("role", "Unknown Role"))
        company = str(job.get("company") or "Unknown Company")

        try:
            source = JobSourceName(source_str)
            description = self._fetcher.fetch_description(source, job_link)
            if description:
                self._repo.update_job_description(
                    job_id, description, status="ENRICHED"
                )
                self._emit_log(
                    "INFO",
                    f"Enriched {source.display_name} '{role}' @ {company} "
                    f"({len(description)} chars, {job_id}).",
                )
                return "enriched"

            self._repo.update_job_description(job_id, None, status="UNAVAILABLE")
            self._emit_log(
                "WARNING",
                f"{source.display_name} job '{role}' @ {company} ({job_id}) "
                f"expired or empty; marked UNAVAILABLE | URL: {job_link}",
            )
            return "unavailable"
        except Exception as exc:
            self._repo.update_job_description(job_id, None, status="FAILED")
            detail = " ".join(str(exc).split())
            if len(detail) > 240:
                detail = f"{detail[:237]}..."
            self._emit_log(
                "ERROR",
                f"Enrichment failed on {source_str.upper()} for '{role}' @ {company} "
                f"({job_id}) [{exc.__class__.__name__}]: {detail} | URL: {job_link}",
            )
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
