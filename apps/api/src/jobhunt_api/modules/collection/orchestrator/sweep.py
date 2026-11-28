"""Sweep, enrichment, matching, and slot execution helpers for the orchestrator."""

import asyncio
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4

from ..contracts import SearchProfile
from ..job_source import JobSource
from ..observability import LogEventBroadcaster
from ..planning import CollectionPlanner, CollectionStateStore, PlannedCollectionService
from ..planning.models import CollectionMode
from ..runners import EnrichmentRunReport, JobDescriptionEnricher
from ..scheduler import BoundedCollectionScheduler, SchedulerAction
from ..storage import JobHuntRepository, NotificationInput
from .bootstrap import PIPELINE_PRECONDITION_ERRORS
from .models import BlackoutBlockedError, CrawlRunOutcome, SchedulerControlResponse
from .notifier import (
    collect_quarantined_sources,
    notify_failed_scraper_units,
    notify_newly_quarantined,
    notify_sweep_scraper_error,
)
from .validators import (
    build_crawl_outcome,
    emit_unit_outcome_logs,
    ensure_not_in_blackout,
    format_diagnostic_error,
    format_sweep_start_message,
)


@dataclass(frozen=True)
class SweepDependencies:
    """Dependencies required by one planned collection sweep execution."""

    repo: JobHuntRepository
    state_store: CollectionStateStore
    collectors: Sequence[JobSource]
    clock: Callable[[], datetime]
    now: Callable[[], datetime]
    require_profiles: Callable[[], tuple[SearchProfile, ...]]
    emit: Callable[[str, str, str], None]
    should_halt: Callable[[], bool]
    abort_if_invalid: Callable[[str], None]
    is_halted: Callable[[], bool]
    broadcaster: LogEventBroadcaster | None = None


@dataclass(frozen=True)
class SlotLoopHooks:
    """Callbacks connecting scheduler slot loop execution to orchestrator state."""

    scheduler: BoundedCollectionScheduler
    now: Callable[[], datetime]
    is_stopped: Callable[[], bool]
    should_halt: Callable[[], bool]
    mark_stopped: Callable[[], None]
    set_stage: Callable[[str, str], None]
    reset_stage: Callable[[], None]
    emit: Callable[[str, str, str], None]
    run_crawl: Callable[[], Awaitable[object]]
    run_enrich: Callable[[], Awaitable[object]]
    run_match: Callable[[], Awaitable[None]]
    run_slot: Callable[[str], Awaitable[None]]
    notify: Callable[[NotificationInput], None] | None = None


def _send_slot_notification(hooks: SlotLoopHooks, entry: NotificationInput) -> None:
    if hooks.notify is not None:
        hooks.notify(entry)


def _format_slot_summary(slot_id: str, crawl_result: object) -> str:
    if isinstance(crawl_result, CrawlRunOutcome):
        return (
            f"Slot {slot_id} completed: {crawl_result.unique_jobs_saved} new jobs "
            f"saved ({crawl_result.duplicate_jobs_skipped} duplicates skipped across "
            f"{crawl_result.batches_crawled} batch(es))."
        )
    return f"Incremental slot {slot_id} finished crawl, enrichment, and AI matching."


