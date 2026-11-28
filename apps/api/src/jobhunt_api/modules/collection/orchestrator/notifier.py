"""Orchestrator notification helpers persisting alerts and pulsing SSE."""

import contextlib
from collections.abc import Callable, Iterable

from ..contracts import JobSourceName
from ..observability import LogEvent, LogEventBroadcaster
from ..planning.models import SearchUnitState
from ..planning.outcomes import PlannedUnitOutcome, UnitOutcomeStatus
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


def trigger_code_red(
    repo: JobHuntRepository | None,
    broadcaster: LogEventBroadcaster | None,
    *,
    title: str,
    message: str,
    sources: tuple[str, ...] = (),
) -> bool:
    """Latch persistent Code Red scraper failure state, log it, and emit SSE."""
    if repo is None:
        return False
    log_msg = f"{title}: {message}"
    with contextlib.suppress(Exception):
        repo.trigger_code_red(title=title, message=message, sources=sources)
        repo.save_log(level="ERROR", source="CODE_RED", message=log_msg)
        if broadcaster is not None:
            with contextlib.suppress(Exception):
                broadcaster.publish(
                    LogEvent(level="ERROR", source="CODE_RED", message=log_msg)
                )
        return True
    return False


def clear_code_red(
    repo: JobHuntRepository | None,
    broadcaster: LogEventBroadcaster | None,
) -> bool:
    """Acknowledge active Code Red scraper alert, log it, and notify UIs."""
    if repo is None:
        return False
    clear_msg = "Code Red acknowledged and cleared."
    with contextlib.suppress(Exception):
        repo.acknowledge_code_red()
        repo.save_log(level="INFO", source="CODE_RED", message=clear_msg)
        if broadcaster is not None:
            with contextlib.suppress(Exception):
                broadcaster.publish(
                    LogEvent(level="INFO", source="CODE_RED", message=clear_msg)
                )
        return True
    return False


def notify_enrichment_scraper_error(
    repo: JobHuntRepository | None,
    broadcaster: LogEventBroadcaster | None,
    err: str,
) -> None:
    """Latch Code Red when description enrichment crashes unexpectedly."""
    trigger_code_red(
        repo,
        broadcaster,
        title="Code Red: Description Scraper Failed",
        message=f"Description enrichment crashed: {err}",
    )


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
    """Persist warning and raise Code Red per newly quarantined job board."""
    currently_quarantined = collect_quarantined_sources(states)
    newly = sorted(currently_quarantined - previously_quarantined, key=str)
    for source in newly:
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
    if newly:
        labels = ", ".join(s.value.title() for s in newly)
        trigger_code_red(
            repo,
            broadcaster,
            title="Code Red: Scraper Board Quarantined",
            message=(
                f"{labels} stopped after repeated parser/HTML failures. "
                "Update python-jobspy in Settings or stop crawl."
            ),
            sources=tuple(s.value for s in newly),
        )


def notify_failed_scraper_units(
    repo: JobHuntRepository | None,
    broadcaster: LogEventBroadcaster | None,
    unit_outcomes: Iterable[PlannedUnitOutcome],
) -> None:
    """Trigger Code Red when all boards fail on a unit with non-throttle errors."""
    failed_sources: list[str] = []
    sample_error = ""
    for outcome in unit_outcomes:
        if outcome.status is not UnitOutcomeStatus.FAILED:
            continue
        structural = sorted(outcome.failed_sources - outcome.throttled_sources, key=str)
        if not structural:
            continue
        for src in structural:
            failed_sources.append(src.value)
        if not sample_error:
            for summary in outcome.source_summaries:
                if summary.errors and summary.source.lower() in failed_sources:
                    sample_error = summary.errors[0]
                    break
    unique_sources = tuple(dict.fromkeys(failed_sources))
    if not unique_sources:
        return
    labels = ", ".join(s.title() for s in unique_sources)
    detail = f" ({sample_error})" if sample_error else ""
    msg = (
        f"All scrapers failed on batch ({labels}){detail}. "
        "Stop crawl or check Settings."
    )
    push_notification(
        repo,
        broadcaster,
        NotificationInput(
            title="Scraper Failure Detected",
            message=msg,
            notif_type="error",
            action_route="/hunt-logs",
        ),
    )
    trigger_code_red(
        repo,
        broadcaster,
        title="Code Red: JobHunt Scraper Failed",
        message=msg,
        sources=unique_sources,
    )


def notify_sweep_scraper_error(
    repo: JobHuntRepository | None,
    broadcaster: LogEventBroadcaster | None,
    run_id: str,
    err: str,
) -> None:
    """Record unexpected sweep scraper exception notification and Code Red alarm."""
    msg = f"Sweep {run_id} failed: {err}"
    push_notification(
        repo,
        broadcaster,
        NotificationInput(
            title="Collection Sweep Error",
            message=msg,
            notif_type="error",
            action_route="/hunt-logs",
        ),
    )
    trigger_code_red(
        repo,
        broadcaster,
        title="Code Red: Scraper Sweep Crashed",
        message=msg,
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
