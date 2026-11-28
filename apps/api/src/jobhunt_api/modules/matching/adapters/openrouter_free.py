"""Free-tier :free model pool rotation and jittered rate-limit retry runner."""

import asyncio
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import httpx

from ..contracts import JobMatchEvaluationResult
from .openrouter_protocol import (
    OpenRouterAuthenticationError,
    OpenRouterCompletionResult,
    OpenRouterCreditExhaustedError,
    OpenRouterDailyLimitError,
    OpenRouterError,
    OpenRouterModelUnavailableError,
    safe_exc_detail,
)
from .openrouter_routing import (
    FREE_POOL_RETRY_LADDER,
    FreeTierRateLimiter,
    HybridModelRouter,
    compute_free_pool_backoff,
)
from .openrouter_transport import OpenRouterTransport


@dataclass(slots=True)
class FreePoolContext:
    """Runtime dependencies for executing jittered :free candidate passes."""

    transport: OpenRouterTransport
    rate_limiter: FreeTierRateLimiter
    emit_log: Callable[[str, str], None]
    is_free_locked: Callable[[], bool]
    raise_locked: Callable[[], None]
    set_last_model: Callable[[str], None]
    build_result: Callable[[OpenRouterCompletionResult, str], JobMatchEvaluationResult]
    last_model: str = ""


async def _run_single_free_pass(
    ctx: FreePoolContext,
    router: HybridModelRouter,
    candidates: Sequence[str],
    prompt_parts: tuple[str, str],
    *,
    is_probe: bool,
) -> tuple[JobMatchEvaluationResult | None, float | None, bool]:
    static_prefix, dynamic_suffix = prompt_parts
    last_retry_after: float | None = None
    async with ctx.transport.free_slot():
        for model in candidates:
            await ctx.rate_limiter.acquire()
            try:
                completion = await ctx.transport.post_once(
                    model, static_prefix, dynamic_suffix
                )
                effective = completion.model_used or model
                parsed = ctx.build_result(completion, effective)
                if router.mark_free_success(model, was_probe=is_probe):
                    ctx.emit_log(
                        "INFO",
                        f"Free model '{effective}' recovered; "
                        "routing back to Free pool.",
                    )
                elif ctx.last_model != effective:
                    ctx.emit_log(
                        "INFO", f"Routing active: using :free model '{effective}'."
                    )
                ctx.set_last_model(effective)
                return parsed, None, False
            except OpenRouterAuthenticationError, OpenRouterCreditExhaustedError:
                raise
            except OpenRouterDailyLimitError as exc:
                if ctx.is_free_locked():
                    ctx.raise_locked()
                utc_day = router.mark_daily_limit_exhausted()
                ctx.set_last_model(router.paid_model)
                ctx.emit_log(
                    "WARNING",
                    f"OpenRouter daily :free quota reached ({utc_day} UTC): {exc}. "
                    f"Switching to Paid model '{router.paid_model}'.",
                )
                return None, None, True
            except OpenRouterModelUnavailableError as exc:
                router.mark_free_model_unavailable(model)
                ctx.emit_log(
                    "WARNING",
                    f"Free model '{model}' unavailable ({safe_exc_detail(exc)}); "
                    "evicted & rotating.",
                )
            except (OpenRouterError, ValueError, httpx.HTTPError) as exc:
                retry_after = getattr(exc, "retry_after", None)
                if isinstance(retry_after, int | float) and retry_after > 0:
                    last_retry_after = float(retry_after)
                router.mark_free_model_failed(model)
                ctx.emit_log(
                    "WARNING",
                    f"Free model '{model}' failed ({safe_exc_detail(exc)}); rotating.",
                )
    return None, last_retry_after, False


async def try_free_pool_with_backoff(
    ctx: FreePoolContext,
    router: HybridModelRouter,
    candidates: Sequence[str],
    prompt_parts: tuple[str, str],
    *,
    is_probe: bool,
) -> JobMatchEvaluationResult | None:
    """Rotate :free candidates; wait with jittered backoff when free-only locked."""
    max_rounds = 1 + len(FREE_POOL_RETRY_LADDER)
    current = candidates
    for round_idx in range(max_rounds):
        parsed, retry_after, daily_tripped = await _run_single_free_pass(
            ctx, router, current, prompt_parts, is_probe=is_probe
        )
        if parsed is not None:
            return parsed
        if daily_tripped:
            return None
        if not ctx.is_free_locked():
            break
        if round_idx >= len(FREE_POOL_RETRY_LADDER):
            ctx.raise_locked()
        delay = compute_free_pool_backoff(round_idx, retry_after)
        ctx.emit_log(
            "WARNING",
            f"All {len(current)} :free models rate-limited/busy; waiting "
            f"{delay:.1f}s (jittered backoff, retry {round_idx + 1}/"
            f"{len(FREE_POOL_RETRY_LADDER)}) before retrying :free pool.",
        )
        await asyncio.sleep(delay)
        _, current, _ = router.plan_attempts(free_only=True)

    if ctx.is_free_locked():
        ctx.raise_locked()
    cooldown = router.mark_free_pool_congested(is_probe=is_probe)
    ctx.set_last_model(router.paid_model)
    mins = max(1, int(cooldown // 60))
    ctx.emit_log(
        "WARNING",
        f"All {len(current)} free models unavailable/429; using Paid model "
        f"'{router.paid_model}' for {mins}m before next probe.",
    )
    return None
