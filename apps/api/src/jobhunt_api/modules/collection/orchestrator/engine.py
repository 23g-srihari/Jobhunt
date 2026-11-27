"""Master collection orchestrator binding scheduler, runner, and SQLite."""

import asyncio
import contextlib
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import uuid4

from ..contracts import SearchProfile
from ..observability import LogEvent
from ..planning import CollectionPlanner, PlannedCollectionService
from ..planning.models import CollectionMode
from ..runners import EnrichmentRunReport, JobDescriptionEnricher
from ..scheduler import BoundedCollectionScheduler, SchedulerAction
from .models import (
    BlackoutBlockedError,
    ConfigurationLimitExceededError,
    CrawlRunOutcome,
    NoActiveBatchesError,
    NoResumesConfiguredError,
    OrchestratorBusyError,
    OrchestratorComponents,
    SchedulerControlResponse,
)
from .validators import (
    build_crawl_outcome,
    create_default_enricher,
    emit_unit_outcome_logs,
    ensure_aware,
    ensure_not_in_blackout,
    format_diagnostic_error,
    format_sweep_start_message,
    to_search_profile,
    validate_pipeline_preconditions,
)

PRECONDITION_ERRORS = (
    NoResumesConfiguredError,
    NoActiveBatchesError,
    ConfigurationLimitExceededError,
)


