"""Storage manager and domain contracts for AI matching settings."""

import json
import os
import threading
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

DEFAULT_SELECTED_MODEL = "deepseek/deepseek-chat"
DEFAULT_FALLBACK_MODEL = "meta-llama/llama-3.3-70b-instruct:free"
DEFAULT_CONCURRENCY = 5
HYBRID_DEFAULT_CONCURRENCY = 3
DEFAULT_MATCH_THRESHOLD = 70
MIN_CONCURRENCY = 1
MAX_CONCURRENCY = 50
MIN_MATCH_THRESHOLD = 50
MAX_MATCH_THRESHOLD = 95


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


def _is_free_model_id(model_id: str) -> bool:
    cleaned = model_id.strip().lower()
    return cleaned.endswith(":free") or cleaned == "openrouter/free"


class MatchingSettings(BaseModel):
    """Domain representation of matching engine configuration."""

    model_config = ConfigDict(frozen=True)

    openrouter_api_key: str = ""
    selected_model: str = DEFAULT_SELECTED_MODEL
    fallback_model: str = DEFAULT_FALLBACK_MODEL
    hybrid_mode_enabled: bool = False
    concurrency: int = Field(
        default=DEFAULT_CONCURRENCY, ge=MIN_CONCURRENCY, le=MAX_CONCURRENCY
    )
    match_threshold: int = Field(
        default=DEFAULT_MATCH_THRESHOLD,
        ge=MIN_MATCH_THRESHOLD,
        le=MAX_MATCH_THRESHOLD,
    )
    updated_at: str | None = None


class MatchingSettingsPublic(BaseModel):
    """Public settings safe for frontend transmission with masked key."""

    model_config = ConfigDict(frozen=True)

    masked_api_key: str = ""
    has_api_key: bool = False
    selected_model: str = DEFAULT_SELECTED_MODEL
    fallback_model: str = DEFAULT_FALLBACK_MODEL
    hybrid_mode_enabled: bool = False
    concurrency: int = DEFAULT_CONCURRENCY
    match_threshold: int = DEFAULT_MATCH_THRESHOLD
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
    concurrency: int | None = Field(
        default=None, ge=MIN_CONCURRENCY, le=MAX_CONCURRENCY
    )
    match_threshold: int | None = Field(
        default=None, ge=MIN_MATCH_THRESHOLD, le=MAX_MATCH_THRESHOLD
    )


def _to_public_settings(internal: MatchingSettings) -> MatchingSettingsPublic:
    return MatchingSettingsPublic(
        masked_api_key=mask_api_key(internal.openrouter_api_key),
        has_api_key=bool(internal.openrouter_api_key),
        selected_model=internal.selected_model,
        fallback_model=internal.fallback_model,
        hybrid_mode_enabled=internal.hybrid_mode_enabled,
        concurrency=internal.concurrency,
        match_threshold=internal.match_threshold,
        updated_at=internal.updated_at,
    )


def _resolve_hybrid_and_concurrency(
    current: MatchingSettings,
    update_payload: MatchingSettingsUpdate,
    selected_model: str,
) -> tuple[bool, int]:
    hybrid = (
        update_payload.hybrid_mode_enabled
        if update_payload.hybrid_mode_enabled is not None
        else current.hybrid_mode_enabled
    )
    if hybrid and _is_free_model_id(selected_model):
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


class MatchingSettingsManager:
    """Thread-safe persistent settings manager backed by atomic JSON storage."""

    def __init__(
        self,
        settings_path: Path,
        env_api_key: str | None = None,
    ) -> None:
        self._settings_path = settings_path
        self._env_api_key = env_api_key
        self._lock = threading.Lock()

    def get_settings(self) -> MatchingSettings:
        """Fetch current settings, falling back to environment variable and defaults."""
        with self._lock:
            return self._load_settings_locked()

    def get_public_settings(self) -> MatchingSettingsPublic:
        """Fetch settings safe for public frontend consumption."""
        return _to_public_settings(self.get_settings())

    def update_settings(
        self, update_payload: MatchingSettingsUpdate
    ) -> MatchingSettingsPublic:
        """Apply non-destructive updates and write atomically to disk."""
        with self._lock:
            current = self._load_settings_locked()
            new_key = current.openrouter_api_key

            if update_payload.clear_api_key:
                new_key = ""
            elif update_payload.openrouter_api_key is not None:
                candidate = update_payload.openrouter_api_key.strip()
                if candidate and not is_masked_key(candidate):
                    new_key = candidate

            selected = current.selected_model
            if update_payload.selected_model and update_payload.selected_model.strip():
                selected = update_payload.selected_model.strip()

            fallback = current.fallback_model
            if update_payload.fallback_model and update_payload.fallback_model.strip():
                fallback = update_payload.fallback_model.strip()

            hybrid, concurrency = _resolve_hybrid_and_concurrency(
                current, update_payload, selected
            )
            threshold = (
                update_payload.match_threshold
                if update_payload.match_threshold is not None
                else current.match_threshold
            )

            updated = MatchingSettings(
                openrouter_api_key=new_key,
                selected_model=selected,
                fallback_model=fallback,
                hybrid_mode_enabled=hybrid,
                concurrency=concurrency,
                match_threshold=threshold,
                updated_at=datetime.now(UTC).isoformat(),
            )
            self._save_settings_locked(updated)
            return _to_public_settings(updated)

    def _load_settings_locked(self) -> MatchingSettings:
        env_key = self._env_api_key or os.environ.get("OPENROUTER_API_KEY", "")
        if not self._settings_path.exists():
            return MatchingSettings(openrouter_api_key=env_key.strip())

        try:
            content = self._settings_path.read_text(encoding="utf-8")
            if not content.strip():
                return MatchingSettings(openrouter_api_key=env_key.strip())
            data = json.loads(content)
            raw_key = str(data.get("openrouter_api_key", "")).strip() or env_key.strip()
            hybrid = bool(data.get("hybrid_mode_enabled", False))
            raw_conc = int(data.get("concurrency", DEFAULT_CONCURRENCY))
            conc = HYBRID_DEFAULT_CONCURRENCY if hybrid else raw_conc
            return MatchingSettings(
                openrouter_api_key=raw_key,
                selected_model=str(data.get("selected_model", DEFAULT_SELECTED_MODEL)),
                fallback_model=str(data.get("fallback_model", DEFAULT_FALLBACK_MODEL)),
                hybrid_mode_enabled=hybrid,
                concurrency=conc,
                match_threshold=int(
                    data.get("match_threshold", DEFAULT_MATCH_THRESHOLD)
                ),
                updated_at=data.get("updated_at"),
            )
        except Exception:
            return MatchingSettings(openrouter_api_key=env_key.strip())

    def _save_settings_locked(self, settings_to_save: MatchingSettings) -> None:
        self._settings_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = self._settings_path.with_suffix(".tmp")
        data = {
            "openrouter_api_key": settings_to_save.openrouter_api_key,
            "selected_model": settings_to_save.selected_model,
            "fallback_model": settings_to_save.fallback_model,
            "hybrid_mode_enabled": settings_to_save.hybrid_mode_enabled,
            "concurrency": settings_to_save.concurrency,
            "match_threshold": settings_to_save.match_threshold,
            "updated_at": settings_to_save.updated_at,
        }
        tmp_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp_file.replace(self._settings_path)
