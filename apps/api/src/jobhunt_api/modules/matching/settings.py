"""Thread-safe persistent settings manager for AI matching configuration."""

import contextlib
import json
import os
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from .settings_models import (
    DEFAULT_CONCURRENCY,
    DEFAULT_FALLBACK_MODEL,
    DEFAULT_MATCH_THRESHOLD,
    DEFAULT_PAID_SPEND_CAP_USD,
    DEFAULT_SELECTED_MODEL,
    HYBRID_DEFAULT_CONCURRENCY,
    MAX_CONCURRENCY,
    MAX_MATCH_THRESHOLD,
    MAX_PAID_SPEND_CAP_USD,
    MIN_CONCURRENCY,
    MIN_MATCH_THRESHOLD,
    MIN_PAID_SPEND_CAP_USD,
    MatchingSettings,
    MatchingSettingsPublic,
    MatchingSettingsUpdate,
    clamp_paid_spend_cap,
    hash_api_key,
    is_masked_key,
    mask_api_key,
    resolve_hybrid_and_concurrency,
    resolve_key_and_cycle,
    to_public_settings,
)

__all__ = [
    "DEFAULT_CONCURRENCY",
    "DEFAULT_FALLBACK_MODEL",
    "DEFAULT_MATCH_THRESHOLD",
    "DEFAULT_PAID_SPEND_CAP_USD",
    "DEFAULT_SELECTED_MODEL",
    "HYBRID_DEFAULT_CONCURRENCY",
    "MAX_CONCURRENCY",
    "MAX_MATCH_THRESHOLD",
    "MAX_PAID_SPEND_CAP_USD",
    "MIN_CONCURRENCY",
    "MIN_MATCH_THRESHOLD",
    "MIN_PAID_SPEND_CAP_USD",
    "MatchingSettings",
    "MatchingSettingsManager",
    "MatchingSettingsPublic",
    "MatchingSettingsUpdate",
    "hash_api_key",
    "is_masked_key",
    "mask_api_key",
]


