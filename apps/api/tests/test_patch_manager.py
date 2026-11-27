"""Tests for JobSpy upgrades, verification probes, and quarantine recovery."""

import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jobhunt_api.api.app import create_app
from jobhunt_api.modules.collection.adapters.jobspy import (
    JobSpyPatchManager,
    PatchUpgradeResult,
    PatchUpgradeStatus,
)
from jobhunt_api.modules.collection.adapters.jobspy.patch_manager import (
    run_default_pip_upgrade,
)
from jobhunt_api.modules.collection.contracts import JobSourceName
from jobhunt_api.modules.collection.planning import (
    InMemoryCollectionStateStore,
    SearchUnitState,
)
from jobhunt_api.modules.collection.storage import JobHuntRepository

TEST_UNIT_ID = "f" * 64


def _setup_quarantined_store() -> InMemoryCollectionStateStore:
    store = InMemoryCollectionStateStore()
    state = SearchUnitState(
        unit_id=TEST_UNIT_ID,
        source_failures={JobSourceName.INDEED: 3, JobSourceName.LINKEDIN: 0},
        quarantined_sources={
            JobSourceName.INDEED: "JobSpy HTML selector broken - Requires library patch"
        },
    )
    store.save_state(state)
    return store


def test_upgrade_reports_no_patch_when_version_is_unchanged() -> None:
    store = _setup_quarantined_store()
    current_ver = "1.4.1"

    manager = JobSpyPatchManager(
        state_store=store,
        version_provider=lambda: current_ver,
        upgrader=lambda: (True, "Requirement already satisfied"),
        probe_runner=lambda source: (True, "Probe ok"),
    )

    result = manager.upgrade_and_verify(source=JobSourceName.INDEED)

    assert result.status == PatchUpgradeStatus.NO_PATCH_AVAILABLE
    assert result.previous_version == "1.4.1"
    assert result.current_version == "1.4.1"
    assert not result.quarantine_cleared
    # Quarantine must remain intact
    updated_state = store.get_state(TEST_UNIT_ID)
    assert updated_state is not None
    assert JobSourceName.INDEED in updated_state.quarantined_sources


def test_upgrade_and_probe_success_unquarantines_source() -> None:
    store = _setup_quarantined_store()
    versions = ["1.4.1", "1.4.2"]

    manager = JobSpyPatchManager(
        state_store=store,
        version_provider=lambda: versions.pop(0) if versions else "1.4.2",
        upgrader=lambda: (True, "Successfully installed python-jobspy-1.4.2"),
        probe_runner=lambda source: (True, "Probe found 1 job"),
    )

    result = manager.upgrade_and_verify(source=JobSourceName.INDEED)

    assert result.status == PatchUpgradeStatus.PATCH_VERIFIED
    assert result.previous_version == "1.4.1"
    assert result.current_version == "1.4.2"
    assert result.quarantine_cleared
    assert result.units_unquarantined == 1

    updated_state = store.get_state(TEST_UNIT_ID)
    assert updated_state is not None
    assert JobSourceName.INDEED not in updated_state.quarantined_sources
    assert updated_state.source_failures.get(JobSourceName.INDEED, 0) == 0


def test_upgrade_success_but_probe_failure_keeps_quarantine() -> None:
    store = _setup_quarantined_store()
    versions = ["1.4.1", "1.4.2"]

    manager = JobSpyPatchManager(
        state_store=store,
        version_provider=lambda: versions.pop(0) if versions else "1.4.2",
        upgrader=lambda: (True, "Successfully installed python-jobspy-1.4.2"),
        probe_runner=lambda source: (False, "Indeed selector still broken"),
    )

    result = manager.upgrade_and_verify(source=JobSourceName.INDEED)

    assert result.status == PatchUpgradeStatus.PATCH_PROBE_FAILED
    assert result.previous_version == "1.4.1"
    assert result.current_version == "1.4.2"
    assert not result.quarantine_cleared

    updated_state = store.get_state(TEST_UNIT_ID)
    assert updated_state is not None
    assert JobSourceName.INDEED in updated_state.quarantined_sources


def test_upgrade_command_failure_preserves_state() -> None:
    store = _setup_quarantined_store()

    manager = JobSpyPatchManager(
        state_store=store,
        version_provider=lambda: "1.4.1",
        upgrader=lambda: (False, "Network unreachable: connection refused"),
        probe_runner=lambda source: (True, "Probe ok"),
    )

    result = manager.upgrade_and_verify(source=JobSourceName.INDEED)

    assert result.status == PatchUpgradeStatus.UPGRADE_FAILED
    assert not result.quarantine_cleared
    assert "Network unreachable" in result.message


