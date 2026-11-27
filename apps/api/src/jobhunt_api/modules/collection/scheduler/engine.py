"""Bounded scheduler engine with jitter, blackout enforcement, and catch-up rules."""

from collections.abc import Callable
from datetime import datetime, timedelta

from .blackout import (
    get_slot_deadline,
    is_in_afternoon_blackout,
    is_in_night_blackout,
)
from .jitter import calculate_slot_jitter_seconds
from .models import (
    SchedulerAction,
    SchedulerDecision,
    SchedulerState,
    ScheduleSlot,
)
from .state import SchedulerStateStore

DEFAULT_SLOTS = (
    ScheduleSlot(hour=9, minute=0, name="Morning Sweep"),
    ScheduleSlot(hour=12, minute=0, name="Midday Sweep"),
    ScheduleSlot(hour=15, minute=0, name="Afternoon Sweep"),
    ScheduleSlot(hour=19, minute=0, name="Evening Sweep"),
    ScheduleSlot(hour=23, minute=0, name="Night Wrap-up"),
)


def _ensure_aware(dt: datetime) -> datetime:
    """Attach the host's local timezone when a naive datetime is supplied."""
    return dt if dt.tzinfo is not None else dt.astimezone()


def build_slot_id(slot_dt: datetime) -> str:
    """Return deterministic slot identifier (YYYY-MM-DD:HH:MM)."""
    return f"{slot_dt.strftime('%Y-%m-%d')}:{slot_dt.strftime('%H:%M')}"


class BoundedCollectionScheduler:
    """Evaluate collection timings, enforcing slot jitter, blackouts, and catch-ups."""

    def __init__(
        self,
        *,
        state: SchedulerState | None = None,
        state_store: SchedulerStateStore | None = None,
        slots: tuple[ScheduleSlot, ...] = DEFAULT_SLOTS,
        clock: Callable[[], datetime] | None = None,
        jitter_calculator: Callable[[datetime], int] | None = None,
    ) -> None:
        self._state_store = state_store
        if state is not None:
            self._state = state
        elif state_store is not None:
            self._state = state_store.load_state().model_copy(
                update={"is_running": False}
            )
        else:
            self._state = SchedulerState()
        self._slots = slots
        self._clock = clock or (lambda: datetime.now().astimezone())
        self._jitter_calculator = jitter_calculator or calculate_slot_jitter_seconds

    @property
    def state(self) -> SchedulerState:
        """Return the current scheduler state."""
        return self._state

    def evaluate(self, current_time: datetime | None = None) -> SchedulerDecision:
        """Evaluate current regional time and decide the next scheduler action."""
        now = _ensure_aware(current_time or self._clock())

        if self._state.is_running:
            return SchedulerDecision(
                action=SchedulerAction.ALREADY_RUNNING,
                reason="A collection run is currently in progress.",
            )

        if is_in_afternoon_blackout(now):
            return SchedulerDecision(
                action=SchedulerAction.SKIP_BLACKOUT,
                reason="Inside afternoon blackout window (16:00 - 18:00).",
            )

        if is_in_night_blackout(now):
            return SchedulerDecision(
                action=SchedulerAction.SKIP_NIGHT_BLACKOUT,
                reason="Inside overnight blackout window (23:30 - 09:00).",
            )

        return self._evaluate_slots(now)

    def mark_started(self) -> None:
        """Mark collection run in-flight."""
        self._state = self._state.model_copy(update={"is_running": True})

    def mark_completed(self, slot_id: str) -> None:
        """Record successful run completion for a specific slot."""
        self._state = self._state.model_copy(
            update={
                "is_running": False,
                "last_completed_slot_id": slot_id,
                "last_run_at": _ensure_aware(self._clock()),
            }
        )
        if self._state_store is not None:
            self._state_store.save_state(self._state)

    def mark_failed(self) -> None:
        """Release the in-flight lock after a run failure."""
        self._state = self._state.model_copy(update={"is_running": False})

    def _evaluate_slots(self, now: datetime) -> SchedulerDecision:
        """Evaluate daily slots against current regional time."""
        past_slots: list[tuple[datetime, datetime, datetime, str]] = []
        future_slots: list[tuple[datetime, datetime, datetime, str]] = []

        for slot in self._slots:
            slot_dt = now.replace(
                hour=slot.hour, minute=slot.minute, second=0, microsecond=0
            )
            jitter_sec = self._jitter_calculator(slot_dt)
            target_dt = slot_dt + timedelta(seconds=jitter_sec)
            deadline_dt = get_slot_deadline(slot_dt)
            slot_id = build_slot_id(slot_dt)

            if target_dt <= now:
                past_slots.append((slot_dt, target_dt, deadline_dt, slot_id))
            else:
                future_slots.append((slot_dt, target_dt, deadline_dt, slot_id))

        if past_slots:
            latest_past = past_slots[-1]
            slot_dt, target_dt, deadline_dt, slot_id = latest_past
            if self._state.last_completed_slot_id != slot_id:
                if now <= deadline_dt:
                    return SchedulerDecision(
                        action=SchedulerAction.RUN_NOW,
                        slot_id=slot_id,
                        target_time=target_dt,
                        deadline=deadline_dt,
                        reason=f"Scheduled slot {slot_id} is active.",
                    )
                return SchedulerDecision(
                    action=SchedulerAction.CATCHUP_RUN,
                    slot_id=slot_id,
                    target_time=now,
                    deadline=now + timedelta(minutes=45),
                    reason=f"Catch-up run for missed slot {slot_id} after sleep.",
                )

        if future_slots:
            next_slot = future_slots[0]
            slot_dt, target_dt, deadline_dt, slot_id = next_slot
            wait_sec = max(0.0, (target_dt - now).total_seconds())
            return SchedulerDecision(
                action=SchedulerAction.WAIT,
                slot_id=slot_id,
                target_time=target_dt,
                deadline=deadline_dt,
                wait_seconds=wait_sec,
                reason=f"Waiting for next slot {slot_id}.",
            )

        return SchedulerDecision(
            action=SchedulerAction.WAIT,
            wait_seconds=60.0,
            reason="End of scheduled slots for today.",
        )
