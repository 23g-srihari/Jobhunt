"""Unit tests for AI matching settings storage and OpenRouter credentials."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from pydantic import ValidationError

from jobhunt_api.modules.matching.settings import (
    DEFAULT_CONCURRENCY,
    DEFAULT_FALLBACK_MODEL,
    DEFAULT_MATCH_THRESHOLD,
    DEFAULT_SELECTED_MODEL,
    HYBRID_DEFAULT_CONCURRENCY,
    MatchingSettingsManager,
    MatchingSettingsUpdate,
    is_masked_key,
    mask_api_key,
)


def test_mask_api_key_handles_standard_openrouter_key() -> None:
    raw = "sk-or-v1-1234567890abcdef1234"
    masked = mask_api_key(raw)
    assert masked.startswith("sk-or-v1-")
    assert masked.endswith("1234")
    assert "*" in masked
    assert "abcdef" not in masked


def test_mask_api_key_handles_short_and_empty_keys() -> None:
    assert mask_api_key("") == ""
    assert mask_api_key("   ") == ""
    assert mask_api_key("short") == "*****"
    assert mask_api_key("12345678") == "12****78"


def test_is_masked_key_detects_asterisks() -> None:
    assert is_masked_key("sk-or-v1-****************1234") is True
    assert is_masked_key("sk-or-v1-plain-unmasked-key") is False


def test_default_settings_when_file_not_found(tmp_path: Path) -> None:
    file_path = tmp_path / "settings.json"
    manager = MatchingSettingsManager(settings_path=file_path)

    settings = manager.get_settings()
    assert settings.openrouter_api_key == ""
    assert settings.selected_model == DEFAULT_SELECTED_MODEL
    assert settings.fallback_model == DEFAULT_FALLBACK_MODEL
    assert settings.hybrid_mode_enabled is False
    assert settings.concurrency == DEFAULT_CONCURRENCY
    assert settings.match_threshold == DEFAULT_MATCH_THRESHOLD

    public = manager.get_public_settings()
    assert public.has_api_key is False
    assert public.hybrid_mode_enabled is False
    assert public.masked_api_key == ""


def test_hybrid_mode_locks_concurrency_and_requires_paid_fallback(
    tmp_path: Path,
) -> None:
    file_path = tmp_path / "hybrid_settings.json"
    manager = MatchingSettingsManager(settings_path=file_path)

    # Cannot enable Hybrid if selected_model is a free model
    with pytest.raises(ValueError, match="paid fallback model"):
        manager.update_settings(
            MatchingSettingsUpdate(
                selected_model="meta-llama/llama-3.3-70b-instruct:free",
                hybrid_mode_enabled=True,
            )
        )

    # Enabling Hybrid with a paid model locks concurrency to default
    pub = manager.update_settings(
        MatchingSettingsUpdate(
            selected_model="deepseek/deepseek-chat",
            hybrid_mode_enabled=True,
        )
    )
    assert pub.hybrid_mode_enabled is True
    assert pub.concurrency == HYBRID_DEFAULT_CONCURRENCY

    # Increasing or decreasing concurrency while Hybrid is ON raises ValueError
    for bad_conc in (1, 2, 4, 15):
        with pytest.raises(ValueError, match="Disable Hybrid Mode first"):
            manager.update_settings(MatchingSettingsUpdate(concurrency=bad_conc))

    # Setting concurrency equal to locked default stays idempotent
    same_pub = manager.update_settings(
        MatchingSettingsUpdate(concurrency=HYBRID_DEFAULT_CONCURRENCY)
    )
    assert same_pub.concurrency == HYBRID_DEFAULT_CONCURRENCY

    # Switching selected_model to :free while Hybrid is already ON also fails cleanly
    with pytest.raises(ValueError, match="paid fallback model"):
        manager.update_settings(
            MatchingSettingsUpdate(selected_model="openrouter/free")
        )

    # Disabling Hybrid unlocks concurrency adjustments again
    unlocked = manager.update_settings(
        MatchingSettingsUpdate(hybrid_mode_enabled=False, concurrency=12)
    )
    assert unlocked.hybrid_mode_enabled is False
    assert unlocked.concurrency == 12


def test_hybrid_mode_normalizes_tampered_json_concurrency_on_load(
    tmp_path: Path,
) -> None:
    file_path = tmp_path / "tampered_hybrid.json"
    file_path.write_text(
        json.dumps(
            {
                "selected_model": "deepseek/deepseek-chat",
                "hybrid_mode_enabled": True,
                "concurrency": 25,
            }
        ),
        encoding="utf-8",
    )
    manager = MatchingSettingsManager(settings_path=file_path)
    loaded = manager.get_settings()
    assert loaded.hybrid_mode_enabled is True
    assert loaded.concurrency == HYBRID_DEFAULT_CONCURRENCY


def test_environment_variable_fallback(tmp_path: Path) -> None:
    file_path = tmp_path / "settings.json"
    manager = MatchingSettingsManager(
        settings_path=file_path,
        env_api_key="sk-or-v1-env-provided-key-9999",
    )

    settings = manager.get_settings()
    assert settings.openrouter_api_key == "sk-or-v1-env-provided-key-9999"

    public = manager.get_public_settings()
    assert public.has_api_key is True
    assert public.masked_api_key.endswith("9999")


def test_update_settings_persists_to_file(tmp_path: Path) -> None:
    file_path = tmp_path / "settings.json"
    manager = MatchingSettingsManager(settings_path=file_path)

    update = MatchingSettingsUpdate(
        openrouter_api_key="sk-or-v1-custom-secret-key-1111",
        selected_model="anthropic/claude-3.5-sonnet",
        fallback_model="deepseek/deepseek-chat",
        concurrency=10,
        match_threshold=80,
    )
    public = manager.update_settings(update)

    assert public.has_api_key is True
    assert public.selected_model == "anthropic/claude-3.5-sonnet"
    assert public.fallback_model == "deepseek/deepseek-chat"
    assert public.concurrency == 10
    assert public.match_threshold == 80
    assert public.masked_api_key.endswith("1111")

    # Reload from fresh manager to verify disk persistence
    fresh_manager = MatchingSettingsManager(settings_path=file_path)
    fresh_settings = fresh_manager.get_settings()
    assert fresh_settings.openrouter_api_key == "sk-or-v1-custom-secret-key-1111"
    assert fresh_settings.selected_model == "anthropic/claude-3.5-sonnet"
    assert fresh_settings.concurrency == 10
    assert fresh_settings.match_threshold == 80


def test_update_settings_ignores_masked_key(tmp_path: Path) -> None:
    file_path = tmp_path / "settings.json"
    manager = MatchingSettingsManager(settings_path=file_path)

    # Initial save
    manager.update_settings(
        MatchingSettingsUpdate(openrouter_api_key="sk-or-v1-real-key-8888")
    )

    # Subsequent update from UI sending back masked key
    manager.update_settings(
        MatchingSettingsUpdate(
            openrouter_api_key="sk-or-v1-****************8888",
            concurrency=8,
        )
    )

    persisted = manager.get_settings()
    assert persisted.openrouter_api_key == "sk-or-v1-real-key-8888"
    assert persisted.concurrency == 8


def test_update_settings_strips_whitespace(tmp_path: Path) -> None:
    file_path = tmp_path / "settings.json"
    manager = MatchingSettingsManager(settings_path=file_path)

    manager.update_settings(
        MatchingSettingsUpdate(
            openrouter_api_key="   sk-or-v1-spaced-key-2222   \n",
            selected_model="   custom-model   ",
        )
    )

    persisted = manager.get_settings()
    assert persisted.openrouter_api_key == "sk-or-v1-spaced-key-2222"
    assert persisted.selected_model == "custom-model"


def test_clear_api_key_removes_stored_key(tmp_path: Path) -> None:
    file_path = tmp_path / "settings.json"
    manager = MatchingSettingsManager(settings_path=file_path)

    manager.update_settings(
        MatchingSettingsUpdate(openrouter_api_key="sk-or-v1-initial-key-3333")
    )
    assert manager.get_public_settings().has_api_key is True

    manager.update_settings(MatchingSettingsUpdate(clear_api_key=True))
    assert manager.get_public_settings().has_api_key is False
    assert manager.get_settings().openrouter_api_key == ""


def test_concurrency_and_threshold_bounds_validation() -> None:
    with pytest.raises(ValidationError):
        MatchingSettingsUpdate(concurrency=0)

    with pytest.raises(ValidationError):
        MatchingSettingsUpdate(concurrency=51)

    with pytest.raises(ValidationError):
        MatchingSettingsUpdate(match_threshold=40)

    with pytest.raises(ValidationError):
        MatchingSettingsUpdate(match_threshold=101)


def test_corrupt_file_graceful_recovery(tmp_path: Path) -> None:
    file_path = tmp_path / "corrupt_settings.json"
    file_path.write_text("NOT_VALID_JSON{[[", encoding="utf-8")

    manager = MatchingSettingsManager(settings_path=file_path)
    settings = manager.get_settings()

    assert settings.selected_model == DEFAULT_SELECTED_MODEL
    assert settings.concurrency == DEFAULT_CONCURRENCY


def test_empty_file_graceful_recovery(tmp_path: Path) -> None:
    file_path = tmp_path / "empty_settings.json"
    file_path.write_text("   \n", encoding="utf-8")

    manager = MatchingSettingsManager(settings_path=file_path)
    settings = manager.get_settings()

    assert settings.selected_model == DEFAULT_SELECTED_MODEL


def test_concurrent_updates_thread_safety(tmp_path: Path) -> None:
    file_path = tmp_path / "threaded_settings.json"
    manager = MatchingSettingsManager(settings_path=file_path)

    def _worker(worker_idx: int) -> None:
        manager.update_settings(
            MatchingSettingsUpdate(
                selected_model=f"model-worker-{worker_idx}",
                concurrency=(worker_idx % 10) + 1,
            )
        )

    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(_worker, range(20)))

    # Confirm final file is valid and readable
    final_settings = manager.get_settings()
    assert final_settings.selected_model.startswith("model-worker-")
    assert 1 <= final_settings.concurrency <= 10
