"""Orchestrator notification helpers persisting alerts and pulsing SSE."""

import contextlib
from collections.abc import Callable, Iterable

from ..contracts import JobSourceName
from ..observability import LogEvent, LogEventBroadcaster
from ..planning.models import SearchUnitState
from ..storage import JobHuntRepository, NotificationInput


def push_notification(
    repo: JobHuntRepository | None,
    broadcaster: LogEventBroadcaster | None,
    entry: NotificationInput,
) -> bool:
    """Persist notification to SQLite and publish a lightweight SSE signal."""
    if repo is None:
        return False
    with contextlib.suppress(Exception):
        created = repo.add_notification(entry)
        if created is None:
            return False
        if broadcaster is not None:
            with contextlib.suppress(Exception):
                broadcaster.publish(
                    LogEvent(level="INFO", source="NOTIFICATION", message=entry.title)
                )
        return True
    return False


def collect_quarantined_sources(
    states: Iterable[SearchUnitState],
) -> set[JobSourceName]:
    """Collect the distinct set of currently quarantined boards across units."""
    return {source for state in states for source in state.quarantined_sources}


def notify_newly_quarantined(
    repo: JobHuntRepository,
    broadcaster: LogEventBroadcaster | None,
    previously_quarantined: set[JobSourceName],
    states: Iterable[SearchUnitState],
) -> None:
    """Persist one deduplicated warning per newly quarantined board."""
    currently_quarantined = collect_quarantined_sources(states)
    for source in sorted(currently_quarantined - previously_quarantined, key=str):
        label = source.value.title()
        push_notification(
            repo,
            broadcaster,
            NotificationInput(
                title=f"{label} Board Quarantined",
                message=(
                    f"{label} was paused after repeated parser failures. "
                    "Check or update python-jobspy in Settings."
                ),
                notif_type="warning",
                action_route="/settings",
                dedupe_key=f"quarantine-{source.value}",
            ),
        )


def announce_bootstrap_started(
    emit: Callable[[str, str, str], None],
    notify: Callable[[NotificationInput], None],
) -> None:
    """Emit log and notification when 15-day bootstrap pipeline begins."""
    emit(
        "INFO",
        "ORCHESTRATOR",
        "Bootstrap crawl started: 15-day history crawl -> enrich -> AI match.",
    )
    notify(
        NotificationInput(
            title="Bootstrap Crawl Started",
            message="15-day history crawl started across active target roles.",
            notif_type="sync",
            action_route="/dashboard",
        )
    )


def announce_scheduler_started(
    emit: Callable[[str, str, str], None],
    notify: Callable[[NotificationInput], None],
    status_message: str,
) -> None:
    """Emit log and notification when daily scheduler loop starts."""
    emit(
        "INFO",
        "SCHEDULER",
        f"Background daily crawl scheduler started ({status_message})",
    )
    notify(
        NotificationInput(
            title="Incremental Crawl Started",
            message=f"Daily 5-slot crawl scheduler is active ({status_message}).",
            notif_type="sync",
            action_route="/dashboard",
        )
    )


def announce_stop_requested(
    emit: Callable[[str, str, str], None],
    notify: Callable[[NotificationInput], None],
    *,
    was_scheduler: bool,
    was_active: bool,
) -> None:
    """Emit log and notification when scheduler or active pipeline stops."""
    if was_scheduler:
        emit("INFO", "SCHEDULER", "Background daily crawl scheduler stopped.")
        notify(
            NotificationInput(
                title="Incremental Crawl Stopped",
                message="Background daily crawl scheduler has been stopped.",
                notif_type="system",
                action_route="/dashboard",
            )
        )
    elif was_active:
        emit(
            "INFO",
            "ORCHESTRATOR",
            "Stop requested; halting active bootstrap pipeline cleanly.",
        )


def request_matching_stop(matching_engine: object | None) -> None:
    """Request graceful stop on matching engine when running."""
    stop_fn = getattr(matching_engine, "request_stop", None)
    if callable(stop_fn) and getattr(matching_engine, "is_running", False):
        stop_fn()
