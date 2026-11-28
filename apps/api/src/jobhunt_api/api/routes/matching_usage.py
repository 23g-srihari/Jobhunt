"""API sub-router for OpenRouter token usage, spend cycle cap, and unlock."""

import contextlib
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request

from ...modules.collection.observability import LogEvent
from ...modules.collection.storage import (
    JobHuntRepository,
    ModelUsageSummary,
    TokenUsagePeriodSummary,
)
from ...modules.matching.adapters.openrouter_usage import (
    OpenRouterCreditUsage,
    fetch_openrouter_key_usage,
)
from ...modules.matching.budget import PaidSpendGuard, compute_cycle_spend
from ...modules.matching.settings import (
    MatchingSettings,
    MatchingSettingsManager,
    MatchingSettingsPublic,
    MatchingSettingsUpdate,
)
from ..schemas.matching import (
    FreeOnlyToggleRequest,
    MatchingTokenUsageResponse,
    ModelUsageView,
    OpenRouterCreditUsageView,
    TokenUsagePeriodView,
)
from .logs import BroadcasterDep

router = APIRouter()


def _get_repository(request: Request) -> JobHuntRepository:
    return request.app.state.repository  # type: ignore[no-any-return]


def _get_settings_manager(request: Request) -> MatchingSettingsManager:
    return request.app.state.matching_settings_manager  # type: ignore[no-any-return]


def emit_matching_log(
    repo: JobHuntRepository, broadcaster: BroadcasterDep, level: str, message: str
) -> None:
    """Publish matching telemetry event to SSE broadcaster and SQLite logs."""
    with contextlib.suppress(Exception):
        broadcaster.publish(LogEvent(level=level, source="AI_MATCHER", message=message))
    with contextlib.suppress(Exception):
        repo.save_log(level=level, source="AI_MATCHER", message=message)


def apply_settings_side_effects(
    repo: JobHuntRepository,
    broadcaster: BroadcasterDep,
    guard: PaidSpendGuard | None,
    changes: tuple[MatchingSettings, MatchingSettings, MatchingSettingsPublic],
) -> None:
    """Reset spend guard state on key/budget/pause changes and emit Hunt Logs."""
    prev, curr, updated = changes
    if (
        curr.openrouter_api_key
        and prev.api_key_fingerprint
        and curr.api_key_fingerprint != prev.api_key_fingerprint
    ):
        if guard is not None:
            guard.reset_external_floor()
        emit_matching_log(
            repo,
            broadcaster,
            "INFO",
            "OpenRouter API key replaced; initialized fresh "
            f"${curr.paid_spend_cap_usd:.2f} paid cycle.",
        )
    if (
        curr.paid_spend_cap_usd != prev.paid_spend_cap_usd
        and guard is not None
        and not guard.is_free_only_locked()
    ):
        guard.reset_lock_warning()
    if curr.manual_free_only != prev.manual_free_only:
        if guard is not None and not curr.manual_free_only:
            guard.reset_lock_warning()
        lvl = "WARNING" if curr.manual_free_only else "INFO"
        note = (
            "Manual Free-Only Mode enabled: paid models stopped; "
            "routing strictly to :free models (max 3 workers)."
            if curr.manual_free_only
            else "Manual Free-Only Mode disabled: paid/hybrid routing allowed "
            f"within ${curr.paid_spend_cap_usd:.2f} cycle."
        )
        emit_matching_log(repo, broadcaster, lvl, note)
    emit_matching_log(
        repo,
        broadcaster,
        "INFO",
        f"Updated AI matching settings (model={updated.selected_model}, "
        f"hybrid={updated.hybrid_mode_enabled}, free_only={updated.manual_free_only}, "
        f"budget=${updated.paid_spend_cap_usd:.2f}, "
        f"threshold={updated.match_threshold}%, concurrency={updated.concurrency}).",
    )


def _to_model_view(entry: ModelUsageSummary) -> ModelUsageView:
    return ModelUsageView(
        model=entry.model,
        is_free=entry.is_free,
        input_tokens=entry.input_tokens,
        cached_tokens=entry.cached_tokens,
        output_tokens=entry.output_tokens,
        total_tokens=entry.total_tokens,
        requests=entry.requests,
        cost_usd=entry.cost_usd,
    )


