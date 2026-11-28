"""Domain contracts and pure transition helpers for AI matching settings."""

import hashlib

from pydantic import BaseModel, ConfigDict, Field

DEFAULT_SELECTED_MODEL = "deepseek/deepseek-chat"
DEFAULT_FALLBACK_MODEL = "openrouter/free"
DEFAULT_CONCURRENCY = 5
HYBRID_DEFAULT_CONCURRENCY = 3
DEFAULT_MATCH_THRESHOLD = 70
DEFAULT_PAID_SPEND_CAP_USD = 10.0
MIN_CONCURRENCY = 1
MAX_CONCURRENCY = 50
MIN_MATCH_THRESHOLD = 50
MAX_MATCH_THRESHOLD = 95
MIN_PAID_SPEND_CAP_USD = 0.5
MAX_PAID_SPEND_CAP_USD = 500.0


def hash_api_key(raw_key: str) -> str:
    """Return non-secret SHA-256 fingerprint for tracking genuine key switches."""
    cleaned = raw_key.strip()
    if not cleaned:
        return ""
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()


def mask_api_key(raw_key: str) -> str:
    """Mask OpenRouter API key for safe UI display, preserving prefix and tail."""
    key = raw_key.strip()
    if not key:
        return ""
    if key.startswith("sk-or-") and len(key) >= 16:
        return f"sk-or-v1-{'*' * 16}{key[-4:]}"
    if len(key) > 12:
        return f"{key[:4]}{'*' * (len(key) - 8)}{key[-4:]}"
    if len(key) > 6:
        return f"{key[:2]}{'*' * (len(key) - 4)}{key[-2:]}"
    return "*" * len(key)


def is_masked_key(key_candidate: str) -> bool:
    """Return True if candidate string contains masking asterisks."""
    return "*" in key_candidate


def is_free_model_id(model_id: str) -> bool:
    """Return True if model identifier targets OpenRouter :free routing."""
    cleaned = model_id.strip().lower()
    return cleaned.endswith(":free") or cleaned == "openrouter/free"


def clamp_paid_spend_cap(value: object) -> float:
    """Clamp persisted spend cap cleanly into supported USD bounds."""
    try:
        numeric = round(float(value), 2)  # type: ignore[arg-type]
    except TypeError, ValueError:
        return DEFAULT_PAID_SPEND_CAP_USD
    return min(MAX_PAID_SPEND_CAP_USD, max(MIN_PAID_SPEND_CAP_USD, numeric))


class MatchingSettings(BaseModel):
    """Domain representation of matching engine configuration."""

    model_config = ConfigDict(frozen=True)

    openrouter_api_key: str = ""
    api_key_fingerprint: str = ""
    selected_model: str = DEFAULT_SELECTED_MODEL
    fallback_model: str = DEFAULT_FALLBACK_MODEL
    hybrid_mode_enabled: bool = False
    manual_free_only: bool = False
    concurrency: int = Field(
        default=DEFAULT_CONCURRENCY, ge=MIN_CONCURRENCY, le=MAX_CONCURRENCY
    )
    match_threshold: int = Field(
        default=DEFAULT_MATCH_THRESHOLD,
        ge=MIN_MATCH_THRESHOLD,
        le=MAX_MATCH_THRESHOLD,
    )
    paid_spend_cap_usd: float = Field(
        default=DEFAULT_PAID_SPEND_CAP_USD,
        ge=MIN_PAID_SPEND_CAP_USD,
        le=MAX_PAID_SPEND_CAP_USD,
    )
    spend_baseline_usd: float = Field(default=0.0, ge=0.0)
    remote_spend_baseline_usd: float = Field(default=0.0, ge=0.0)
    observed_remote_spend_usd: float = Field(default=0.0, ge=0.0)
    budget_unlocked_at: str | None = None
    updated_at: str | None = None


class MatchingSettingsPublic(BaseModel):
    """Public settings safe for frontend transmission with masked key."""

    model_config = ConfigDict(frozen=True)

    masked_api_key: str = ""
    has_api_key: bool = False
    selected_model: str = DEFAULT_SELECTED_MODEL
    fallback_model: str = DEFAULT_FALLBACK_MODEL
    hybrid_mode_enabled: bool = False
    manual_free_only: bool = False
    concurrency: int = DEFAULT_CONCURRENCY
    match_threshold: int = DEFAULT_MATCH_THRESHOLD
    paid_spend_cap_usd: float = DEFAULT_PAID_SPEND_CAP_USD
    spend_baseline_usd: float = 0.0
    remote_spend_baseline_usd: float = 0.0
    budget_unlocked_at: str | None = None
    updated_at: str | None = None
    is_model_available: bool = True