async def execute_planned_sweep(
    deps: SweepDependencies,
    profiles: tuple[SearchProfile, ...],
    *,
    run_id: str,
    results_wanted: int,
    start_ts: float,
) -> CrawlRunOutcome:
    """Run one planned collection sweep with purge, planning, and persistence."""
    purged_jobs, purged_logs = deps.repo.purge_records_older_than(days=20)
    if purged_jobs > 0 or purged_logs > 0:
        msg = f"Purged {purged_jobs} jobs and {purged_logs} logs older than 20 days."
        deps.emit("INFO", "STORAGE", msg)
    planner = CollectionPlanner(deps.state_store, clock=deps.clock)
    planner.synchronize_retirements(profiles)
    plan = planner.plan(profiles)
    quarantined_before = collect_quarantined_sources(deps.state_store.list_states())
    start_msg = format_sweep_start_message(run_id, len(profiles), plan, results_wanted)
    deps.emit("INFO", "ORCHESTRATOR", start_msg)
    was_bootstrap = any(u.mode == CollectionMode.BOOTSTRAP for u in plan.units)
    service = PlannedCollectionService(
        collectors=deps.collectors,
        state_store=deps.state_store,
        clock=deps.clock,
        on_unit_complete=lambda out: emit_unit_outcome_logs(out, deps.emit),
    )
    result = await asyncio.to_thread(
        service.execute,
        plan,
        run_id=run_id,
        results_wanted=results_wanted,
        should_stop=deps.should_halt,
    )
    notify_failed_scraper_units(deps.repo, deps.broadcaster, result.unit_outcomes)
    notify_newly_quarantined(
        deps.repo,
        deps.broadcaster,
        quarantined_before,
        deps.state_store.list_states(),
    )
    deps.abort_if_invalid("sweep")
    saved_count = deps.repo.save_jobs(result.jobs)
    duration = round(time.monotonic() - start_ts, 2)
    halted = deps.is_halted() and (len(result.unit_outcomes) < len(plan.units))
    outcome = build_crawl_outcome(
        run_id, result, saved_count, (purged_jobs, duration), halted=halted
    )
    deps.emit("WARNING" if halted else "INFO", "ORCHESTRATOR", outcome.message)
    post_summary = planner.plan(profiles)
    complete = bool(post_summary.units) and not any(
        u.mode == CollectionMode.BOOTSTRAP for u in post_summary.units
    )
    if not halted and was_bootstrap and complete:
        deps.emit(
            "INFO",
            "ORCHESTRATOR",
            "Bootstrap crawl completed cleanly; incremental daily schedule ready.",
        )
    return outcome


async def run_guarded_sweep(
    deps: SweepDependencies,
    *,
    ignore_blackout: bool,
    results_wanted: int,
) -> CrawlRunOutcome:
    """Validate blackout and preconditions around one planned collection sweep."""
    start_ts = time.monotonic()
    run_id = f"sweep-{uuid4().hex[:8]}"
    try:
        if not ignore_blackout:
            ensure_not_in_blackout(deps.now())
        profiles = deps.require_profiles()
        return await execute_planned_sweep(
            deps,
            profiles,
            run_id=run_id,
            results_wanted=results_wanted,
            start_ts=start_ts,
        )
    except (BlackoutBlockedError, *PIPELINE_PRECONDITION_ERRORS) as exc:
        deps.emit("WARNING", "ORCHESTRATOR", f"Sweep {run_id} blocked: {exc}")
        raise
    except Exception as exc:
        err = format_diagnostic_error(exc)
        deps.emit("ERROR", "ORCHESTRATOR", f"Sweep {run_id} failed: {err}")
        notify_sweep_scraper_error(deps.repo, deps.broadcaster, run_id, err)
        raise


async def execute_enrichment_stage(
    enricher: JobDescriptionEnricher,
    *,
    limit: int | None,
    stop_check: Callable[[], bool] | None,
    on_error: Callable[[str], None] | None = None,
) -> EnrichmentRunReport:
    """Execute job description enrichment on a worker thread cleanly."""
    try:
        return await asyncio.to_thread(
            enricher.enrich_pending_jobs, limit=limit, should_stop=stop_check
        )
    except Exception as exc:
        if on_error is not None:
            on_error(format_diagnostic_error(exc))
        raise


async def execute_matching_stage(
    matching_engine: object | None,
    *,
    is_stopped: Callable[[], bool],
    emit: Callable[[str, str, str], None],
    notify: Callable[[NotificationInput], None] | None = None,
) -> None:
    """Run AI job matching batch safely, emitting clear logs on failure."""
    if matching_engine is None or is_stopped():
        return
    if getattr(matching_engine, "is_running", False):
        emit("INFO", "ORCHESTRATOR", "AI matching sweep already running.")
        return
    try:
        run_batch_fn = getattr(matching_engine, "run_batch", None)
        if callable(run_batch_fn):
            await run_batch_fn()
    except Exception as exc:
        err = format_diagnostic_error(exc)
        emit("ERROR", "ORCHESTRATOR", f"Automated AI matching error: {err}")
        if notify is not None:
            notify(
                NotificationInput(
                    title="AI Matching Error",
                    message=err,
                    notif_type="error",
                    action_route="/settings",
                )
            )