def _to_period_view(
    summary: TokenUsagePeriodSummary, *, fallback_cost_usd: float = 0.0
) -> TokenUsagePeriodView:
    has_paid = summary.requests > 0 and any(not m.is_free for m in summary.by_model)
    if summary.cost_usd > 0:
        effective_cost = summary.cost_usd
    elif has_paid and fallback_cost_usd > 0:
        effective_cost = round(fallback_cost_usd, 6)
    else:
        effective_cost = 0.0
    return TokenUsagePeriodView(
        input_tokens=summary.input_tokens,
        cached_tokens=summary.cached_tokens,
        output_tokens=summary.output_tokens,
        total_tokens=summary.total_tokens,
        requests=summary.requests,
        cost_usd=effective_cost,
        by_model=[_to_model_view(m) for m in summary.by_model],
    )


def _to_credit_view(
    credits: OpenRouterCreditUsage | None,
) -> OpenRouterCreditUsageView | None:
    if credits is None:
        return None
    return OpenRouterCreditUsageView(
        usage_usd=credits.usage_usd,
        usage_daily_usd=credits.usage_daily_usd,
        usage_weekly_usd=credits.usage_weekly_usd,
        usage_monthly_usd=credits.usage_monthly_usd,
        limit_usd=credits.limit_usd,
        limit_remaining_usd=credits.limit_remaining_usd,
        limit_reset=credits.limit_reset,
        account_balance_usd=credits.account_balance_usd,
        total_credits_usd=credits.total_credits_usd,
        free_requests_used=credits.free_requests_used,
        free_requests_limit=credits.free_requests_limit,
        free_requests_remaining=credits.free_requests_remaining,
        is_free_tier=credits.is_free_tier,
        label=credits.label,
    )


async def _fetch_credits_and_sync(
    request: Request,
    manager: MatchingSettingsManager,
    api_key: str,
) -> OpenRouterCreditUsage | None:
    credits_fetcher = getattr(request.app.state, "openrouter_usage_fetcher", None)
    credits = (
        await credits_fetcher(api_key)
        if callable(credits_fetcher)
        else await fetch_openrouter_key_usage(api_key)
    )
    engine = getattr(request.app.state, "matching_batch_engine", None)
    guard = getattr(engine, "spend_guard", None) if engine is not None else None
    if credits is not None:
        manager.record_observed_remote_spend(credits.usage_usd)
        if guard is not None:
            guard.set_external_floor(credits.usage_usd)
    return credits


def _build_usage_response(
    repo: JobHuntRepository,
    manager: MatchingSettingsManager,
    credits: OpenRouterCreditUsage | None,
) -> MatchingTokenUsageResponse:
    breakdown = repo.get_token_usage()
    settings = manager.get_settings()
    cap_usd = settings.paid_spend_cap_usd
    remote_floor = (
        credits.usage_usd if credits is not None else settings.observed_remote_spend_usd
    )
    all_time_view = _to_period_view(breakdown.all_time, fallback_cost_usd=remote_floor)
    cycle_spend, lifetime_spend, spend_cap_locked = compute_cycle_spend(
        breakdown.all_time.cost_usd,
        remote_floor,
        settings.spend_baseline_usd,
        settings.remote_spend_baseline_usd,
        cap_usd=cap_usd,
    )
    manual_locked = settings.manual_free_only
    cycle_remaining = max(0.0, round(cap_usd - cycle_spend, 6))
    return MatchingTokenUsageResponse(
        daily=_to_period_view(
            breakdown.daily,
            fallback_cost_usd=credits.usage_daily_usd if credits else 0.0,
        ),
        monthly=_to_period_view(
            breakdown.monthly,
            fallback_cost_usd=credits.usage_monthly_usd if credits else 0.0,
        ),
        yearly=_to_period_view(breakdown.yearly, fallback_cost_usd=remote_floor),
        all_time=all_time_view,
        selected_model=settings.selected_model,
        hybrid_mode_enabled=settings.hybrid_mode_enabled,
        paid_spend_cap_usd=cap_usd,
        lifetime_spend_usd=lifetime_spend,
        cycle_spend_usd=cycle_spend,
        cycle_remaining_usd=cycle_remaining,
        spend_baseline_usd=settings.spend_baseline_usd,
        budget_unlocked_at=settings.budget_unlocked_at,
        free_only_locked=spend_cap_locked or manual_locked,
        spend_cap_locked=spend_cap_locked,
        manual_free_only=manual_locked,
        last_model=breakdown.last_model,
        last_recorded_at=breakdown.last_recorded_at,
        synced_at=datetime.now(UTC).isoformat(),
        has_api_key=bool((settings.openrouter_api_key or "").strip()),
        openrouter_credits=_to_credit_view(credits),
    )


