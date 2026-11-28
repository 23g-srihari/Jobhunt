"""Hard paid-spend safety cap and manual free-only lock for OpenRouter routing."""

from collections.abc import Callable

PAID_SPEND_CAP_USD = 10.0
NEAR_CAP_WINDOW_USD = 0.05
FREE_ONLY_MAX_CONCURRENCY = 3


class PaidSpendGuard:
    """Tracks cycle OpenRouter USD spend and blocks paid calls when locked."""

    def __init__(
        self,
        spend_fn: Callable[[], float],
        cap_usd: float | Callable[[], float] = PAID_SPEND_CAP_USD,
        baseline_fn: Callable[[], tuple[float, float]] | None = None,
        manual_lock_fn: Callable[[], bool] | None = None,
        observed_remote_fn: Callable[[], float] | None = None,
    ) -> None:
        self._spend_fn = spend_fn
        self._cap_source = cap_usd
        self._baseline_fn = baseline_fn
        self._manual_lock_fn = manual_lock_fn
        self._observed_remote_fn = observed_remote_fn
        self._external_floor_usd = 0.0
        self._logged_lock = False

    @property
    def cap_usd(self) -> float:
        """Configured hard USD spend threshold per cycle."""
        raw = self._cap_source() if callable(self._cap_source) else self._cap_source
        return max(0.0, float(raw))

    @property
    def external_floor_usd(self) -> float:
        """Highest remote OpenRouter /api/v1/key USD total observed."""
        persisted = self._read_observed_remote()
        return max(self._external_floor_usd, persisted)

    def _read_observed_remote(self) -> float:
        if self._observed_remote_fn is None:
            return 0.0
        return max(0.0, float(self._observed_remote_fn()))

    def set_external_floor(self, spend_usd: float) -> None:
        """Raise spend floor when remote OpenRouter /api/v1/key reports higher usage."""
        clean = max(0.0, float(spend_usd))
        if clean > self._external_floor_usd:
            self._external_floor_usd = clean

    def reset_external_floor(self) -> None:
        """Clear remote key spend floor and lock warning flag on API key change."""
        self._external_floor_usd = 0.0
        self._logged_lock = False

    def reset_lock_warning(self) -> None:
        """Allow lock warning to log again after manual budget unlock."""
        self._logged_lock = False

    def _read_baselines(self) -> tuple[float, float]:
        if self._baseline_fn is None:
            return (0.0, 0.0)
        local_base, remote_base = self._baseline_fn()
        return max(0.0, float(local_base)), max(0.0, float(remote_base))

    def lifetime_spend_usd(self) -> float:
        """Return cumulative lifetime USD spend observed across SQLite and remote."""
        local = max(0.0, float(self._spend_fn()))
        return round(max(local, self.external_floor_usd), 6)

    def current_spend_usd(self) -> float:
        """Return current budget cycle USD spend above saved baselines."""
        local = max(0.0, float(self._spend_fn()))
        local_base, remote_base = self._read_baselines()
        local_delta = max(0.0, local - local_base)
        remote_delta = max(0.0, self.external_floor_usd - remote_base)
        return round(max(local_delta, remote_delta), 6)

    def remaining_usd(self) -> float:
        """Return remaining paid USD budget in the current cycle."""
        return max(0.0, round(self.cap_usd - self.current_spend_usd(), 6))

    def is_manual_free_only(self) -> bool:
        """Return True when user manually disabled paid OpenRouter models."""
        if self._manual_lock_fn is None:
            return False
        return bool(self._manual_lock_fn())

    def is_spend_cap_locked(self) -> bool:
        """Return True when cycle spend reaches or exceeds the paid spend cap."""
        return self.current_spend_usd() >= self.cap_usd

    def is_free_only_locked(self) -> bool:
        """Return True when manual lock or spend cap forces :free routing."""
        return self.is_manual_free_only() or self.is_spend_cap_locked()

    def is_near_cap(self) -> bool:
        """Return True when remaining paid budget is under $0.05 before cap."""
        if self.is_free_only_locked():
            return False
        rem = self.remaining_usd()
        return 0.0 < rem < NEAR_CAP_WINDOW_USD

    def resolve_runtime_concurrency(
        self, requested: int, *, hybrid: bool = False
    ) -> tuple[int, str]:
        """Clamp batch concurrency when locked to :free or near paid spend cap."""
        base = max(1, int(requested))
        cap = self.cap_usd
        if self.is_free_only_locked():
            capped = min(base, FREE_ONLY_MAX_CONCURRENCY)
            reason = (
                "manual free-only mode"
                if self.is_manual_free_only() and not self.is_spend_cap_locked()
                else f"free-only ${cap:g} cap"
            )
            note = f"capped from {base}: {reason}" if capped < base else ""
            return capped, note
        if self.is_near_cap() and base > 1:
            rem = self.remaining_usd()
            mode_tag = "hybrid " if hybrid else ""
            return (
                1,
                f"throttled {mode_tag}from {base}: ${rem:.4f} left before ${cap:g} cap",
            )
        return base, ""

    def consume_lock_warning(self) -> float | None:
        """Return current cycle USD spend once on first transition into free-only."""
        if not self.is_free_only_locked() or self._logged_lock:
            return None
        self._logged_lock = True
        return self.current_spend_usd()

    def format_lock_message(self, selected_model: str = "") -> str:
        """Build Hunt Log warning when free-only mode overrides paid routing."""
        model_note = f" (overriding '{selected_model}')" if selected_model else ""
        if self.is_manual_free_only() and not self.is_spend_cap_locked():
            return (
                f"Manual Free-Only Mode is active{model_note}; routing all "
                f"evaluations strictly to :free models "
                f"(max {FREE_ONLY_MAX_CONCURRENCY} workers)."
            )
        spent = self.current_spend_usd()
        cap = self.cap_usd
        return (
            f"Paid spend cap (${cap:.2f}) reached (${spent:.4f} spent)"
            f"{model_note}; locking all evaluations strictly to :free models "
            f"(max {FREE_ONLY_MAX_CONCURRENCY} workers)."
        )

    def format_exhausted_error(self) -> str:
        """Build actionable error when paid models are locked and :free pool fails."""
        if self.is_manual_free_only() and not self.is_spend_cap_locked():
            return (
                "Manual Free-Only Mode is active (re-enable paid models in "
                "Settings/Profile to allow paid routing) and all :free models "
                "are currently rate-limited or unavailable."
            )
        spent = self.current_spend_usd()
        cap = self.cap_usd
        return (
            f"Paid spend limit of ${cap:.2f} reached (${spent:.4f} spent); "
            f"free-only mode is locked (use Unlock ${cap:g} Budget in "
            "Settings/Profile to resume paid routing) and all :free models "
            "are currently rate-limited or unavailable."
        )


def compute_cycle_spend(
    local_all_time_cost_usd: float,
    remote_key_usage_usd: float | None = None,
    local_baseline_usd: float = 0.0,
    remote_baseline_usd: float = 0.0,
    cap_usd: float = PAID_SPEND_CAP_USD,
) -> tuple[float, float, bool]:
    """Compute cycle spend, lifetime USD, and cap lock from OpenRouter totals."""
    local = max(0.0, float(local_all_time_cost_usd))
    remote = max(0.0, float(remote_key_usage_usd or 0.0))
    local_delta = max(0.0, local - max(0.0, float(local_baseline_usd)))
    remote_delta = max(0.0, remote - max(0.0, float(remote_baseline_usd)))
    cycle_spend = round(max(local_delta, remote_delta), 6)
    lifetime = round(max(local, remote), 6)
    effective_cap = max(0.0, float(cap_usd))
    return cycle_spend, lifetime, cycle_spend >= effective_cap
