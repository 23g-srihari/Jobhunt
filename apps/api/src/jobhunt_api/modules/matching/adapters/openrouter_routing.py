"""Hybrid free-first routing, 20-RPM rate limiting, and Paid fallback recovery."""

import asyncio
import time
from collections import deque
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime
from typing import Literal

MAX_FREE_RPM = 20
FREE_WINDOW_SECONDS = 60.0
FREE_MIN_SPACING_SECONDS = 3.1
MAX_FREE_MODELS_PER_JOB = 3
FREE_MODEL_COOLDOWN_SECONDS = 120.0
CONGESTION_COOLDOWN_LADDER = (600.0, 1200.0, 1800.0)
_TIMER_EPSILON = 1e-6

DEFAULT_FREE_MODEL_POOL: tuple[str, ...] = (
    "qwen/qwen3-next-80b-a3b-instruct:free",
    "meta-llama/llama-3.3-70b-instruct:free",
    "deepseek/deepseek-r1-0528:free",
    "nvidia/nemotron-3-nano-30b-a3b:free",
    "openrouter/free",
)

TierMode = Literal["FREE", "FREE_PROBE", "PAID"]
ClockFn = Callable[[], float]
SleepFn = Callable[[float], Awaitable[None]]
UtcDateFn = Callable[[], str]


def _default_utc_date() -> str:
    return datetime.now(UTC).date().isoformat()


def _is_free_id(model_id: str) -> bool:
    cleaned = model_id.strip().lower()
    return cleaned.endswith(":free") or cleaned == "openrouter/free"


def build_free_model_pool(
    *,
    preferred_free_model: str = "",
    live_free_models: Sequence[str] = (),
) -> tuple[str, ...]:
    """Assemble deduplicated active :free models prioritized by quality."""
    live_set = {m.strip() for m in live_free_models if m.strip()}
    candidates: list[str] = []

    if _is_free_id(preferred_free_model):
        pref = preferred_free_model.strip()
        if not live_set or pref in live_set or pref == "openrouter/free":
            candidates.append(pref)

    for model_id in DEFAULT_FREE_MODEL_POOL:
        if not live_set or model_id in live_set or model_id == "openrouter/free":
            candidates.append(model_id)

    for live_id in live_free_models:
        cleaned = live_id.strip()
        if cleaned and _is_free_id(cleaned):
            candidates.append(cleaned)

    deduped = list(dict.fromkeys(candidates))
    return tuple(deduped) if deduped else DEFAULT_FREE_MODEL_POOL


class FreeTierRateLimiter:
    """Enforces <= 20 RPM rolling ceiling and minimum inter-request spacing."""

    def __init__(
        self,
        *,
        max_rpm: int = MAX_FREE_RPM,
        min_spacing_seconds: float = FREE_MIN_SPACING_SECONDS,
        clock: ClockFn = time.monotonic,
        sleeper: SleepFn = asyncio.sleep,
    ) -> None:
        self._max_rpm = max(1, max_rpm)
        self._min_spacing = max(0.0, min_spacing_seconds)
        self._clock = clock
        self._sleeper = sleeper
        self._lock = asyncio.Lock()
        self._timestamps: deque[float] = deque()

    async def acquire(self) -> None:
        """Wait until both inter-request spacing and 60s window permit a request."""
        async with self._lock:
            for _ in range(3):
                prev_now = self._clock()
                wait = self._compute_required_wait(prev_now)
                if wait <= _TIMER_EPSILON:
                    break
                await self._sleeper(wait)
                if self._clock() <= prev_now:
                    break
            now = self._clock()
            self._prune_expired(now)
            self._timestamps.append(now)

    def _compute_required_wait(self, now: float) -> float:
        self._prune_expired(now)
        spacing_wait = 0.0
        if self._timestamps:
            elapsed = now - self._timestamps[-1]
            spacing_wait = max(0.0, self._min_spacing - elapsed)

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

    def plan_attempts(self) -> tuple[TierMode, tuple[str, ...], bool]:
        """Select tier mode and ordered candidate models for one job evaluation."""
        self._check_utc_reset()
        if self._free_blocked_utc_date == self._utc_date_fn():
            return ("PAID", (self._paid_model,), False)

        now = self._clock()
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
        if (
            self._free_blocked_utc_date is not None
            and self._utc_date_fn() != self._free_blocked_utc_date
        ):
            self._free_blocked_utc_date = None
            self._active_tier = "FREE"
            self._congestion_until = 0.0
            self._congestion_step = 0
            self._model_cooldowns.clear()
            self._probe_in_flight = False

    def _pick_free_candidates(self, now: float) -> tuple[str, ...]:
        ordered = [
            self._free_pool[(self._sticky_index + offset) % len(self._free_pool)]
            for offset in range(len(self._free_pool))
        ]
        healthy = [m for m in ordered if now >= self._model_cooldowns.get(m, 0.0)]
        cooled = sorted(
            [m for m in ordered if m not in healthy],
            key=lambda m: self._model_cooldowns.get(m, 0.0),
        )
        combined = healthy + cooled
        return tuple(combined[: min(self._max_free_attempts, len(combined))])
