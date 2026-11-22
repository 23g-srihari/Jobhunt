"""Tests for automated AI matching chaining within collection orchestrator."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from jobhunt_api.modules.collection.observability import LogEventBroadcaster
from jobhunt_api.modules.collection.orchestrator import (
    MasterCollectionOrchestrator,
    OrchestratorComponents,
)
from jobhunt_api.modules.collection.planning import InMemoryCollectionStateStore
from jobhunt_api.modules.collection.profiles.service import SearchProfileService
from jobhunt_api.modules.collection.scheduler import BoundedCollectionScheduler
from jobhunt_api.modules.collection.storage import JobHuntRepository, init_database


@pytest.fixture
def test_setup(tmp_path: Path) -> dict[str, Any]:
    db_path = tmp_path / "orchestrator_match_test.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    store = InMemoryCollectionStateStore()
    profile_svc = SearchProfileService()
    broadcaster = LogEventBroadcaster()

    def clock() -> datetime:
        return datetime(2026, 11, 22, 10, 0, 0, tzinfo=UTC)

    return {
        "repo": repo,
        "store": store,
        "profile_svc": profile_svc,
        "broadcaster": broadcaster,
        "clock": clock,
    }


@pytest.mark.anyio
async def test_run_matching_invokes_batch(test_setup: dict[str, Any]) -> None:
    mock_engine = MagicMock()
    mock_engine.is_running = False
    mock_engine.run_batch = AsyncMock()

    components = OrchestratorComponents(
        repository=test_setup["repo"],
        state_store=test_setup["store"],
        profile_service=test_setup["profile_svc"],
        collectors=(),
        broadcaster=test_setup["broadcaster"],
        scheduler=BoundedCollectionScheduler(clock=test_setup["clock"]),
        matching_engine=mock_engine,
        clock=test_setup["clock"],
    )
    orchestrator = MasterCollectionOrchestrator(components)

    await orchestrator.run_matching()
    mock_engine.run_batch.assert_awaited_once()


@pytest.mark.anyio
async def test_run_matching_skips_when_already_running(
    test_setup: dict[str, Any],
) -> None:
    mock_engine = MagicMock()
    mock_engine.is_running = True
    mock_engine.run_batch = AsyncMock()

    components = OrchestratorComponents(
        repository=test_setup["repo"],
        state_store=test_setup["store"],
        profile_service=test_setup["profile_svc"],
        collectors=(),
        broadcaster=test_setup["broadcaster"],
        matching_engine=mock_engine,
        clock=test_setup["clock"],
    )
    orchestrator = MasterCollectionOrchestrator(components)

    await orchestrator.run_matching()
    mock_engine.run_batch.assert_not_awaited()


@pytest.mark.anyio
async def test_run_matching_handles_error_gracefully(
    test_setup: dict[str, Any],
) -> None:
    mock_engine = MagicMock()
    mock_engine.is_running = False
    mock_engine.run_batch = AsyncMock(side_effect=RuntimeError("AI outage"))

    components = OrchestratorComponents(
        repository=test_setup["repo"],
        state_store=test_setup["store"],
        profile_service=test_setup["profile_svc"],
        collectors=(),
        broadcaster=test_setup["broadcaster"],
        matching_engine=mock_engine,
        clock=test_setup["clock"],
    )
    orchestrator = MasterCollectionOrchestrator(components)

    await orchestrator.run_matching()
    mock_engine.run_batch.assert_awaited_once()

    logs = test_setup["repo"].get_recent_logs(limit=5)
    has_err = any(
        "Automated AI matching error" in str(item["message"]) for item in logs
    )
    assert has_err
