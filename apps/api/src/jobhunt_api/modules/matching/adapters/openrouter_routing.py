"""Hybrid free-first routing, 20-RPM rate limiting, and Paid fallback recovery."""

import asyncio
import random
import time
from collections import deque
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime
from typing import Literal

MAX_FREE_RPM = 20
FREE_WINDOW_SECONDS = 60.0
FREE_MIN_SPACING_SECONDS = 3.1
FREE_DEFAULT_JITTER_SECONDS = 0.8
MAX_FREE_MODELS_PER_JOB = 3
FREE_MODEL_COOLDOWN_SECONDS = 120.0
CONGESTION_COOLDOWN_LADDER = (600.0, 1200.0, 1800.0)
FREE_POOL_RETRY_LADDER = (10.0, 25.0, 50.0)
MAX_FREE_POOL_BACKOFF_SECONDS = 60.0
_TIMER_EPSILON = 1e-6

OPENROUTER_FREE_ROUTER_ID = "openrouter/free"
DEFAULT_FREE_MODEL_POOL: tuple[str, ...] = (OPENROUTER_FREE_ROUTER_ID,)

_STRONG_FAMILY_MARKERS = ("qwen", "deepseek", "llama", "gemma", "mistral", "nvidia")
_NON_EVALUATOR_MARKERS = ("guard", "safeguard", "moderation", "shield")

TierMode = Literal["FREE", "FREE_PROBE", "PAID"]
ClockFn = Callable[[], float]
SleepFn = Callable[[float], Awaitable[None]]
UtcDateFn = Callable[[], str]


def _default_utc_date() -> str:
    return datetime.now(UTC).date().isoformat()


def _is_free_id(model_id: str) -> bool:
    cleaned = model_id.strip().lower()
    return cleaned.endswith(":free") or cleaned == OPENROUTER_FREE_ROUTER_ID


def compute_free_pool_backoff(
    round_idx: int, retry_after: float | None = None
) -> float:
    """Compute jittered cooldown wait before retrying rate-limited :free models."""
    if retry_after is not None and retry_after > 0:
        jittered = max(1.0, float(retry_after)) + random.uniform(0.5, 2.5)
        return min(jittered, MAX_FREE_POOL_BACKOFF_SECONDS)
    idx = min(max(0, round_idx), len(FREE_POOL_RETRY_LADDER) - 1)
    base = FREE_POOL_RETRY_LADDER[idx]
    return min(
        MAX_FREE_POOL_BACKOFF_SECONDS, max(2.0, base * random.uniform(0.75, 1.25))
    )


def _free_model_rank_key(
    model_id: str, context_length: int
) -> tuple[int, int, int, str]:
    lower = model_id.strip().lower()
    is_router = lower == OPENROUTER_FREE_ROUTER_ID
    is_non_eval = any(marker in lower for marker in _NON_EVALUATOR_MARKERS)
    is_strong_family = any(family in lower for family in _STRONG_FAMILY_MARKERS)
    return (
        0 if (is_router or is_non_eval) else 1,
        1 if is_strong_family else 0,
        max(0, int(context_length)),
        lower,
    )


def rank_free_model_ids(models: Sequence[tuple[str, int]]) -> tuple[str, ...]:
    """Dynamically rank live :free OpenRouter models by capability and context size."""
    unique: dict[str, int] = {}
    for raw_id, ctx in models:
        cleaned = raw_id.strip()
        if cleaned and _is_free_id(cleaned) and cleaned != OPENROUTER_FREE_ROUTER_ID:
            unique[cleaned] = max(unique.get(cleaned, 0), int(ctx))

    ranked = sorted(
        unique.items(),
        key=lambda item: _free_model_rank_key(item[0], item[1]),
        reverse=True,
    )
    ordered = [model_id for model_id, _ in ranked]
    ordered.append(OPENROUTER_FREE_ROUTER_ID)
    return tuple(ordered)


def build_free_model_pool(
    *,
    preferred_free_model: str = "",
    live_free_models: Sequence[str] = (),
) -> tuple[str, ...]:
    """Assemble live :free model pool dynamically with auto-router catch-all."""
    live_set = {m.strip() for m in live_free_models if m.strip()}
    candidates: list[str] = []

    if _is_free_id(preferred_free_model):
        pref = preferred_free_model.strip()
        if pref != OPENROUTER_FREE_ROUTER_ID and (not live_set or pref in live_set):
            candidates.append(pref)

    for live_id in live_free_models:
        cleaned = live_id.strip()
        if cleaned and _is_free_id(cleaned) and cleaned != OPENROUTER_FREE_ROUTER_ID:
            candidates.append(cleaned)

    candidates.append(OPENROUTER_FREE_ROUTER_ID)
    return tuple(dict.fromkeys(candidates))


