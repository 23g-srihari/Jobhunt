"""Precondition, blackout, and setup helpers for orchestrated hunts."""

from collections.abc import Callable
from datetime import datetime

from ..contracts import JobSourceName, SearchProfile, SearchProfileResponse
from ..observability import LogEventBroadcaster
from ..planning.models import CollectionMode, CollectionPlan
from ..planning.outcomes import (
    PlannedCollectionResult,
    PlannedUnitOutcome,
    SourceRunSummary,
)
from ..profiles.service import SearchProfileService
from ..runners import JobDescriptionEnricher
from ..scheduler import is_in_afternoon_blackout, is_in_night_blackout
from ..storage import JobHuntRepository
from .models import (
    BlackoutBlockedError,
    ConfigurationLimitExceededError,
    CrawlRunOutcome,
    NoActiveBatchesError,
    NoResumesConfiguredError,
    OrchestratorRunStatus,
)

MAX_RESUMES = 4
MAX_TARGET_ROLES = 5


def ensure_aware(dt: datetime) -> datetime:
    """Attach host local timezone when naive datetime is returned."""
    return dt if dt.tzinfo is not None else dt.astimezone()


def ensure_not_in_blackout(now: datetime) -> None:
    """Raise BlackoutBlockedError when timestamp falls inside a blackout."""
    if is_in_afternoon_blackout(now):
        raise BlackoutBlockedError(
            "Crawl blocked by afternoon blackout window (16:00 - 18:00)."
        )
    if is_in_night_blackout(now):
        raise BlackoutBlockedError(
            "Crawl blocked by overnight blackout window (23:30 - 09:00)."
        )


def create_default_enricher(
    repository: JobHuntRepository,
    broadcaster: LogEventBroadcaster,
) -> JobDescriptionEnricher:
    """Instantiate the default JobSpy description enricher."""
    from ..adapters.jobspy import JobSpyDescriptionFetcher

    return JobDescriptionEnricher(
        repository=repository,
        fetcher=JobSpyDescriptionFetcher(),
        broadcaster=broadcaster,
    )


def to_search_profile(response: SearchProfileResponse) -> SearchProfile:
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


def count_configured_resumes(resume_manager: object) -> tuple[int, bool]:
    """Count stored resumes and verify at least one valid resume exists."""
    list_fn = getattr(resume_manager, "list_resumes", None)
    if callable(list_fn):
        listing = list_fn()
        resumes = getattr(listing, "resumes", ())
        can_start = bool(getattr(listing, "can_start_collection", len(resumes) > 0))
        return len(resumes), can_start

    has_any_fn = getattr(resume_manager, "has_any_resumes", None)
    if callable(has_any_fn):
        has_any = bool(has_any_fn())
        return (1 if has_any else 0), has_any
    return 0, False


def inspect_readiness(
    resume_manager: object,
    profile_service: SearchProfileService,
) -> tuple[int, int, int, list[str]]:
    """Inspect resume (1-4) and target role (1-5) readiness for UI & routes."""
    resumes_count, has_valid_resumes = count_configured_resumes(resume_manager)
    active_profiles = profile_service.list_profiles(active_only=True)
    active_roles_count = len(active_profiles)
    batches_count = sum(len(p.keywords_list) for p in active_profiles)

    missing: list[str] = []
    if resumes_count < 1 or not has_valid_resumes:
        missing.append("At least 1 markdown resume is required.")
    elif resumes_count > MAX_RESUMES:
        missing.append(
            f"Maximum {MAX_RESUMES} resumes allowed (currently {resumes_count})."
        )

    if batches_count == 0 or active_roles_count < 1:
        missing.append("At least 1 active search batch with location is required.")
    elif active_roles_count > MAX_TARGET_ROLES:
        missing.append(
            f"Maximum {MAX_TARGET_ROLES} active target roles allowed "
            f"(currently {active_roles_count})."
        )

    return resumes_count, active_roles_count, batches_count, missing


def validate_pipeline_preconditions(
    resume_manager: object | None,
    profile_service: SearchProfileService,
) -> tuple[SearchProfile, ...]:
    """Enforce 1-4 resumes and 1-5 active target roles; return SearchProfiles."""
    if resume_manager is not None:
        resumes_count, has_valid_resumes = count_configured_resumes(resume_manager)
        if resumes_count < 1 or not has_valid_resumes:
            raise NoResumesConfiguredError(
                "Cannot start collection: upload at least 1 "
                "valid markdown resume first."
            )
        if resumes_count > MAX_RESUMES:
            raise ConfigurationLimitExceededError(
                f"Maximum {MAX_RESUMES} resumes allowed (currently {resumes_count})."
            )

    active_responses = list(profile_service.list_profiles(active_only=True))
    if not active_responses:
        raise NoActiveBatchesError(
            "No active search batches configured. Please create at least one."
        )
    if len(active_responses) > MAX_TARGET_ROLES:
        raise ConfigurationLimitExceededError(
            f"Maximum {MAX_TARGET_ROLES} active target roles allowed "
            f"(currently {len(active_responses)})."
        )

    return tuple(to_search_profile(resp) for resp in active_responses)


