"""Contracts and response models for the master collection orchestrator."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from pydantic import Field

from ..contracts import DiscoveredJobPosting
from ..contracts.base import CollectionContract
from ..job_source import JobSource
from ..observability import LogEventBroadcaster
from ..planning import CollectionStateStore
from ..profiles.service import SearchProfileService
from ..runners import JobDescriptionEnricher
from ..scheduler import BoundedCollectionScheduler, SchedulerStateStore
from ..storage import JobHuntRepository


class OrchestratorBusyError(Exception):
    """Raised when a sweep is triggered while another is already running."""


class BlackoutBlockedError(Exception):
    """Raised when a sweep is attempted during an active blackout window."""


class NoActiveBatchesError(Exception):
    """Raised when a sweep is attempted without any active search batches."""


class NoResumesConfiguredError(Exception):
    """Raised when a sweep is attempted without any configured resumes."""


class ConfigurationLimitExceededError(Exception):
    """Raised when resumes (>4) or active target roles (>5) exceed limits."""


class OrchestratorRunStatus(StrEnum):
    """Execution status of an orchestration sweep."""

    IDLE = "IDLE"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    BLOCKED_BLACKOUT = "BLOCKED_BLACKOUT"
    CANCELLED = "CANCELLED"


@dataclass(frozen=True)
class OrchestratorComponents:
    """Core dependencies composed by the master collection orchestrator."""

    repository: JobHuntRepository
    state_store: CollectionStateStore
    profile_service: SearchProfileService
    collectors: Sequence[JobSource]
    broadcaster: LogEventBroadcaster
    scheduler: BoundedCollectionScheduler | None = None
    scheduler_state_store: SchedulerStateStore | None = None
    enricher: JobDescriptionEnricher | None = None
    matching_engine: object | None = None
    resume_manager: object | None = None
    clock: Callable[[], datetime] | None = None


class CrawlRunOutcome(CollectionContract):
    """Detailed summary of a completed collection sweep."""

    status: OrchestratorRunStatus
    run_id: str
    batches_crawled: int = Field(default=0, ge=0)
    raw_jobs_found: int = Field(default=0, ge=0)
    unique_jobs_saved: int = Field(default=0, ge=0)
    duplicate_jobs_skipped: int = Field(default=0, ge=0)
    purged_old_records: int = Field(default=0, ge=0)
    duration_seconds: float = Field(default=0.0, ge=0.0)
    message: str = Field(default="")
    jobs: list[DiscoveredJobPosting] = Field(default_factory=list)


class SchedulerControlResponse(CollectionContract):
    """Response returned when starting, stopping, or inspecting the scheduler."""

    active: bool
    current_action: str
    next_slot: str | None = None
    wait_seconds: float = Field(default=0.0, ge=0.0)
    message: str = Field(default="")
    is_running: bool = False
    active_phase: str = "IDLE"
    active_mode: str = "NONE"
    is_bootstrap_complete: bool = False
