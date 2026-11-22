"""Master collection orchestrator binding scheduler, runner, and SQLite."""

import asyncio
import contextlib
import time
from datetime import UTC, datetime
from uuid import uuid4

from ..contracts import SearchProfile, SearchProfileResponse
from ..observability import LogEvent
from ..planning import (
    CollectionPlanner,
    PlannedCollectionService,
)
from ..planning.models import CollectionMode
from ..runners import EnrichmentRunReport, JobDescriptionEnricher
from ..scheduler import (
    BoundedCollectionScheduler,
    SchedulerAction,
    is_in_afternoon_blackout,
    is_in_night_blackout,
)
from .models import (
    BlackoutBlockedError,
    CrawlRunOutcome,
    NoActiveBatchesError,
    NoResumesConfiguredError,
    OrchestratorBusyError,
    OrchestratorComponents,
    OrchestratorRunStatus,
    SchedulerControlResponse,
)


def _to_profile(response: SearchProfileResponse) -> SearchProfile:
    """Translate stored profile response into planning contract."""
    return SearchProfile(
        profile_id=response.profile_id,
        name=response.name,
        keywords_list=response.keywords_list,
        location=response.location,
        country_code=response.country_code,
        active=response.active,
        created_at=response.created_at,
        updated_at=response.updated_at,
    )


