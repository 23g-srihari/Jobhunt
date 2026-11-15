"""Bounded collection scheduler with jitter, blackout, and catch-up rules."""

from .blackout import (
    AFTERNOON_BLACKOUT_END,
    AFTERNOON_BLACKOUT_START,
    NIGHT_BLACKOUT_END,
    NIGHT_BLACKOUT_START,
    get_slot_deadline,
    is_in_afternoon_blackout,
    is_in_blackout,
    is_in_night_blackout,
    is_past_deadline,
)
from .engine import (
    DEFAULT_SLOTS,
    BoundedCollectionScheduler,
    build_slot_id,
)
from .jitter import (
    MAX_JITTER_SECONDS,
    MIN_JITTER_SECONDS,
    apply_slot_jitter,
    calculate_slot_jitter_seconds,
)
from .models import (
    SchedulerAction,
    SchedulerDecision,
    SchedulerState,
    ScheduleSlot,
    SlotId,
)

__all__ = [
    "AFTERNOON_BLACKOUT_END",
    "AFTERNOON_BLACKOUT_START",
    "DEFAULT_SLOTS",
    "MAX_JITTER_SECONDS",
    "MIN_JITTER_SECONDS",
    "NIGHT_BLACKOUT_END",
    "NIGHT_BLACKOUT_START",
    "BoundedCollectionScheduler",
    "ScheduleSlot",
    "SchedulerAction",
    "SchedulerDecision",
    "SchedulerState",
    "SlotId",
    "apply_slot_jitter",
    "build_slot_id",
    "calculate_slot_jitter_seconds",
    "get_slot_deadline",
    "is_in_afternoon_blackout",
    "is_in_blackout",
    "is_in_night_blackout",
    "is_past_deadline",
]
