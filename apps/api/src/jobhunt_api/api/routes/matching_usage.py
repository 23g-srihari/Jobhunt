"""API sub-router for daily, monthly, and yearly AI token usage and price."""

from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from ...modules.collection.storage import (
    JobHuntRepository,
    ModelUsageSummary,
    TokenUsagePeriodSummary,
)
from ...modules.matching.adapters.openrouter_usage import (
    OpenRouterCreditUsage,
    fetch_openrouter_key_usage,
)
from ...modules.matching.settings import MatchingSettingsManager

router = APIRouter()


class ModelUsageView(BaseModel):
    """Per-model token counts, cache hits, requests, and USD spend for one window."""

    model: str
    is_free: bool = False
    input_tokens: int
    cached_tokens: int = 0
    output_tokens: int
    total_tokens: int
    requests: int
    cost_usd: float = 0.0


class TokenUsagePeriodView(BaseModel):
    """Token counts, cache hits, USD spend, and per-model breakdown for one window."""

    input_tokens: int
    cached_tokens: int = 0
    output_tokens: int
    total_tokens: int
    requests: int
    cost_usd: float = 0.0
    by_model: list[ModelUsageView] = Field(default_factory=list)


class OpenRouterCreditUsageView(BaseModel):
    """Live USD spend and balance returned by OpenRouter /api/v1/key."""

    usage_usd: float
    usage_daily_usd: float
    usage_weekly_usd: float
    usage_monthly_usd: float
    limit_usd: float | None = None
    limit_remaining_usd: float | None = None
    is_free_tier: bool = False
    label: str | None = None


class MatchingTokenUsageResponse(BaseModel):
    """Combined local token breakdown and optional live OpenRouter credit stats."""

    daily: TokenUsagePeriodView
    monthly: TokenUsagePeriodView
    yearly: TokenUsagePeriodView
    all_time: TokenUsagePeriodView
    last_model: str | None = None
    last_recorded_at: str | None = None
    has_api_key: bool = False
    openrouter_credits: OpenRouterCreditUsageView | None = None


def _get_repository(request: Request) -> JobHuntRepository:
    return request.app.state.repository  # type: ignore[no-any-return]


def _get_settings_manager(request: Request) -> MatchingSettingsManager:
    return request.app.state.matching_settings_manager  # type: ignore[no-any-return]


def _to_model_view(item: ModelUsageSummary) -> ModelUsageView:
    return ModelUsageView(
        model=item.model,
        is_free=item.is_free,
        input_tokens=item.input_tokens,
        cached_tokens=item.cached_tokens,
        output_tokens=item.output_tokens,
        total_tokens=item.total_tokens,
        requests=item.requests,
        cost_usd=item.cost_usd,
    )


def _to_period_view(
    summary: TokenUsagePeriodSummary,
    *,
    fallback_cost_usd: float = 0.0,
) -> TokenUsagePeriodView:
    effective_cost = (
        summary.cost_usd
        if summary.cost_usd > 0
        else round(max(0.0, fallback_cost_usd), 6)
    )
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
        is_free_tier=credits.is_free_tier,
        label=credits.label,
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
    """Return local input/cached/output tokens, per-model stats, and balance."""
    breakdown = repo.get_token_usage()
    api_key = manager.get_settings().openrouter_api_key or ""
    credits_fetcher = getattr(request.app.state, "openrouter_usage_fetcher", None)
    credits = (
        await credits_fetcher(api_key)
        if callable(credits_fetcher)
        else await fetch_openrouter_key_usage(api_key)
    )
    daily_fallback = credits.usage_daily_usd if credits else 0.0
    monthly_fallback = credits.usage_monthly_usd if credits else 0.0
    yearly_fallback = credits.usage_usd if credits else 0.0
    return MatchingTokenUsageResponse(
        daily=_to_period_view(breakdown.daily, fallback_cost_usd=daily_fallback),
        monthly=_to_period_view(breakdown.monthly, fallback_cost_usd=monthly_fallback),
        yearly=_to_period_view(breakdown.yearly, fallback_cost_usd=yearly_fallback),
        all_time=_to_period_view(breakdown.all_time, fallback_cost_usd=yearly_fallback),
        last_model=breakdown.last_model,
        last_recorded_at=breakdown.last_recorded_at,
        has_api_key=bool(api_key.strip()),
        openrouter_credits=_to_credit_view(credits),
    )
