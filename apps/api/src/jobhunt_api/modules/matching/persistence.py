"""Persistence helper translating AI evaluation results into repository records."""

import contextlib
import inspect
import json
from collections.abc import Awaitable, Callable, Mapping, Sequence

from ..collection.storage.repository import ApprovedJobRecord, JobHuntRepository
from .adapters.openrouter_routing import build_free_model_pool
from .budget import PaidSpendGuard
from .contracts import JobMatchEvaluationResult, JobMatchTarget, MatchBatchReport
from .settings import MatchingSettings, MatchingSettingsManager

RemoteSpendProvider = Callable[[str], float | Awaitable[float | None] | None]
LiveFreeModelsProvider = Callable[[], Sequence[str] | Awaitable[Sequence[str]]]
LogEmitter = Callable[[str, str], None]


def build_approved_job_record(
    result: JobMatchEvaluationResult,
) -> ApprovedJobRecord:
    """Serialize validated AI match output into a SQLite ApprovedJobRecord."""
    return ApprovedJobRecord(
        matched_slot=result.best_slot,
        matched_name=result.best_resume_name,
        score=result.highest_score,
        rationale=result.key_match_summary,
        all_scores_json=json.dumps([e.model_dump() for e in result.evaluations]),
        experience_required_range=result.experience_required_range,
        top_matching_skills_json=json.dumps(result.top_matching_skills),
        critical_gaps_json=json.dumps(result.critical_gaps),
        salary_estimate=result.salary_estimate,
        interview_prep_topics_json=json.dumps(result.interview_prep_topics),
        interview_rounds_json=json.dumps(
            [r.model_dump() for r in result.interview_rounds]
        ),
        referral_message=result.referral_message,
    )


def save_match_evaluation(
    repo: JobHuntRepository,
    job_id: str,
    result: JobMatchEvaluationResult,
    threshold: int,
) -> str:
    """Persist APPROVED or REJECTED evaluation status and return outcome label."""
    if result.highest_score >= threshold:
        record = build_approved_job_record(result)
        repo.save_ai_evaluation_result(
            job_id=job_id, ai_status="APPROVED", approved_record=record
        )
        return "APPROVED"

    repo.save_ai_evaluation_result(
        job_id=job_id,
        ai_status="REJECTED",
        ai_score=result.highest_score,
        ai_remark=result.key_match_summary,
    )
    return "REJECTED"


def build_match_target(job: Mapping[str, object]) -> JobMatchTarget:
    """Convert a pending SQLite job row dictionary into a JobMatchTarget."""
    raw_posted = job.get("date_posted")
    return JobMatchTarget(
        job_id=str(job["job_id"]),
        role=str(job["role"]),
        company=str(job.get("company") or "Unknown"),
        location=str(job.get("location") or ""),
        description=str(job.get("description") or ""),
        is_remote=bool(job.get("is_remote", False)),
        date_posted=str(raw_posted) if raw_posted else None,
    )


def resolve_free_candidate_pool(
    preferred_free_model: str,
    cached_live_free: Sequence[str],
    live_provider: Callable[[], object] | None,
) -> tuple[str, ...]:
    """Assemble live :free pool from cached or synchronous provider results."""
    live_free: Sequence[str] = cached_live_free
    if not live_free and live_provider is not None:
        with contextlib.suppress(Exception):
            candidate = live_provider()
            if inspect.iscoroutine(candidate):
                candidate.close()
            elif not inspect.isawaitable(candidate) and isinstance(candidate, Sequence):
                live_free = tuple(str(m) for m in candidate)
    return build_free_model_pool(
        preferred_free_model=preferred_free_model,
        live_free_models=live_free,
    )


async def fetch_live_free_models(
    provider: LiveFreeModelsProvider | None,
    settings_mgr: MatchingSettingsManager | None,
    spend_guard: PaidSpendGuard,
) -> tuple[str, ...] | None:
    """Fetch live OpenRouter :free model IDs when Hybrid or free-only lock active."""
    if settings_mgr is None or provider is None:
        return None
    hybrid = settings_mgr.get_settings().hybrid_mode_enabled
    if not hybrid and not spend_guard.is_free_only_locked():
        return None
    with contextlib.suppress(Exception):
        supplied = provider()
        if inspect.isawaitable(supplied):
            supplied = await supplied
        return tuple(supplied)
    return None


async def sync_remote_spend_floor(
    provider: RemoteSpendProvider | None,
    settings_mgr: MatchingSettingsManager | None,
    spend_guard: PaidSpendGuard,
) -> None:
    """Best-effort remote OpenRouter /api/v1/key spend sync before running a batch."""
    if provider is None or settings_mgr is None:
        return
    api_key = settings_mgr.get_settings().openrouter_api_key.strip()
    if not api_key:
        return
    with contextlib.suppress(Exception):
        usage = provider(api_key)
        if inspect.isawaitable(usage):
            usage = await usage
        if isinstance(usage, int | float):
            clean_usd = max(0.0, float(usage))
            spend_guard.set_external_floor(clean_usd)
            settings_mgr.record_observed_remote_spend(clean_usd)