class MatchingSettingsManager:
    """Thread-safe persistent settings manager backed by atomic JSON storage."""

    def __init__(
        self,
        settings_path: Path,
        env_api_key: str | None = None,
        spend_reader: Callable[[], float] | None = None,
    ) -> None:
        self._settings_path = settings_path
        self._env_api_key = env_api_key
        self._spend_reader = spend_reader
        self._lock = threading.Lock()

    def set_spend_reader(self, spend_reader: Callable[[], float] | None) -> None:
        """Attach callback returning current SQLite cumulative USD spend."""
        self._spend_reader = spend_reader

    def _read_local_spend(self) -> float:
        if self._spend_reader is not None:
            with contextlib.suppress(Exception):
                return max(0.0, round(float(self._spend_reader()), 6))
        return 0.0

    def get_settings(self) -> MatchingSettings:
        """Fetch current settings, falling back to environment variable and defaults."""
        with self._lock:
            return self._load_settings_locked()

    def get_public_settings(self) -> MatchingSettingsPublic:
        """Fetch settings safe for public frontend consumption."""
        return to_public_settings(self.get_settings())

    def unlock_new_budget(
        self, *, local_spend_usd: float, remote_spend_usd: float
    ) -> MatchingSettingsPublic:
        """Advance budget baselines to unlock a fresh paid spend cycle."""
        with self._lock:
            current = self._load_settings_locked()
            now_iso = datetime.now(UTC).isoformat()
            clean_remote = max(0.0, round(float(remote_spend_usd), 6))
            updated = current.model_copy(
                update={
                    "spend_baseline_usd": max(0.0, round(float(local_spend_usd), 6)),
                    "remote_spend_baseline_usd": clean_remote,
                    "observed_remote_spend_usd": max(
                        current.observed_remote_spend_usd, clean_remote
                    ),
                    "budget_unlocked_at": now_iso,
                    "updated_at": now_iso,
                }
            )
            self._save_settings_locked(updated)
            return to_public_settings(updated)

    def record_observed_remote_spend(self, remote_spend_usd: float) -> None:
        """Persist higher OpenRouter remote spend floor across restarts."""
        clean_remote = max(0.0, round(float(remote_spend_usd), 6))
        with self._lock:
            current = self._load_settings_locked()
            if clean_remote <= current.observed_remote_spend_usd:
                return
            updated = current.model_copy(
                update={"observed_remote_spend_usd": clean_remote}
            )
            self._save_settings_locked(updated)

    def update_settings(
        self, update_payload: MatchingSettingsUpdate
    ) -> MatchingSettingsPublic:
        """Apply non-destructive updates and write atomically to disk."""
        with self._lock:
            current = self._load_settings_locked()
            selected = current.selected_model
            if update_payload.selected_model and update_payload.selected_model.strip():
                selected = update_payload.selected_model.strip()

            fallback = current.fallback_model
            if update_payload.fallback_model and update_payload.fallback_model.strip():
                fallback = update_payload.fallback_model.strip()

            hybrid, concurrency = resolve_hybrid_and_concurrency(
                current, update_payload, selected
            )
            manual_free = (
                update_payload.manual_free_only
                if update_payload.manual_free_only is not None
                else current.manual_free_only
            )
            threshold = (
                update_payload.match_threshold
                if update_payload.match_threshold is not None
                else current.match_threshold
            )
            cap_usd = (
                clamp_paid_spend_cap(update_payload.paid_spend_cap_usd)
                if update_payload.paid_spend_cap_usd is not None
                else current.paid_spend_cap_usd
            )
            now_iso = datetime.now(UTC).isoformat()
            (
                next_key,
                next_fp,
                local_base,
                remote_base,
                observed_remote,
                unlocked_at,
            ) = resolve_key_and_cycle(
                current, update_payload, self._read_local_spend(), now_iso
            )
            updated = MatchingSettings(
                openrouter_api_key=next_key,
                api_key_fingerprint=next_fp,
                selected_model=selected,
                fallback_model=fallback,
                hybrid_mode_enabled=hybrid,
                manual_free_only=manual_free,
                concurrency=concurrency,
                match_threshold=threshold,
                paid_spend_cap_usd=cap_usd,
                spend_baseline_usd=local_base,
                remote_spend_baseline_usd=remote_base,
                observed_remote_spend_usd=observed_remote,
                budget_unlocked_at=unlocked_at,
                updated_at=now_iso,
            )
            self._save_settings_locked(updated)
            return to_public_settings(updated)

    def _load_settings_locked(self) -> MatchingSettings:
        env_key = self._env_api_key or os.environ.get("OPENROUTER_API_KEY", "")
        clean_env = env_key.strip()
        if not self._settings_path.exists():
            return MatchingSettings(
                openrouter_api_key=clean_env,
                api_key_fingerprint=hash_api_key(clean_env),
            )
        try:
            content = self._settings_path.read_text(encoding="utf-8")
            if not content.strip():
                return MatchingSettings(
                    openrouter_api_key=clean_env,
                    api_key_fingerprint=hash_api_key(clean_env),
                )
            raw = json.loads(content)
            raw_key = str(raw.get("openrouter_api_key", "")).strip() or clean_env
            stored_fp = str(raw.get("api_key_fingerprint", "")).strip()
            hybrid = bool(raw.get("hybrid_mode_enabled", False))
            raw_conc = int(raw.get("concurrency", DEFAULT_CONCURRENCY))
            cap_val = clamp_paid_spend_cap(
                raw.get("paid_spend_cap_usd", DEFAULT_PAID_SPEND_CAP_USD)
            )
            return MatchingSettings(
                openrouter_api_key=raw_key,
                api_key_fingerprint=stored_fp or hash_api_key(raw_key),
                selected_model=str(raw.get("selected_model", DEFAULT_SELECTED_MODEL)),
                fallback_model=str(raw.get("fallback_model", DEFAULT_FALLBACK_MODEL)),
                hybrid_mode_enabled=hybrid,
                manual_free_only=bool(raw.get("manual_free_only", False)),
                concurrency=HYBRID_DEFAULT_CONCURRENCY if hybrid else raw_conc,
                match_threshold=int(
                    raw.get("match_threshold", DEFAULT_MATCH_THRESHOLD)
                ),
                paid_spend_cap_usd=cap_val,
                spend_baseline_usd=max(
                    0.0, float(raw.get("spend_baseline_usd", 0.0) or 0.0)
                ),
                remote_spend_baseline_usd=max(
                    0.0, float(raw.get("remote_spend_baseline_usd", 0.0) or 0.0)
                ),
                observed_remote_spend_usd=max(
                    0.0, float(raw.get("observed_remote_spend_usd", 0.0) or 0.0)
                ),
                budget_unlocked_at=raw.get("budget_unlocked_at"),
                updated_at=raw.get("updated_at"),
            )
        except Exception:
            return MatchingSettings(
                openrouter_api_key=clean_env,
                api_key_fingerprint=hash_api_key(clean_env),
            )

    def _save_settings_locked(self, settings_to_save: MatchingSettings) -> None:
        self._settings_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = self._settings_path.with_suffix(".tmp")
        tmp_file.write_text(
            json.dumps(settings_to_save.model_dump(), indent=2), encoding="utf-8"
        )
        tmp_file.replace(self._settings_path)
