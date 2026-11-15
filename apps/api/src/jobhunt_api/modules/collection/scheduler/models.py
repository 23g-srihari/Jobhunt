"""Contracts and data models for the bounded crawl scheduler."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import Field

from ..contracts.base import CollectionContract

SlotId = Annotated[
    str, Field(description="Deterministic slot identifier (YYYY-MM-DD:HH:MM)")
]


class SchedulerAction(StrEnum):
    """Next action decided by the bounded collection scheduler."""

    RUN_NOW = "RUN_NOW"
    CATCHUP_RUN = "CATCHUP_RUN"
    WAIT = "WAIT"
    SKIP_BLACKOUT = "SKIP_BLACKOUT"
    SKIP_NIGHT_BLACKOUT = "SKIP_NIGHT_BLACKOUT"
    ALREADY_RUNNING = "ALREADY_RUNNING"


class ScheduleSlot(CollectionContract):
    """Specification of one daily collection slot."""

    hour: int = Field(ge=0, le=23)
    minute: int = Field(default=0, ge=0, le=59)
    name: str = Field(description="Descriptive slot name, e.g. 'Morning Sweep'")

    @property
    def time_label(self) -> str:
        """Return HH:MM string label."""
        return f"{self.hour:02d}:{self.minute:02d}"


class SchedulerDecision(CollectionContract):
    """Actionable decision returned by the scheduler evaluation."""

    action: SchedulerAction
    slot_id: str | None = None
    target_time: datetime | None = None
    deadline: datetime | None = None
    wait_seconds: float = Field(default=0.0, ge=0.0)
    reason: str = Field(default="")


class SchedulerState(CollectionContract):
    """Durable execution state tracking scheduler slot progress."""

    last_completed_slot_id: str | None = None
    last_run_at: datetime | None = None
    is_running: bool = False