def format_diagnostic_error(exc: BaseException) -> str:
    """Format single-line sanitized [ExceptionClass]: detail error text."""
    detail = " ".join(str(exc).split())
    if len(detail) > 280:
        detail = f"{detail[:277]}..."
    if detail:
        return f"[{exc.__class__.__name__}]: {detail}"
    return f"[{exc.__class__.__name__}]"


def format_sweep_start_message(
    run_id: str,
    roles_count: int,
    plan: CollectionPlan,
    results_wanted: int,
) -> str:
    """Build detailed sweep start log with roles, planned units, mode, and target."""
    total_units = len(plan.units)
    bootstrap_units = sum(
        1 for unit in plan.units if unit.mode is CollectionMode.BOOTSTRAP
    )
    incremental_units = total_units - bootstrap_units
    return (
        f"Starting crawl sweep {run_id}: {roles_count} role(s), "
        f"{total_units} unit(s) ({bootstrap_units} bootstrap, "
        f"{incremental_units} incremental), target={results_wanted}/board."
    )


def build_crawl_outcome(
    run_id: str,
    result: PlannedCollectionResult,
    saved_count: int,
    metrics: tuple[int, float],
    *,
    halted: bool = False,
) -> CrawlRunOutcome:
    """Build the CrawlRunOutcome with unit completion or early-halt summary."""
    purged_jobs, duration = metrics
    total_units = len(result.plan.units)
    verb = "halted early" if halted else "finished"
    status = (
        OrchestratorRunStatus.CANCELLED if halted else OrchestratorRunStatus.COMPLETED
    )
    message = (
        f"Sweep {run_id} {verb} in {duration}s "
        f"({len(result.unit_outcomes)}/{total_units} units): "
        f"{result.total_raw} raw, {saved_count} unique saved, "
        f"{result.duplicate_count} duplicates skipped."
    )
    return CrawlRunOutcome(
        status=status,
        run_id=run_id,
        batches_crawled=total_units,
        raw_jobs_found=result.total_raw,
        unique_jobs_saved=saved_count,
        duplicate_jobs_skipped=result.duplicate_count,
        purged_old_records=purged_jobs,
        duration_seconds=duration,
        message=message,
    )


def _entries_for_source_summary(
    outcome: PlannedUnitOutcome,
    summary: SourceRunSummary,
) -> list[tuple[str, str, str]]:
    board_src = summary.source.upper()
    throttled = {src.value.lower() for src in outcome.throttled_sources}
    hrs = outcome.hours_old_by_source.get(
        JobSourceName(summary.source.lower()), outcome.hours_old
    )
    ctx = (
        f"{outcome.unit.location}, {hrs}h {outcome.mode.value.upper()}, "
        f"{summary.elapsed_seconds:.1f}s"
    )
    if summary.status == "failed":
        reason = "; ".join(summary.errors) or "Board request failed."
        is_throttled = summary.source.lower() in throttled
        lvl = "WARNING" if is_throttled else "ERROR"
        prefix = "Throttled" if is_throttled else "Failed"
        return [
            (lvl, board_src, f"{prefix} on '{summary.keyword_group}' ({ctx}): {reason}")
        ]

    entries: list[tuple[str, str, str]] = []
    if summary.status == "partial" or summary.errors:
        err_text = "; ".join(summary.errors) or "Partial provider error."
        entries.append(
            (
                "INFO",
                board_src,
                f"Scanned '{summary.keyword_group}' ({ctx}): "
                f"{summary.found} jobs (partial).",
            )
        )
        entries.append(
            (
                "WARNING",
                board_src,
                f"Partial failure on '{summary.keyword_group}' ({ctx}): {err_text}",
            )
        )
    else:
        suffix = " (no matching postings in window)" if summary.found == 0 else ""
        entries.append(
            (
                "INFO",
                board_src,
                f"Scanned '{summary.keyword_group}' ({ctx}): {summary.found} "
                f"jobs{suffix}.",
            )
        )
    if summary.warnings:
        entries.append(
            (
                "WARNING",
                board_src,
                f"Provider warning on '{summary.keyword_group}' ({ctx}): "
                f"{'; '.join(summary.warnings)}",
            )
        )
    return entries


def emit_unit_outcome_logs(
    outcome: PlannedUnitOutcome,
    emit_fn: Callable[[str, str, str], None],
) -> None:
    """Emit all board-level log entries immediately after one unit finishes."""
    for summary in outcome.source_summaries:
        for lvl, src, msg in _entries_for_source_summary(outcome, summary):
            emit_fn(lvl, src, msg)


def collect_unit_log_entries(
    result: PlannedCollectionResult,
) -> list[tuple[str, str, str]]:
    """Build detailed (level, source, message) tuples for every board search unit."""
    entries: list[tuple[str, str, str]] = []
    for outcome in result.unit_outcomes:
        for summary in outcome.source_summaries:
            entries.extend(_entries_for_source_summary(outcome, summary))
    return entries