class MasterCollectionOrchestrator:
    """Central engine controlling manual sweeps and background schedule loops."""

    def __init__(self, components: OrchestratorComponents) -> None:
        self._repo = components.repository
        self._state_store = components.state_store
        self._profile_service = components.profile_service
        self._collectors = components.collectors
        self._broadcaster = components.broadcaster
        self._clock = components.clock or (lambda: datetime.now().astimezone())
        self._scheduler = components.scheduler or BoundedCollectionScheduler(
            clock=self._clock, state_store=components.scheduler_state_store
        )
        self._matching_engine = components.matching_engine
        self._resume_manager = components.resume_manager
        self._enricher = components.enricher or create_default_enricher(
            self._repo, self._broadcaster
        )
        self._run_lock = asyncio.Lock()
        self._stop_event = threading.Event()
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
        profiles = tuple(to_search_profile(resp) for resp in active_responses)
        plan = CollectionPlanner(self._state_store, clock=self._clock).plan(profiles)
        if not plan.units:
            return False
        return not any(u.mode == CollectionMode.BOOTSTRAP for u in plan.units)

    @property
    def enricher(self) -> JobDescriptionEnricher:
        """Return the description enricher instance."""
        return self._enricher

    def _now(self) -> datetime:
        return ensure_aware(self._clock())

    def _require_valid_preconditions(self) -> tuple[SearchProfile, ...]:
        return validate_pipeline_preconditions(
            self._resume_manager, self._profile_service
        )

    def _should_halt_pipeline(self) -> bool:
        if self._stop_event.is_set():
            return True
        try:
            self._require_valid_preconditions()
        except PRECONDITION_ERRORS:
            return True
        return False

    def _abort_if_invalid_mid_sweep(self, phase: str) -> None:
        try:
            self._require_valid_preconditions()
        except PRECONDITION_ERRORS as exc:
            self._emit("ERROR", "ORCHESTRATOR", f"Halted mid-{phase}: {exc}")
            if self.is_scheduler_active:
                self._stop_event.set()
            raise

    async def run_enrichment(
        self, *, limit: int | None = None, enforce_preconditions: bool = False
    ) -> EnrichmentRunReport:
        """Enrich discovered jobs with full descriptions using human pauses."""
        stop_check: Callable[[], bool] | None = None
        if enforce_preconditions:
            self._require_valid_preconditions()
            stop_check = self._should_halt_pipeline
        elif self.is_scheduler_active:
            stop_check = self._stop_event.is_set
        report = await asyncio.to_thread(
            self._enricher.enrich_pending_jobs,
            limit=limit,
            should_stop=stop_check,
        )
        if enforce_preconditions:
            self._abort_if_invalid_mid_sweep("enrichment")
        return report

    async def run_matching(self, *, enforce_preconditions: bool = False) -> None:
        """Evaluate enriched jobs against resumes using AI matching engine."""
        if enforce_preconditions:
            self._require_valid_preconditions()
        if self._matching_engine is None or self._stop_event.is_set():
            return
        if getattr(self._matching_engine, "is_running", False):
            self._emit("INFO", "ORCHESTRATOR", "AI matching sweep already running.")
            return
        try:
            run_batch_fn = getattr(self._matching_engine, "run_batch", None)
            if callable(run_batch_fn):
                await run_batch_fn()
        except Exception as exc:
            err = format_diagnostic_error(exc)
            self._emit("ERROR", "ORCHESTRATOR", f"Automated AI matching error: {err}")

    async def run_collection(
        self, *, ignore_blackout: bool = False, results_wanted: int = 20
    ) -> CrawlRunOutcome:
        """Execute a full collection sweep with locking, persistence, and logs."""
        if self._is_running:
            raise OrchestratorBusyError("A crawl sweep is currently in progress.")
        if not self.is_scheduler_active:
            self._stop_event.clear()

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
            except (BlackoutBlockedError, *PRECONDITION_ERRORS) as exc:
                self._emit("WARNING", "ORCHESTRATOR", f"Sweep {run_id} blocked: {exc}")
                raise
            except Exception as exc:
                err = format_diagnostic_error(exc)
                self._emit("ERROR", "ORCHESTRATOR", f"Sweep {run_id} failed: {err}")
                raise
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
        if not ignore_blackout:
            ensure_not_in_blackout(self._now())
        profiles = self._require_valid_preconditions()
        purged_jobs, purged_logs = self._repo.purge_records_older_than(days=20)
        if purged_jobs > 0 or purged_logs > 0:
            self._emit(
                "INFO",
                "STORAGE",
                f"Purged {purged_jobs} jobs and {purged_logs} logs older than 20 days.",
            )
        planner = CollectionPlanner(self._state_store, clock=self._clock)
        planner.synchronize_retirements(profiles)
        plan = planner.plan(profiles)
        start_msg = format_sweep_start_message(
            run_id, len(profiles), plan, results_wanted
        )
        self._emit("INFO", "ORCHESTRATOR", start_msg)
        was_bootstrap = any(u.mode == CollectionMode.BOOTSTRAP for u in plan.units)
        service = PlannedCollectionService(
            collectors=self._collectors,
            state_store=self._state_store,
            clock=self._clock,
            on_unit_complete=lambda outcome: emit_unit_outcome_logs(
                outcome, self._emit
            ),
        )
        result = await asyncio.to_thread(
            service.execute,
            plan,
            run_id=run_id,
            results_wanted=results_wanted,
            should_stop=self._should_halt_pipeline,
        )
        self._abort_if_invalid_mid_sweep("sweep")
        saved_count = self._repo.save_jobs(result.jobs)
        duration = round(time.monotonic() - start_ts, 2)
        halted = self._stop_event.is_set() and (
            len(result.unit_outcomes) < len(plan.units)
        )
        outcome = build_crawl_outcome(
            run_id, result, saved_count, (purged_jobs, duration), halted=halted
        )
        self._emit("WARNING" if halted else "INFO", "ORCHESTRATOR", outcome.message)
        if not halted and was_bootstrap and self.is_bootstrap_complete:
            self._emit(
                "INFO",
                "ORCHESTRATOR",
                "Bootstrap crawl completed cleanly; incremental daily schedule ready.",
            )
        return outcome

    def _emit(self, level: str, source: str, message: str) -> None:
        self._broadcaster.publish(
            LogEvent(
                timestamp=self._now().astimezone(UTC),
                level=level,
                source=source,
                message=message,
            )
        )
        self._repo.save_log(level=level, source=source, message=message)

    def get_scheduler_status(self) -> SchedulerControlResponse:
        """Return the current state and countdown of the background scheduler."""
        decision = self._scheduler.evaluate(self._now())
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
        self._stop_event.clear()
        self._scheduler_task = asyncio.create_task(self._scheduler_loop())
        status = self.get_scheduler_status()
        self._emit(
            "INFO",
            "SCHEDULER",
            f"Background daily crawl scheduler started ({status.message})",
        )
        return status

    async def stop_scheduler(self) -> SchedulerControlResponse:
        """Stop scheduler loop and request graceful stop of active pipeline work."""
        was_active = self.is_scheduler_active or self._is_running
        self._stop_event.set()
        stop_matching = getattr(self._matching_engine, "request_stop", None)
        if callable(stop_matching) and getattr(
            self._matching_engine, "is_running", False
        ):
            stop_matching()
        if self._scheduler_task is not None and not self._scheduler_task.done():
            self._scheduler_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._scheduler_task
            self._scheduler_task = None
        self._scheduler.mark_failed()
        if was_active:
            self._emit("INFO", "SCHEDULER", "Background daily crawl scheduler stopped.")
        return self.get_scheduler_status()

    async def _scheduler_loop(self) -> None:
        last_idle_reason: str | None = None
        try:
            while not self._stop_event.is_set():
                decision = self._scheduler.evaluate(self._now())
                if decision.action in (
                    SchedulerAction.RUN_NOW,
                    SchedulerAction.CATCHUP_RUN,
                ):
                    last_idle_reason = None
                    slot_id = decision.slot_id or "unknown-slot"
                    self._emit(
                        "INFO",
                        "SCHEDULER",
                        f"Running slot {slot_id} ({decision.action.value}).",
                    )
                    await self._run_slot_pipeline(slot_id)
                elif decision.reason != last_idle_reason:
                    last_idle_reason = decision.reason
                    self._emit("INFO", "SCHEDULER", decision.reason)
                if self._stop_event.is_set():
                    break
                sleep_time = min(max(5.0, decision.wait_seconds), 60.0)
                await asyncio.sleep(sleep_time)
        except asyncio.CancelledError:
            pass

    async def _run_slot_pipeline(self, slot_id: str) -> None:
        try:
            self._scheduler.mark_started()
            await self.run_collection()
            self._scheduler.mark_completed(slot_id)
            if not self._should_halt_pipeline():
                await self.run_enrichment(enforce_preconditions=True)
            if not self._should_halt_pipeline():
                await self.run_matching(enforce_preconditions=True)
            self._emit("INFO", "SCHEDULER", f"Slot {slot_id} finished.")
        except PRECONDITION_ERRORS as exc:
            self._emit("ERROR", "SCHEDULER", f"Scheduler stopped: {exc}")
            self._stop_event.set()
            self._scheduler.mark_failed()
        except Exception as exc:
            err = format_diagnostic_error(exc)
            self._emit("ERROR", "SCHEDULER", f"Slot {slot_id} failed: {err}")
            self._scheduler.mark_failed()