class FreeTierRateLimiter:
    """Enforces <= 20 RPM rolling ceiling and minimum jittered spacing."""

    def __init__(
        self,
        *,
        max_rpm: int = MAX_FREE_RPM,
        min_spacing_seconds: float = FREE_MIN_SPACING_SECONDS,
        jitter_seconds: float = 0.0,
        clock: ClockFn = time.monotonic,
        sleeper: SleepFn = asyncio.sleep,
    ) -> None:
        self._max_rpm = max(1, max_rpm)
        self._min_spacing = max(0.0, min_spacing_seconds)
        self._jitter = max(0.0, jitter_seconds)
        self._clock = clock
        self._sleeper = sleeper
        self._lock = asyncio.Lock()
        self._timestamps: deque[float] = deque()

    async def acquire(self) -> None:
        """Wait until both jittered spacing and 60s window permit a request."""
        async with self._lock:
            jitter = random.uniform(0.0, self._jitter) if self._jitter > 0 else 0.0
            for idx in range(3):
                prev_now = self._clock()
                wait = self._compute_required_wait(
                    prev_now, spacing_jitter=jitter if idx == 0 else 0.0
                )
                if wait <= _TIMER_EPSILON:
                    break
                await self._sleeper(wait)
                if self._clock() <= prev_now:
                    break
            now = self._clock()
            self._prune_expired(now)
            self._timestamps.append(now)

    def _compute_required_wait(
        self, now: float, *, spacing_jitter: float = 0.0
    ) -> float:
        self._prune_expired(now)
        spacing_wait = 0.0
        if self._timestamps:
            elapsed = now - self._timestamps[-1]
            target_spacing = self._min_spacing + (
                spacing_jitter if self._min_spacing > 0 else 0.0
            )
            spacing_wait = max(0.0, target_spacing - elapsed)

        projected = now + spacing_wait + _TIMER_EPSILON
        while (
            self._timestamps
            and (projected - self._timestamps[0]) >= FREE_WINDOW_SECONDS
        ):
            self._timestamps.popleft()

        window_wait = 0.0
        if len(self._timestamps) >= self._max_rpm:
            oldest = self._timestamps[0]
            window_wait = max(0.0, (oldest + FREE_WINDOW_SECONDS) - now)
        return max(spacing_wait, window_wait)

    def _prune_expired(self, now: float) -> None:
        while (
            self._timestamps
            and (now - self._timestamps[0] + _TIMER_EPSILON) >= FREE_WINDOW_SECONDS
        ):
            self._timestamps.popleft()