class MasterCollectionOrchestrator:
    """Central engine controlling manual crawl sweeps and background schedule loops."""

    def __init__(self, components: OrchestratorComponents) -> None:
        self._repo = components.repository
        self._state_store = components.state_store
        self._profile_service = components.profile_service
        self._collectors = components.collectors
        self._broadcaster = components.broadcaster
        self._clock = components.clock or (lambda: datetime.now(UTC))
        self._scheduler = components.scheduler or BoundedCollectionScheduler(
            clock=self._clock
        )
        self._matching_engine = components.matching_engine
        self._resume_manager = components.resume_manager
        if components.enricher is not None:
            self._enricher = components.enricher
        else:
            from ..adapters.jobspy import JobSpyDescriptionFetcher

            self._enricher = JobDescriptionEnricher(
                repository=self._repo,
                fetcher=JobSpyDescriptionFetcher(),
                broadcaster=self._broadcaster,
            )
        self._run_lock = asyncio.Lock()
        self._is_running = False
        self._scheduler_task: asyncio.Task[None] | None = None

    @property
    def is_running(self) -> bool:
        """Return True if a crawl sweep is currently executing."""
        return self._is_running

    @property
    def is_scheduler_active(self) -> bool:
        """Return True if the background scheduler loop is running."""
        return self._scheduler_task is not None and not self._scheduler_task.done()

    @property
    def is_bootstrap_complete(self) -> bool:
        """Return True if all active search batches have completed bootstrap."""
        active_responses = list(self._profile_service.list_profiles(active_only=True))
        if not active_responses:
            return False
        profiles = tuple(_to_profile(resp) for resp in active_responses)
        planner = CollectionPlanner(self._state_store, clock=self._clock)
        plan = planner.plan(profiles)
        if not plan.units:
            return False
        return not any(u.mode == CollectionMode.BOOTSTRAP for u in plan.units)

    @property
    def enricher(self) -> JobDescriptionEnricher:
        """Return the description enricher instance."""
        return self._enricher

    async def run_enrichment(
        self,
        *,
        limit: int | None = None,
    ) -> EnrichmentRunReport:
        """Enrich discovered jobs with full descriptions using human reading pauses."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None, lambda: self._enricher.enrich_pending_jobs(limit=limit)
        )

    async def run_matching(self) -> None:
        """Evaluate enriched jobs against resumes using AI matching engine."""
        if self._matching_engine is None:
            return
        if getattr(self._matching_engine, "is_running", False):
            self._emit("INFO", "ORCHESTRATOR", "AI matching sweep already running.")
            return
        try:
            run_batch_fn = getattr(self._matching_engine, "run_batch", None)
            if callable(run_batch_fn):
                await run_batch_fn()
        except Exception as exc:
            self._emit("ERROR", "ORCHESTRATOR", f"Automated AI matching error: {exc}")

    async def run_collection(
        self,
        *,
        ignore_blackout: bool = False,
        results_wanted: int = 20,
    ) -> CrawlRunOutcome:
        """Execute a full collection sweep with locking, persistence, and logs."""
        if self._is_running:
            raise OrchestratorBusyError("A crawl sweep is currently in progress.")

        async with self._run_lock:
            self._is_running = True
            start_ts = time.monotonic()
            run_id = f"sweep-{uuid4().hex[:8]}"
            try:
                return await self._execute_sweep(
                    run_id=run_id,
                    ignore_blackout=ignore_blackout,
                    results_wanted=results_wanted,
                    start_ts=start_ts,
                )
            finally:
                self._is_running = False

    async def _execute_sweep(
        self,
        *,
        run_id: str,
        ignore_blackout: bool,
        results_wanted: int,
        start_ts: float,
    ) -> CrawlRunOutcome:
        """Internal execution pipeline for a sweep."""
        now = self._clock().astimezone(UTC)
        if not ignore_blackout and is_in_afternoon_blackout(now):
            raise BlackoutBlockedError(
                "Crawl blocked by afternoon blackout window (16:00 - 18:00)."
            )
        if not ignore_blackout and is_in_night_blackout(now):
            raise BlackoutBlockedError(
                "Crawl blocked by overnight blackout window (23:30 - 09:00)."
            )

        if self._resume_manager is not None:
            has_resumes_fn = getattr(self._resume_manager, "has_any_resumes", None)
            if callable(has_resumes_fn) and not has_resumes_fn():
                raise NoResumesConfiguredError(
                    "Cannot start collection: upload at least 1 "
                    "valid markdown resume first."
                )

        active_responses = list(self._profile_service.list_profiles(active_only=True))
        if not active_responses:
            raise NoActiveBatchesError(
                "No active search batches configured. Please create at least one."
            )

        self._emit("INFO", "ORCHESTRATOR", f"Starting crawl sweep {run_id}...")

        purged_jobs, purged_logs = self._repo.purge_records_older_than(days=20)
        if purged_jobs > 0 or purged_logs > 0:
            self._emit(
                "INFO",
                "STORAGE",
                f"Purged {purged_jobs} jobs and {purged_logs} logs older than 20 days.",
            )

        profiles = tuple(_to_profile(resp) for resp in active_responses)
        planner = CollectionPlanner(self._state_store, clock=self._clock)
        planner.synchronize_retirements(profiles)
        plan = planner.plan(profiles)
        was_bootstrap = any(u.mode == CollectionMode.BOOTSTRAP for u in plan.units)

        service = PlannedCollectionService(
            collectors=self._collectors,
            state_store=self._state_store,
            clock=self._clock,
        )
        result = service.execute(plan, run_id=run_id, results_wanted=results_wanted)

        saved_count = self._repo.save_jobs(result.jobs)
        duration = round(time.monotonic() - start_ts, 2)
        message = (
            f"Sweep {run_id} finished in {duration}s: {result.total_raw} raw, "
            f"{saved_count} unique saved, {result.duplicate_count} duplicates skipped."
        )
        self._emit("INFO", "ORCHESTRATOR", message)

        if was_bootstrap and self.is_bootstrap_complete:
            self._emit(
                "INFO",
                "ORCHESTRATOR",
                "Bootstrap crawl completed successfully. "
                "Autonomous incremental daily schedule is ready to start.",
            )

        return CrawlRunOutcome(
            status=OrchestratorRunStatus.COMPLETED,
            run_id=run_id,
            batches_crawled=len(plan.units),
            raw_jobs_found=result.total_raw,
            unique_jobs_saved=saved_count,
            duplicate_jobs_skipped=result.duplicate_count,
            purged_old_records=purged_jobs,
            duration_seconds=duration,
            message=message,
        )

    def _emit(self, level: str, source: str, message: str) -> None:
        """Emit event simultaneously to in-memory live stream and SQLite log table."""
        self._broadcaster.publish(
            LogEvent(
                timestamp=self._clock().astimezone(UTC),
                level=level,
                source=source,
                message=message,
            )
        )
        self._repo.save_log(level=level, source=source, message=message)

    def get_scheduler_status(self) -> SchedulerControlResponse:
        """Return the current state and countdown of the background scheduler."""
        decision = self._scheduler.evaluate(self._clock().astimezone(UTC))
        return SchedulerControlResponse(
            active=self.is_scheduler_active,
            current_action=decision.action.value,
            next_slot=decision.slot_id,
            wait_seconds=decision.wait_seconds,
            message=decision.reason,
        )

    async def start_scheduler(self) -> SchedulerControlResponse:
        """Start the background 5-slot daily evaluation loop."""
        if self.is_scheduler_active:
            status = self.get_scheduler_status()
            return status.model_copy(
                update={"message": "Scheduler is already running."}
            )

        self._scheduler_task = asyncio.create_task(self._scheduler_loop())
        self._emit("INFO", "SCHEDULER", "Background daily crawl scheduler started.")
        return self.get_scheduler_status()

    async def stop_scheduler(self) -> SchedulerControlResponse:
        """Stop the background daily evaluation loop."""
        if self._scheduler_task is not None and not self._scheduler_task.done():
            self._scheduler_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._scheduler_task
            self._scheduler_task = None
            self._emit("INFO", "SCHEDULER", "Background daily crawl scheduler stopped.")

        return self.get_scheduler_status()

    async def _scheduler_loop(self) -> None:
        """Infinite evaluation loop waking at each slot or checking every minute."""
        try:
            while True:
                decision = self._scheduler.evaluate(self._clock().astimezone(UTC))
                if decision.action in (
                    SchedulerAction.RUN_NOW,
                    SchedulerAction.CATCHUP_RUN,
                ):
                    slot_id = decision.slot_id or "unknown-slot"
                    try:
                        await self.run_collection()
                        self._scheduler.mark_completed(slot_id)
                        await self.run_enrichment()
                        await self.run_matching()
                    except Exception as exc:
                        self._emit("ERROR", "SCHEDULER", f"Slot run failed: {exc}")
                        self._scheduler.mark_failed()

                sleep_time = min(max(5.0, decision.wait_seconds), 60.0)
                await asyncio.sleep(sleep_time)
        except asyncio.CancelledError:
            pass