def test_force_probe_runs_and_unquarantines_even_if_version_is_same() -> None:
    store = _setup_quarantined_store()

    manager = JobSpyPatchManager(
        state_store=store,
        version_provider=lambda: "1.4.1",
        upgrader=lambda: (True, "Requirement already satisfied"),
        probe_runner=lambda source: (True, "Probe succeeded"),
    )

    result = manager.upgrade_and_verify(source=JobSourceName.INDEED, force_probe=True)

    assert result.status == PatchUpgradeStatus.PATCH_VERIFIED
    assert result.quarantine_cleared
    updated_state = store.get_state(TEST_UNIT_ID)
    assert updated_state is not None
    assert JobSourceName.INDEED not in updated_state.quarantined_sources


def test_frozen_exe_skips_pip_subprocess_but_allows_verify(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Frozen executables must never run `sys.executable -m pip` and still probe."""
    store = _setup_quarantined_store()
    monkeypatch.setattr(sys, "frozen", True, raising=False)

    def _forbidden_run(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("subprocess.run must not execute in frozen builds")

    monkeypatch.setattr(subprocess, "run", _forbidden_run)

    ok, msg = run_default_pip_upgrade()
    assert ok is True
    assert "bundled python-jobspy" in msg

    manager = JobSpyPatchManager(
        state_store=store,
        version_provider=lambda: "1.4.1",
        probe_runner=lambda _source: (True, "Probe ok"),
    )
    update_res = manager.upgrade_and_verify(
        source=JobSourceName.INDEED, force_probe=False
    )
    assert update_res.status == PatchUpgradeStatus.NO_PATCH_AVAILABLE

    verify_res = manager.upgrade_and_verify(
        source=JobSourceName.INDEED, force_probe=True
    )
    assert verify_res.status == PatchUpgradeStatus.PATCH_VERIFIED
    assert verify_res.quarantine_cleared is True


def test_get_sources_status_aggregates_quarantine_info() -> None:
    store = _setup_quarantined_store()

    manager = JobSpyPatchManager(
        state_store=store,
        version_provider=lambda: "1.4.1",
    )

    statuses = manager.get_sources_status()
    status_map = {s.source: s for s in statuses}

    assert status_map[JobSourceName.INDEED].is_quarantined
    assert status_map[JobSourceName.INDEED].failures == 3
    assert not status_map[JobSourceName.LINKEDIN].is_quarantined
    assert not status_map[JobSourceName.NAUKRI].is_quarantined


def test_sources_api_status_endpoint() -> None:
    store = _setup_quarantined_store()
    app = create_app(collection_state_store=store)
    client = TestClient(app)

    response = client.get("/api/collect/sources/status")

    assert response.status_code == 200
    data = response.json()
    assert "sources" in data
    assert "jobspy_version" in data
    indeed_status = next(s for s in data["sources"] if s["source"] == "indeed")
    assert indeed_status["is_quarantined"]


def test_sources_api_upgrade_and_verify_endpoint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Endpoint validates unknown sources and logs INFO/WARNING per outcome."""
    store = _setup_quarantined_store()
    repo = JobHuntRepository(tmp_path / "jobhunt.db")
    app = create_app(collection_state_store=store, repository=repo)
    client = TestClient(app)

    response = client.post("/api/collect/sources/unknown_site/upgrade-and-verify")
    assert response.status_code == 400

    monkeypatch.setattr(
        JobSpyPatchManager,
        "upgrade_and_verify",
        lambda self, source=None, force_probe=False: PatchUpgradeResult(
            status=PatchUpgradeStatus.NO_PATCH_AVAILABLE,
            previous_version="1.4.1",
            current_version="1.4.1",
            source=source,
            quarantine_cleared=False,
            units_unquarantined=0,
            message="Up to date.",
        ),
    )
    ok_res = client.post(
        "/api/collect/sources/upgrade-and-verify",
        json={"source": "indeed", "force_probe": False},
    )
    assert ok_res.status_code == 200
    assert ok_res.json()["status"] == "NO_PATCH_AVAILABLE"

    monkeypatch.setattr(
        JobSpyPatchManager,
        "upgrade_and_verify",
        lambda self, source=None, force_probe=False: PatchUpgradeResult(
            status=PatchUpgradeStatus.PATCH_PROBE_FAILED,
            previous_version="1.4.1",
            current_version="1.4.1",
            source=source,
            quarantine_cleared=False,
            units_unquarantined=0,
            message="Probe failed.",
        ),
    )
    warn_res = client.post("/api/collect/sources/indeed/upgrade-and-verify")
    assert warn_res.status_code == 200
    logs = repo.get_recent_logs(limit=10)
    levels_by_msg = {str(log["message"]): str(log["level"]) for log in logs}
    assert any(
        "NO_PATCH_AVAILABLE" in msg and lvl == "INFO"
        for msg, lvl in levels_by_msg.items()
    )
    assert any(
        "PATCH_PROBE_FAILED" in msg and lvl == "WARNING"
        for msg, lvl in levels_by_msg.items()
    )
