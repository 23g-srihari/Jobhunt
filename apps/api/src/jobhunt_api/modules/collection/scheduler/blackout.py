"""Pure functional blackout rules and deadline calculations."""

from datetime import datetime, time

AFTERNOON_BLACKOUT_START = time(16, 0)
AFTERNOON_BLACKOUT_END = time(18, 0)
NIGHT_BLACKOUT_START = time(23, 30)
NIGHT_BLACKOUT_END = time(9, 0)


def is_in_afternoon_blackout(dt: datetime) -> bool:
    """Return True if timestamp falls inside the 16:00 - 18:00 blackout."""
    current_time = dt.time()
    return AFTERNOON_BLACKOUT_START <= current_time < AFTERNOON_BLACKOUT_END


def is_in_night_blackout(dt: datetime) -> bool:
    """Return True if timestamp falls inside the overnight 23:30 - 09:00 blackout."""
    current_time = dt.time()
    return current_time >= NIGHT_BLACKOUT_START or current_time < NIGHT_BLACKOUT_END


def is_in_blackout(dt: datetime) -> bool:
    """Return True if timestamp falls inside either afternoon or night blackout."""
    return is_in_afternoon_blackout(dt) or is_in_night_blackout(dt)


def get_slot_deadline(slot_dt: datetime) -> datetime:
    """Calculate the hard deadline capping runs before the next blackout."""
    if slot_dt.hour == 15:
        return slot_dt.replace(minute=59, second=59, microsecond=0)
    if slot_dt.hour == 23:
        return slot_dt.replace(minute=29, second=59, microsecond=0)
    deadline_minute = slot_dt.minute + 45
    deadline_hour = slot_dt.hour + (deadline_minute // 60)
    return slot_dt.replace(
        hour=deadline_hour,
        minute=deadline_minute % 60,
        second=59,
        microsecond=0,
    )


def is_past_deadline(current_dt: datetime, deadline: datetime) -> bool:
    """Return True if current time has reached or passed the hard deadline."""
    return current_dt >= deadline
