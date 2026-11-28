"""API routes for querying, stopping, and acknowledging Code Red scraper alerts."""

from http import HTTPStatus

from fastapi import APIRouter
from pydantic import BaseModel

from ...modules.collection.orchestrator.notifier import (
    clear_code_red,
    trigger_code_red,
)
from ...modules.collection.storage import CodeRedStatus
from .logs import BroadcasterDep
from .orchestrator import OrchestratorDep, RepositoryDep

router = APIRouter(prefix="/api/system", tags=["system"])


class CodeRedStatusResponse(BaseModel):
    """Serialized state of the persistent global scraper failure alarm."""

    active: bool
    sources: list[str]
    title: str
    message: str
    triggered_at: str | None = None
    acknowledged_at: str | None = None


def _to_response(status: CodeRedStatus) -> CodeRedStatusResponse:
    return CodeRedStatusResponse(
        active=status.active,
        sources=list(status.sources),
        title=status.title,
        message=status.message,
        triggered_at=status.triggered_at,
        acknowledged_at=status.acknowledged_at,
    )


@router.get(
    "/code-red",
    response_model=CodeRedStatusResponse,
    status_code=HTTPStatus.OK,
    summary="Inspect active Code Red scraper failure alert state",
)
def get_code_red_status(repo: RepositoryDep) -> CodeRedStatusResponse:
    """Return whether a scraper failure alarm is currently active."""
    return _to_response(repo.get_code_red_status())


@router.post(
    "/code-red/test",
    response_model=CodeRedStatusResponse,
    status_code=HTTPStatus.OK,
    summary="Trigger a simulated Code Red scraper failure alarm for UI verification",
)
def trigger_test_code_red(
    repo: RepositoryDep,
    broadcaster: BroadcasterDep,
) -> CodeRedStatusResponse:
    """Simulate a scraper failure alarm so the user can test the flashing UI."""
    trigger_code_red(
        repo,
        broadcaster,
        title="Code Red: Simulated Scraper Failure",
        message=(
            "Test alarm triggered from Settings. Click STOP & ACKNOWLEDGE or "
            "CLEAR above to dismiss."
        ),
        sources=("linkedin",),
    )
    return _to_response(repo.get_code_red_status())


@router.post(
    "/code-red/acknowledge",
    response_model=CodeRedStatusResponse,
    status_code=HTTPStatus.OK,
    summary="Acknowledge and clear active Code Red scraper failure alert",
)
def acknowledge_code_red(
    repo: RepositoryDep,
    broadcaster: BroadcasterDep,
) -> CodeRedStatusResponse:
    """Silence active Code Red flashing alert without altering scheduler state."""
    clear_code_red(repo, broadcaster)
    return _to_response(repo.get_code_red_status())


@router.post(
    "/code-red/stop",
    response_model=CodeRedStatusResponse,
    status_code=HTTPStatus.OK,
    summary="Stop active crawler pipeline and clear Code Red scraper alert",
)
async def stop_and_acknowledge_code_red(
    orchestrator: OrchestratorDep,
    repo: RepositoryDep,
    broadcaster: BroadcasterDep,
) -> CodeRedStatusResponse:
    """Stop scheduler/pipeline execution and acknowledge the Code Red alarm."""
    await orchestrator.stop_scheduler()
    clear_code_red(repo, broadcaster)
    return _to_response(repo.get_code_red_status())