@router.get(
    "/usage",
    response_model=MatchingTokenUsageResponse,
    status_code=HTTPStatus.OK,
    summary="Get daily, monthly, and yearly OpenRouter token usage and price",
)
async def get_matching_token_usage(
    request: Request,
    repo: Annotated[JobHuntRepository, Depends(_get_repository)],
    manager: Annotated[MatchingSettingsManager, Depends(_get_settings_manager)],
) -> MatchingTokenUsageResponse:
    """Return local OpenRouter completion metrics, spend cycle state, and credits."""
    api_key = manager.get_settings().openrouter_api_key or ""
    credits = await _fetch_credits_and_sync(request, manager, api_key)
    return _build_usage_response(repo, manager, credits)


@router.post(
    "/usage/unlock-budget",
    response_model=MatchingTokenUsageResponse,
    status_code=HTTPStatus.OK,
    summary="Manually unlock a fresh paid spend budget cycle",
)
async def unlock_matching_budget_cycle(
    request: Request,
    repo: Annotated[JobHuntRepository, Depends(_get_repository)],
    manager: Annotated[MatchingSettingsManager, Depends(_get_settings_manager)],
    broadcaster: BroadcasterDep,
) -> MatchingTokenUsageResponse:
    """Reset current cycle baseline to start a fresh paid spend budget."""
    engine = getattr(request.app.state, "matching_batch_engine", None)
    cap_usd = manager.get_settings().paid_spend_cap_usd
    if engine is not None and engine.is_running:
        raise HTTPException(
            status_code=HTTPStatus.CONFLICT,
            detail=(
                f"Cannot unlock a new ${cap_usd:g} budget while AI matching is running."
            ),
        )
    api_key = manager.get_settings().openrouter_api_key or ""
    credits = await _fetch_credits_and_sync(request, manager, api_key)
    guard = getattr(engine, "spend_guard", None) if engine is not None else None
    local_spend = float(repo.get_token_usage().all_time.cost_usd)
    remote_spend = (
        float(credits.usage_usd)
        if credits is not None
        else (guard.external_floor_usd if guard is not None else 0.0)
    )
    updated = manager.unlock_new_budget(
        local_spend_usd=local_spend, remote_spend_usd=remote_spend
    )
    if guard is not None:
        guard.reset_lock_warning()
    manual_note = (
        " Manual Free-Only Mode remains active until paid models are re-enabled."
        if updated.manual_free_only
        else ""
    )
    emit_matching_log(
        repo,
        broadcaster,
        "INFO",
        f"Manual budget unlock: started a fresh ${cap_usd:.2f} paid spend cycle "
        f"(previous cycle spend archived).{manual_note}",
    )
    return _build_usage_response(repo, manager, credits)


@router.post(
    "/usage/free-only",
    response_model=MatchingTokenUsageResponse,
    status_code=HTTPStatus.OK,
    summary="Toggle manual Free-Only lock to stop or resume paid OpenRouter models",
)
async def toggle_manual_free_only_mode(
    payload: FreeOnlyToggleRequest,
    request: Request,
    repo: Annotated[JobHuntRepository, Depends(_get_repository)],
    manager: Annotated[MatchingSettingsManager, Depends(_get_settings_manager)],
    broadcaster: BroadcasterDep,
) -> MatchingTokenUsageResponse:
    """Allow immediate manual blocking or resuming of paid OpenRouter models."""
    engine = getattr(request.app.state, "matching_batch_engine", None)
    if engine is not None and engine.is_running and not payload.manual_free_only:
        raise HTTPException(
            status_code=HTTPStatus.CONFLICT,
            detail="Cannot re-enable paid models while AI matching is running.",
        )
    manager.set_spend_reader(lambda: float(repo.get_token_usage().all_time.cost_usd))
    updated = manager.update_settings(
        MatchingSettingsUpdate(manual_free_only=payload.manual_free_only)
    )
    guard = getattr(engine, "spend_guard", None) if engine is not None else None
    if guard is not None and not payload.manual_free_only:
        guard.reset_lock_warning()
    if payload.manual_free_only:
        emit_matching_log(
            repo,
            broadcaster,
            "WARNING",
            "Manual Free-Only Mode enabled: paid models stopped; routing strictly "
            "to :free models (max 3 workers).",
        )
    else:
        emit_matching_log(
            repo,
            broadcaster,
            "INFO",
            "Manual Free-Only Mode disabled: configured paid/hybrid model routing "
            f"allowed within ${updated.paid_spend_cap_usd:.2f} cycle.",
        )
    api_key = manager.get_settings().openrouter_api_key or ""
    credits = await _fetch_credits_and_sync(request, manager, api_key)
    return _build_usage_response(repo, manager, credits)