async def execute_slot_pipeline(hooks: SlotLoopHooks, slot_id: str) -> None:
    """Execute one scheduled incremental slot (crawl -> enrich -> AI match)."""
    hooks.set_stage("INCREMENTAL", "CRAWLING")
    try:
        hooks.scheduler.mark_started()
        crawl_result = await hooks.run_crawl()
        hooks.scheduler.mark_completed(slot_id)
        if not hooks.should_halt():
            hooks.set_stage("INCREMENTAL", "ENRICHING")
            await hooks.run_enrich()
        if not hooks.should_halt():
            hooks.set_stage("INCREMENTAL", "AI_MATCHING")
            await hooks.run_match()
        hooks.emit("INFO", "SCHEDULER", f"Slot {slot_id} finished.")
        if not hooks.should_halt():
            _send_slot_notification(
                hooks,
                NotificationInput(
                    title=f"Incremental Slot {slot_id} Complete",
                    message=_format_slot_summary(slot_id, crawl_result),
                    notif_type="crawl",
                    action_route="/jobs",
                ),
            )
    except PIPELINE_PRECONDITION_ERRORS as exc:
        hooks.emit("ERROR", "SCHEDULER", f"Scheduler stopped: {exc}")
        hooks.mark_stopped()
        hooks.scheduler.mark_failed()
        _send_slot_notification(
            hooks,
            NotificationInput(
                title="Incremental Crawl Halted",
                message=str(exc),
                notif_type="error",
                action_route="/profile",
            ),
        )
    except Exception as exc:
        err = format_diagnostic_error(exc)
        hooks.emit("ERROR", "SCHEDULER", f"Slot {slot_id} failed: {err}")
        hooks.scheduler.mark_failed()
        _send_slot_notification(
            hooks,
            NotificationInput(
                title=f"Slot {slot_id} Failed",
                message=err,
                notif_type="error",
                action_route="/hunt-logs",
            ),
        )
    finally:
        hooks.reset_stage()


async def execute_scheduler_loop(hooks: SlotLoopHooks) -> None:
    """Continuously evaluate 5-slot schedule until stopped or cancelled."""
    last_idle_reason: str | None = None
    try:
        while not hooks.is_stopped():
            decision = hooks.scheduler.evaluate(hooks.now())
            if decision.action in (
                SchedulerAction.RUN_NOW,
                SchedulerAction.CATCHUP_RUN,
            ):
                last_idle_reason = None
                slot_id = decision.slot_id or "unknown-slot"
                hooks.emit(
                    "INFO",
                    "SCHEDULER",
                    f"Running slot {slot_id} ({decision.action.value}).",
                )
                await hooks.run_slot(slot_id)
            elif decision.reason != last_idle_reason:
                last_idle_reason = decision.reason
                hooks.emit("INFO", "SCHEDULER", decision.reason)
            if hooks.is_stopped():
                break
            await asyncio.sleep(min(max(5.0, decision.wait_seconds), 60.0))
    except asyncio.CancelledError:
        pass


def build_scheduler_status(
    scheduler: BoundedCollectionScheduler,
    now: datetime,
    *,
    stage: tuple[bool, bool, str, str],
    is_bootstrap_complete: bool,
) -> SchedulerControlResponse:
    """Build combined scheduler and bootstrap status response payload."""
    scheduler_active, running, mode, phase = stage
    decision = scheduler.evaluate(now)
    current_action = decision.action.value
    message = decision.reason
    if mode == "BOOTSTRAP" and running:
        current_action = f"BOOTSTRAP_{phase}"
        message = (
            f"15-day Bootstrap pipeline active ({phase.replace('_', ' ').title()})."
        )
    return SchedulerControlResponse(
        active=scheduler_active,
        current_action=current_action,
        next_slot=decision.slot_id,
        wait_seconds=decision.wait_seconds,
        message=message,
        is_running=running,
        active_phase=phase,
        active_mode=mode,
        is_bootstrap_complete=is_bootstrap_complete,
    )
