"""Bootstrap progress tracking and async pipeline sequence helpers."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime

from ..planning import CollectionPlanner, CollectionStateStore
from ..planning.models import CollectionMode
from ..profiles.service import SearchProfileService
from ..storage import NotificationInput
from .models import (
    ConfigurationLimitExceededError,
    NoActiveBatchesError,
    NoResumesConfiguredError,
)
from .validators import format_diagnostic_error, to_search_profile

PIPELINE_PRECONDITION_ERRORS = (
    NoResumesConfiguredError,
    NoActiveBatchesError,
    ConfigurationLimitExceededError,
)


@dataclass(frozen=True)
class BootstrapSummary:
    """Aggregate 15-day bootstrap completion status across active batches."""

    total_units: int
    bootstrapped_units: int
    pending_bootstrap_units: int
    is_bootstrap_complete: bool


@dataclass(frozen=True)
class BootstrapHooks:
    """Callbacks connecting the bootstrap pipeline helper to orchestrator state."""

    should_halt: Callable[[], bool]
    set_phase: Callable[[str], None]
    emit: Callable[[str, str, str], None]
    get_summary: Callable[[], BootstrapSummary]
    run_crawl: Callable[[int], Awaitable[object]]
    run_enrich: Callable[[], Awaitable[object]]
    run_match: Callable[[], Awaitable[None]]
    finish: Callable[[], None]
    notify: Callable[[NotificationInput], None] | None = None


def _send_notification(hooks: BootstrapHooks, entry: NotificationInput) -> None:
    if hooks.notify is not None:
        hooks.notify(entry)


def inspect_bootstrap_summary(
    state_store: CollectionStateStore,
    profile_service: SearchProfileService,
    clock: Callable[[], datetime],
) -> BootstrapSummary:
    """Compute how many active search batches still require initial bootstrap."""
    active_responses = list(profile_service.list_profiles(active_only=True))
    if not active_responses:
        return BootstrapSummary(
            total_units=0,
            bootstrapped_units=0,
            pending_bootstrap_units=0,
            is_bootstrap_complete=False,
        )
    profiles = tuple(to_search_profile(resp) for resp in active_responses)
    plan = CollectionPlanner(state_store, clock=clock).plan(profiles)
    total_units = len(plan.units)
    pending_units = sum(1 for u in plan.units if u.mode == CollectionMode.BOOTSTRAP)
    bootstrapped_units = total_units - pending_units
    return BootstrapSummary(
        total_units=total_units,
        bootstrapped_units=bootstrapped_units,
        pending_bootstrap_units=pending_units,
        is_bootstrap_complete=total_units > 0 and pending_units == 0,
    )


def has_configured_ai_key(settings_manager: object | None) -> bool:
    """Return True when the AI matching settings manager holds a non-empty key."""
    if settings_manager is None:
        return False
    get_settings = getattr(settings_manager, "get_settings", None)
    if not callable(get_settings):
        return False
    cfg = get_settings()
    return bool(getattr(cfg, "openrouter_api_key", ""))


def _emit_bootstrap_completion_log(hooks: BootstrapHooks) -> None:
    if hooks.should_halt():
        hooks.emit("WARNING", "ORCHESTRATOR", "Bootstrap pipeline stopped cleanly.")
        _send_notification(
            hooks,
            NotificationInput(
                title="Bootstrap Crawl Stopped",
                message="Bootstrap pipeline stopped before completing all stages.",
                notif_type="warning",
                action_route="/hunt-logs",
            ),
        )
        return
    summary = hooks.get_summary()
    if summary.is_bootstrap_complete:
        hooks.emit(
            "INFO",
            "ORCHESTRATOR",
            f"Bootstrap completed ({summary.bootstrapped_units}/"
            f"{summary.total_units} batches). Click Start Incremental Crawl next.",
        )
        _send_notification(
            hooks,
            NotificationInput(
                title="Bootstrap Crawl Complete",
                message=(
                    f"Completed {summary.bootstrapped_units}/{summary.total_units} "
                    "search batch(es). Ready to start Incremental Crawl."
                ),
                notif_type="crawl",
                action_route="/dashboard",
            ),
        )
        return
    hooks.emit(
        "WARNING",
        "ORCHESTRATOR",
        f"Bootstrap sweep finished with {summary.pending_bootstrap_units} batch(es) "
        "still pending bootstrap (check board warnings/errors).",
    )
    _send_notification(
        hooks,
        NotificationInput(
            title="Bootstrap Needs Retry",
            message=(
                f"{summary.pending_bootstrap_units} batch(es) still need bootstrap "
                "due to board errors or rate throttles."
            ),
            notif_type="warning",
            action_route="/hunt-logs",
        ),
    )


async def execute_bootstrap_stages(hooks: BootstrapHooks, results_wanted: int) -> None:
    """Execute bootstrap crawl -> enrich -> AI match phases cleanly in background."""
    try:
        hooks.set_phase("CRAWLING")
        await hooks.run_crawl(results_wanted)
        if hooks.should_halt():
            hooks.emit("WARNING", "ORCHESTRATOR", "Bootstrap halted before enrichment.")
            _send_notification(
                hooks,
                NotificationInput(
                    title="Bootstrap Crawl Stopped",
                    message="Bootstrap crawl stopped before enrichment phase.",
                    notif_type="warning",
                    action_route="/hunt-logs",
                ),
            )
            return

        hooks.set_phase("ENRICHING")
        hooks.emit(
            "INFO",
            "ORCHESTRATOR",
            "Bootstrap phase 2/3: Enriching discovered job descriptions...",
        )
        await hooks.run_enrich()
        if hooks.should_halt():
            hooks.emit("WARNING", "ORCHESTRATOR", "Bootstrap halted before AI match.")
            _send_notification(
                hooks,
                NotificationInput(
                    title="Bootstrap Crawl Stopped",
                    message="Bootstrap pipeline stopped before AI matching phase.",
                    notif_type="warning",
                    action_route="/hunt-logs",
                ),
            )
            return

        hooks.set_phase("AI_MATCHING")
        hooks.emit(
            "INFO",
            "ORCHESTRATOR",
            "Bootstrap phase 3/3: Evaluating enriched jobs with AI matcher...",
        )
        await hooks.run_match()
        _emit_bootstrap_completion_log(hooks)
    except PIPELINE_PRECONDITION_ERRORS as exc:
        hooks.emit("ERROR", "ORCHESTRATOR", f"Bootstrap stopped: {exc}")
        _send_notification(
            hooks,
            NotificationInput(
                title="Bootstrap Setup Incomplete",
                message=str(exc),
                notif_type="error",
                action_route="/profile",
            ),
        )
    except asyncio.CancelledError:
        hooks.emit("WARNING", "ORCHESTRATOR", "Bootstrap pipeline cancelled.")
        _send_notification(
            hooks,
            NotificationInput(
                title="Bootstrap Crawl Stopped",
                message="Bootstrap crawl was cancelled.",
                notif_type="warning",
                action_route="/hunt-logs",
            ),
        )
    except Exception as exc:
        err = format_diagnostic_error(exc)
        hooks.emit("ERROR", "ORCHESTRATOR", f"Bootstrap pipeline failed: {err}")
        _send_notification(
            hooks,
            NotificationInput(
                title="Bootstrap Crawl Failed",
                message=err,
                notif_type="error",
                action_route="/hunt-logs",
            ),
        )
    finally:
        hooks.finish()