class MatchingSettingsUpdate(BaseModel):
    """Payload for updating matching engine configuration."""

    model_config = ConfigDict(extra="forbid")

    openrouter_api_key: str | None = None
    clear_api_key: bool = False
    selected_model: str | None = None
    fallback_model: str | None = None
    hybrid_mode_enabled: bool | None = None
    manual_free_only: bool | None = None
    concurrency: int | None = Field(
        default=None, ge=MIN_CONCURRENCY, le=MAX_CONCURRENCY
    )
    match_threshold: int | None = Field(
        default=None, ge=MIN_MATCH_THRESHOLD, le=MAX_MATCH_THRESHOLD
    )
    paid_spend_cap_usd: float | None = Field(
        default=None, ge=MIN_PAID_SPEND_CAP_USD, le=MAX_PAID_SPEND_CAP_USD
    )


def to_public_settings(internal: MatchingSettings) -> MatchingSettingsPublic:
    """Convert internal matching settings into safe public response model."""
    return MatchingSettingsPublic(
        masked_api_key=mask_api_key(internal.openrouter_api_key),
        has_api_key=bool(internal.openrouter_api_key),
        selected_model=internal.selected_model,
        fallback_model=internal.fallback_model,
        hybrid_mode_enabled=internal.hybrid_mode_enabled,
        manual_free_only=internal.manual_free_only,
        concurrency=internal.concurrency,
        match_threshold=internal.match_threshold,
        paid_spend_cap_usd=internal.paid_spend_cap_usd,
        spend_baseline_usd=internal.spend_baseline_usd,
        remote_spend_baseline_usd=internal.remote_spend_baseline_usd,
        budget_unlocked_at=internal.budget_unlocked_at,
        updated_at=internal.updated_at,
    )


def resolve_hybrid_and_concurrency(
    current: MatchingSettings,
    update_payload: MatchingSettingsUpdate,
    selected_model: str,
) -> tuple[bool, int]:
    """Validate Hybrid Mode paid fallback constraint and compute concurrency."""
    hybrid = (
        update_payload.hybrid_mode_enabled
        if update_payload.hybrid_mode_enabled is not None
        else current.hybrid_mode_enabled
    )
    if hybrid and is_free_model_id(selected_model):
        raise ValueError(
            "Hybrid Mode requires a paid fallback model in Selected Model. "
            "Choose a paid model or disable Hybrid Mode first."
        )
    if hybrid:
        requested_conc = update_payload.concurrency
        if requested_conc is not None and requested_conc != HYBRID_DEFAULT_CONCURRENCY:
            raise ValueError(
                "Concurrency is locked to rate-safe default while Hybrid Mode is "
                "enabled. Disable Hybrid Mode first to adjust concurrency."
            )
        return True, HYBRID_DEFAULT_CONCURRENCY

    concurrency = (
        update_payload.concurrency
        if update_payload.concurrency is not None
        else current.concurrency
    )
    return False, concurrency


def resolve_key_and_cycle(
    current: MatchingSettings,
    update_payload: MatchingSettingsUpdate,
    local_spend: float,
    now_iso: str,
) -> tuple[str, str, float, float, float, str | None]:
    """Resolve API key update and reset cycle baselines only on real key switch."""
    next_key = current.openrouter_api_key
    if update_payload.clear_api_key:
        next_key = ""
    elif update_payload.openrouter_api_key is not None:
        candidate = update_payload.openrouter_api_key.strip()
        if candidate and not is_masked_key(candidate):
            next_key = candidate

    prior_fp = current.api_key_fingerprint or hash_api_key(current.openrouter_api_key)
    next_fp = hash_api_key(next_key) if next_key else prior_fp
    if next_key and prior_fp and next_fp != prior_fp:
        return (
            next_key,
            next_fp,
            max(0.0, round(local_spend, 6)),
            0.0,
            0.0,
            now_iso,
        )
    return (
        next_key,
        next_fp,
        current.spend_baseline_usd,
        current.remote_spend_baseline_usd,
        current.observed_remote_spend_usd,
        current.budget_unlocked_at,
    )
