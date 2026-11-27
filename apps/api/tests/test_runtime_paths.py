"""Tests for centralized data directory resolution and app wiring isolation."""

import os
import sys
from pathlib import Path

import pytest

from jobhunt_api.api.app import create_app
from jobhunt_api.config import resolve_data_dir, resolve_db_path
from jobhunt_api.modules.collection.storage import JobHuntRepository


def test_resolve_data_dir_dev_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """Unfrozen dev mode without env override keeps local relative data directory."""
    monkeypatch.delenv("JOBHUNT_DATA_DIR", raising=False)
    monkeypatch.delattr(sys, "frozen", raising=False)

    assert resolve_data_dir() == Path("data")
    assert resolve_db_path() == Path("data") / "jobhunt.db"


def test_resolve_data_dir_honors_env_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Explicit JOBHUNT_DATA_DIR wins in both dev and frozen environments."""
    custom = tmp_path / "custom_jobhunt_data"
    monkeypatch.setenv("JOBHUNT_DATA_DIR", str(custom))
    monkeypatch.setattr(sys, "frozen", True, raising=False)

    assert resolve_data_dir() == custom
    assert resolve_db_path() == custom / "jobhunt.db"


def test_resolve_data_dir_frozen_defaults_to_writable_appdata(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Frozen executables default to LOCALAPPDATA/JobHunt rather than CWD."""
    monkeypatch.delenv("JOBHUNT_DATA_DIR", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    assert resolve_data_dir() == tmp_path / "JobHunt"


def test_create_app_routes_all_storage_through_jobhunt_data_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """All stateful services in create_app share JOBHUNT_DATA_DIR when set."""
    data_root = tmp_path / "portable_data"
    monkeypatch.setenv("JOBHUNT_DATA_DIR", str(data_root))

    app = create_app()
    expected_db = data_root / "jobhunt.db"

    assert app.state.repository.db_path == expected_db
    assert app.state.candidate_profile_service._db_path == expected_db
    assert app.state.auth_service._db_path == expected_db
    assert app.state.resume_manager._db_path == expected_db
    assert app.state.resume_manager.storage_dir == data_root / "resumes"
    assert (
        app.state.matching_settings_manager._settings_path
        == data_root / "matching_settings.json"
    )
    assert app.state.scheduler_state_store._db_path == expected_db


def test_create_app_with_injected_repository_isolates_sibling_services(
    tmp_path: Path,
) -> None:
    """Passing only repository= isolated DB keeps auth, resumes, settings isolated."""
    custom_dir = tmp_path / "isolated"
    custom_db = custom_dir / "custom.db"
    repo = JobHuntRepository(custom_db)

    app = create_app(repository=repo)

    assert app.state.candidate_profile_service._db_path == custom_db
    assert app.state.auth_service._db_path == custom_db
    assert app.state.resume_manager.storage_dir == custom_dir / "resumes"
    assert (
        app.state.matching_settings_manager._settings_path
        == custom_dir / "matching_settings.json"
    )
    assert app.state.scheduler_state_store._db_path == custom_db