class HybridModelRouter:
    """Coordinates Free Pool rotation, Paid spillover, and UTC/congestion recovery."""

    def __init__(
        self,
        paid_model: str,
        free_models: Sequence[str] = DEFAULT_FREE_MODEL_POOL,
        *,
        clock: ClockFn = time.monotonic,
        utc_date_fn: UtcDateFn = _default_utc_date,
        max_free_attempts: int = MAX_FREE_MODELS_PER_JOB,
    ) -> None:
        self._paid_model = paid_model.strip()
        clean_free = tuple(dict.fromkeys(m.strip() for m in free_models if m.strip()))
        self._free_pool = clean_free or DEFAULT_FREE_MODEL_POOL
        self._clock = clock
        self._utc_date_fn = utc_date_fn
        self._max_free_attempts = max(1, max_free_attempts)

        self._active_tier: Literal["FREE", "PAID"] = "FREE"
        self._sticky_index = 0
        self._model_cooldowns: dict[str, float] = {}
        self._retired_models: set[str] = set()
        self._retired_utc_date: str = self._utc_date_fn()
        self._congestion_until = 0.0
        self._congestion_step = 0
        self._free_blocked_utc_date: str | None = None
        self._probe_in_flight = False

    @property
    def active_tier(self) -> Literal["FREE", "PAID"]:
        """Return currently active execution tier (FREE or PAID)."""
        self._check_utc_reset()
        return self._active_tier

    @property
    def paid_model(self) -> str:
        """Return configured paid fallback model ID."""
        return self._paid_model

    @property
    def free_blocked_until_utc_date(self) -> str | None:
        """Return UTC date string blocking free tier when daily quota is exhausted."""
        return self._free_blocked_utc_date

    def plan_attempts(
        self, *, free_only: bool = False
    ) -> tuple[TierMode, tuple[str, ...], bool]:
        """Select tier mode and ordered candidate models for one job evaluation."""
        self._check_utc_reset()
        now = self._clock()
        if free_only:
            candidates = self._pick_free_candidates(now) or self._free_pool
            return ("FREE", candidates, False)

        if self._free_blocked_utc_date == self._utc_date_fn():
            return ("PAID", (self._paid_model,), False)

        if self._active_tier == "FREE":
            return ("FREE", self._pick_free_candidates(now), False)

        if now >= self._congestion_until and not self._probe_in_flight:
            self._probe_in_flight = True
            return ("FREE_PROBE", self._pick_free_candidates(now), True)

        return ("PAID", (self._paid_model,), False)

    def mark_free_model_failed(self, model: str, *, now: float | None = None) -> None:
        """Put a congested or flaky free model on brief cooldown and advance index."""
        current = self._clock() if now is None else now
        self._model_cooldowns[model] = current + FREE_MODEL_COOLDOWN_SECONDS
        self._advance_sticky_past(model)

    def mark_free_model_unavailable(self, model: str) -> None:
        """Evict a retired free model until next catalog refresh or UTC day."""
        self._model_cooldowns.pop(model, None)
        self._retired_models.add(model)
        self._advance_sticky_past(model)

    def _advance_sticky_past(self, model: str) -> None:
        if model in self._free_pool:
            idx = self._free_pool.index(model)
            if idx == self._sticky_index:
                self._sticky_index = (idx + 1) % len(self._free_pool)

    def mark_free_pool_congested(self, *, is_probe: bool = False) -> float:
        """Switch to Paid tier under exponential backoff after free attempts fail."""
        now = self._clock()
        if is_probe:
            self._congestion_step = min(
                self._congestion_step + 1, len(CONGESTION_COOLDOWN_LADDER) - 1
            )
        else:
            self._congestion_step = 0
        delay = CONGESTION_COOLDOWN_LADDER[self._congestion_step]
        self._congestion_until = now + delay
        self._active_tier = "PAID"
        self._probe_in_flight = False
        return delay

    def mark_daily_limit_exhausted(self) -> str:
        """Lock Free tier until 00:00 UTC next day and switch immediately to Paid."""
        today_utc = self._utc_date_fn()
        self._free_blocked_utc_date = today_utc
        self._active_tier = "PAID"
        self._probe_in_flight = False
        return today_utc

    def mark_free_success(self, model: str, *, was_probe: bool = False) -> bool:
        """Record healthy free evaluation; returns True when recovered from Paid."""
        self._model_cooldowns.pop(model, None)
        self._retired_models.discard(model)
        if model in self._free_pool:
            self._sticky_index = self._free_pool.index(model)
        self._probe_in_flight = False
        recovered = was_probe or self._active_tier == "PAID"
        self._active_tier = "FREE"
        self._congestion_until = 0.0
        self._congestion_step = 0
        return recovered

    def release_probe(self) -> None:
        """Ensure in-flight probe lock clears if caller aborts unexpectedly."""
        self._probe_in_flight = False

    def _check_utc_reset(self) -> None:
        today = self._utc_date_fn()
        if today != self._retired_utc_date:
            self._retired_models.clear()
            self._retired_utc_date = today
        if (
            self._free_blocked_utc_date is not None
            and today != self._free_blocked_utc_date
        ):
            self._free_blocked_utc_date = None
            self._active_tier = "FREE"
            self._congestion_until = 0.0
            self._congestion_step = 0
            self._model_cooldowns.clear()
            self._retired_models.clear()
            self._probe_in_flight = False

    def _pick_free_candidates(self, now: float) -> tuple[str, ...]:
        ordered = [
            self._free_pool[(self._sticky_index + offset) % len(self._free_pool)]
            for offset in range(len(self._free_pool))
        ]
        active = [m for m in ordered if m not in self._retired_models]
        if not active:
            return ()
        healthy = [m for m in active if now >= self._model_cooldowns.get(m, 0.0)]
        cooled = sorted(
            [m for m in active if m not in healthy],
            key=lambda m: self._model_cooldowns.get(m, 0.0),
        )
        combined = healthy + cooled
        return tuple(combined[: min(self._max_free_attempts, len(combined))])