def record_eval_failure(
    repo: JobHuntRepository,
    emit_log: LogEmitter,
    target: JobMatchTarget,
    exc: BaseException,
    *,
    is_fatal: bool,
) -> str:
    """Persist FAILED status, emit batch diagnostic log, and return outcome token."""
    repo.save_ai_evaluation_result(job_id=target.job_id, ai_status="FAILED")
    if is_fatal:
        emit_log(
            "ERROR",
            f"AI circuit breaker tripped on '{target.role}' @ {target.company} "
            f"({target.job_id}) {format_exc_line(exc)}. Halting batch.",
        )
        return "CANCELLED"
    emit_log(
        "ERROR",
        f"AI evaluation error on '{target.role}' @ {target.company} "
        f"({target.job_id}) {format_exc_line(exc)}",
    )
    return "FAILED"


def format_runtime_model_label(
    settings: MatchingSettings,
    spend_guard: PaidSpendGuard,
) -> str:
    """Build concise active routing label for batch start Hunt Logs."""
    if spend_guard.is_manual_free_only() and not spend_guard.is_spend_cap_locked():
        return "free-only(manual)"
    if spend_guard.is_free_only_locked():
        return f"free-only(cap=${spend_guard.cap_usd:g})"
    if settings.hybrid_mode_enabled:
        return f"hybrid(free->{settings.selected_model})"
    return settings.selected_model


def format_batch_start_log(
    job_count: int,
    model_label: str,
    concurrency: int,
    threshold: int,
    conc_note: str = "",
) -> str:
    """Format startup Hunt Log summarizing active model, concurrency, and threshold."""
    note = f" [{conc_note}]" if conc_note else ""
    return (
        f"Starting AI matching batch: {job_count} jobs "
        f"(model={model_label}, concurrency={concurrency}{note}, "
        f"threshold={threshold}%)."
    )


def format_exc_line(exc: BaseException) -> str:
    """Format a bounded single-line exception summary for Hunt Logs."""
    detail = " ".join(str(exc).split())
    if len(detail) > 240:
        detail = f"{detail[:237]}..."
    tag = f"[{exc.__class__.__name__}]"
    return f"{tag}: {detail}" if detail else tag


def format_hybrid_pool_log(pool: Sequence[str], paid_model: str) -> str:
    """Format a concise Hunt Log summary of the active Hybrid :free candidate queue."""
    head = ", ".join(pool[:3]) if pool else "openrouter/free"
    extra = f" (+{len(pool) - 3} more)" if len(pool) > 3 else ""
    plural = "s" if len(pool) != 1 else ""
    return (
        f"Hybrid free pool ({len(pool)} candidate{plural}): "
        f"{head}{extra} -> paid fallback '{paid_model}'."
    )


def format_approved_model_tag(model_used: str, cached_tokens: int) -> str:
    """Format optional model and KV cache attribution tag for approved log lines."""
    if not model_used:
        return ""
    if cached_tokens > 0:
        return f" [model={model_used}, cache={cached_tokens:,} tok]"
    return f" [model={model_used}]"


def format_batch_model_summary(model_stats: Mapping[str, Sequence[int]]) -> str:
    """Format per-model request and KV cache breakdown for batch completion logs."""
    if not model_stats:
        return ""
    ordered = sorted(model_stats.items(), key=lambda entry: (-entry[1][0], entry[0]))
    parts = [f"{name} x{counts[0]}" for name, counts in ordered]
    total_cached = sum(counts[1] for counts in model_stats.values())
    cache_note = f" (KV cached {total_cached:,} tok)" if total_cached > 0 else ""
    return f" Models used: {', '.join(parts)}{cache_note}."


def build_batch_report_and_log(
    outcomes: list[str],
    elapsed_seconds: float,
    model_stats: Mapping[str, Sequence[int]],
) -> tuple[MatchBatchReport, str, str]:
    """Summarize outcomes into MatchBatchReport plus log level and message."""
    approved = sum(1 for o in outcomes if o == "APPROVED")
    rejected = sum(1 for o in outcomes if o == "REJECTED")
    failed = sum(1 for o in outcomes if o == "FAILED")
    cancelled = sum(1 for o in outcomes if o == "CANCELLED")
    duration = round(elapsed_seconds, 2)
    processed = approved + rejected + failed
    cancel_note = f", {cancelled} cancelled" if cancelled else ""
    lvl = "WARNING" if failed > 0 or cancelled > 0 else "INFO"
    model_note = format_batch_model_summary(model_stats)
    msg = (
        f"AI matching finished in {duration}s: {processed} evaluated "
        f"({approved} approved, {rejected} rejected, {failed} failed"
        f"{cancel_note}).{model_note}"
    )
    report = MatchBatchReport(
        total_processed=processed,
        approved_count=approved,
        rejected_count=rejected,
        failed_count=failed,
        duration_seconds=duration,
    )
    return report, lvl, msg


def build_empty_report() -> MatchBatchReport:
    """Return zeroed batch report when no resumes or pending jobs exist."""
    return MatchBatchReport(
        total_processed=0,
        approved_count=0,
        rejected_count=0,
        failed_count=0,
        duration_seconds=0.0,
    )
