"""Master collection orchestrator binding scheduler, runner, and SQLite."""

import asyncio
import contextlib
import threading
from collections.abc import Callable
from datetime import UTC, datetime

from ..contracts import SearchProfile
from ..observability import LogEvent
from ..runners import EnrichmentRunReport, JobDescriptionEnricher
from ..scheduler import BoundedCollectionScheduler
from ..storage import NotificationInput
from .bootstrap import (
    PIPELINE_PRECONDITION_ERRORS,
    BootstrapHooks,
    BootstrapSummary,
    execute_bootstrap_stages,
    inspect_bootstrap_summary,
)
from .models import (
    CrawlRunOutcome,
    OrchestratorBusyError,
    OrchestratorComponents,
    SchedulerControlResponse,
)
from .notifier import (
    announce_bootstrap_started,
    announce_scheduler_started,
    announce_stop_requested,
    notify_enrichment_scraper_error,
    push_notification,
    request_matching_stop,
)
from .sweep import (
    SlotLoopHooks,
    SweepDependencies,
    build_scheduler_status,
    execute_enrichment_stage,
    execute_matching_stage,
    execute_scheduler_loop,
    execute_slot_pipeline,
    run_guarded_sweep,
)
from .validators import (
    create_default_enricher,
    ensure_aware,
    validate_pipeline_preconditions,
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
        self._active_phase = "IDLE"
        self._active_mode = "NONE"
        self._scheduler_task: asyncio.Task[None] | None = None
        self._bootstrap_task: asyncio.Task[None] | None = None

    @property
    def is_bootstrap_running(self) -> bool:
        """Return True if an async bootstrap pipeline task is currently executing."""
        return self._bootstrap_task is not None and not self._bootstrap_task.done()

    @property
    def is_running(self) -> bool:
        """Return True if any crawl, enrichment, or matching pipeline is running."""
        return (
            self._is_running
            or self.is_bootstrap_running
            or self._active_phase != "IDLE"
        )

    @property
    def active_phase(self) -> str:
        """Return current active phase (IDLE, CRAWLING, ENRICHING, AI_MATCHING)."""
        return self._active_phase

    @property
    def active_mode(self) -> str:
        """Return active orchestration mode (NONE, BOOTSTRAP, INCREMENTAL, MANUAL)."""
        return self._active_mode

    @property
    def is_scheduler_active(self) -> bool:
        """Return True if the background scheduler loop is running."""
        return self._scheduler_task is not None and not self._scheduler_task.done()

    def get_bootstrap_summary(self) -> BootstrapSummary:
        """Return aggregate bootstrap completion counts across active search batches."""
        return inspect_bootstrap_summary(
            self._state_store, self._profile_service, self._clock
        )

    @property
    def is_bootstrap_complete(self) -> bool:
        """Return True if all active search batches have completed bootstrap."""
        return self.get_bootstrap_summary().is_bootstrap_complete

    @property
    def enricher(self) -> JobDescriptionEnricher:
        """Return the description enricher instance."""
        return self._enricher

    def _now(self) -> datetime:
        return ensure_aware(self._clock())

    def _notify(self, entry: NotificationInput) -> None:
        push_notification(self._repo, self._broadcaster, entry)

    def _require_valid_preconditions(self) -> tuple[SearchProfile, ...]:
        return validate_pipeline_preconditions(
            self._resume_manager, self._profile_service
        )

    def _should_halt_pipeline(self) -> bool:
        if self._stop_event.is_set():
            return True
        try:
            self._require_valid_preconditions()
        except PIPELINE_PRECONDITION_ERRORS:
            return True
        return False

    def _abort_if_invalid_mid_sweep(self, phase: str) -> None:
        try:
            self._require_valid_preconditions()
        except PIPELINE_PRECONDITION_ERRORS as exc:
            self._emit("ERROR", "ORCHESTRATOR", f"Halted mid-{phase}: {exc}")
            if self.is_scheduler_active:
                self._stop_event.set()
            raise

    def _set_stage(self, mode: str, phase: str) -> None:
        self._active_mode, self._active_phase = mode, phase

    def _reset_pipeline_state(self) -> None:
        self._active_phase, self._active_mode = "IDLE", "NONE"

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
        report = await execute_enrichment_stage(
            self._enricher,
            limit=limit,
            stop_check=stop_check,
            on_error=lambda err: notify_enrichment_scraper_error(
                self._repo, self._broadcaster, err
            ),
        )
        if enforce_preconditions:
            self._abort_if_invalid_mid_sweep("enrichment")
        return report

    async def run_matching(self, *, enforce_preconditions: bool = False) -> None:
        """Evaluate enriched jobs against resumes using AI matching engine."""
        if enforce_preconditions:
            self._require_valid_preconditions()
        await execute_matching_stage(
            self._matching_engine,
            is_stopped=self._stop_event.is_set,
            emit=self._emit,
            notify=self._notify,
        )

    async def run_collection(
        self, *, ignore_blackout: bool = False, results_wanted: int = 20
    ) -> CrawlRunOutcome:
        """Execute a full collection sweep with locking, persistence, and logs."""
        if self.is_running:
            raise OrchestratorBusyError("A crawl sweep is currently in progress.")
        self._set_stage("MANUAL", "CRAWLING")
        try:
            return await self._run_collection_impl(
                ignore_blackout=ignore_blackout, results_wanted=results_wanted
            )
        finally:
            self._reset_pipeline_state()

    async def _run_collection_impl(
        self, *, ignore_blackout: bool = False, results_wanted: int = 20
    ) -> CrawlRunOutcome:
        if self._is_running:
            raise OrchestratorBusyError("A crawl sweep is currently in progress.")
        if not self.is_scheduler_active and not self.is_bootstrap_running:
            self._stop_event.clear()
        async with self._run_lock:
            self._is_running = True
            try:
                deps = SweepDependencies(
                    repo=self._repo,
                    state_store=self._state_store,
                    collectors=self._collectors,
                    clock=self._clock,
                    now=self._now,
                    require_profiles=self._require_valid_preconditions,
                    emit=self._emit,
                    should_halt=self._should_halt_pipeline,
                    abort_if_invalid=self._abort_if_invalid_mid_sweep,
                    is_halted=self._stop_event.is_set,
                    broadcaster=self._broadcaster,
                )
                return await run_guarded_sweep(
                    deps, ignore_blackout=ignore_blackout, results_wanted=results_wanted
                )
            finally:
                self._is_running = False

    def _emit(self, level: str, source: str, message: str) -> None:
        ev = LogEvent(
            timestamp=self._now().astimezone(UTC),
            level=level,
            source=source,
            message=message,
        )
        self._broadcaster.publish(ev)
        self._repo.save_log(level=level, source=source, message=message)

    def get_scheduler_status(self) -> SchedulerControlResponse:
        """Return current state, phase/mode, bootstrap readiness, and countdown."""
        stage = (
            self.is_scheduler_active,
            self.is_running,
            self._active_mode,
            self._active_phase,
        )
        return build_scheduler_status(
            self._scheduler,
            self._now(),
            stage=stage,
            is_bootstrap_complete=self.is_bootstrap_complete,
        )

    async def start_bootstrap_run(
        self, *, results_wanted: int = 20
    ) -> SchedulerControlResponse:
        """Launch async 15-day bootstrap pipeline (crawl -> enrich -> AI match)."""
        if self.is_running:
            raise OrchestratorBusyError("A crawl pipeline is currently in progress.")
        if self.is_scheduler_active:
            raise OrchestratorBusyError(
                "Stop the incremental scheduler before running a bootstrap crawl."
            )
        self._require_valid_preconditions()
        self._stop_event.clear()
        self._set_stage("BOOTSTRAP", "CRAWLING")
        announce_bootstrap_started(self._emit, self._notify)
        hooks = BootstrapHooks(
            should_halt=self._should_halt_pipeline,
            set_phase=lambda phase: self._set_stage("BOOTSTRAP", phase),
            emit=self._emit,
            get_summary=self.get_bootstrap_summary,
            run_crawl=lambda rw: self._run_collection_impl(
                ignore_blackout=True, results_wanted=rw
            ),
            run_enrich=lambda: self.run_enrichment(enforce_preconditions=True),
            run_match=lambda: self.run_matching(enforce_preconditions=True),
            finish=self._reset_pipeline_state,
            notify=self._notify,
        )
        self._bootstrap_task = asyncio.create_task(
            execute_bootstrap_stages(hooks, results_wanted)
        )
        return self.get_scheduler_status()

    def _build_slot_hooks(self) -> SlotLoopHooks:
        return SlotLoopHooks(
            scheduler=self._scheduler,
            now=self._now,
            is_stopped=self._stop_event.is_set,
            should_halt=self._should_halt_pipeline,
            mark_stopped=self._stop_event.set,
            set_stage=self._set_stage,
            reset_stage=self._reset_pipeline_state,
            emit=self._emit,
            run_crawl=self._run_collection_impl,
            run_enrich=lambda: self.run_enrichment(enforce_preconditions=True),
            run_match=lambda: self.run_matching(enforce_preconditions=True),
            run_slot=self._run_slot_pipeline,
            notify=self._notify,
        )

    async def start_scheduler(self) -> SchedulerControlResponse:
        """Start the background 5-slot daily evaluation loop."""
        if self.is_bootstrap_running:
            raise OrchestratorBusyError(
                "Wait for bootstrap crawl to finish before starting incremental runs."
            )
        if self.is_scheduler_active:
            return self.get_scheduler_status().model_copy(
                update={"message": "Scheduler is already running."}
            )
        self._stop_event.clear()
        self._scheduler_task = asyncio.create_task(
            execute_scheduler_loop(self._build_slot_hooks())
        )
        status = self.get_scheduler_status()
        announce_scheduler_started(self._emit, self._notify, status.message)
        return status

    async def stop_scheduler(self) -> SchedulerControlResponse:
        """Stop scheduler loop and request graceful stop of active pipeline work."""
        was_scheduler = self.is_scheduler_active
        was_active = (
            self.is_bootstrap_running
            or self._active_mode == "BOOTSTRAP"
            or self.is_running
        )
        self._stop_event.set()
        request_matching_stop(self._matching_engine)
        if self._scheduler_task is not None and not self._scheduler_task.done():
            self._scheduler_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._scheduler_task
            self._scheduler_task = None
        self._scheduler.mark_failed()
        announce_stop_requested(
            self._emit, self._notify, was_scheduler=was_scheduler, was_active=was_active
        )
        return self.get_scheduler_status()

    async def _run_slot_pipeline(self, slot_id: str) -> None:
        await execute_slot_pipeline(self._build_slot_hooks(), slot_id)
