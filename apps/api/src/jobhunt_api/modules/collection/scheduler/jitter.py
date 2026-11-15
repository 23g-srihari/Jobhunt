"""Bounded 0-15 minute random start offset calculator for crawl slots."""

import random
from collections.abc import Callable
from datetime import datetime, timedelta

MAX_JITTER_SECONDS = 900  # 15 minutes
MIN_JITTER_SECONDS = 0


def calculate_slot_jitter_seconds(
    slot_dt: datetime | None = None,
    *,
    min_seconds: int = MIN_JITTER_SECONDS,
    max_seconds: int = MAX_JITTER_SECONDS,
    random_source: Callable[[], float] | None = None,
) -> int:
    """Return a randomized start offset strictly within [min_seconds, max_seconds].

    Guarantees that crawl triggers never start earlier than the slot time, and never
    later than 15 minutes after the slot time.
    """
    _ = slot_dt
    sampler = random_source or random.random
    sample = sampler()
    raw_offset = int(min_seconds + sample * (max_seconds - min_seconds))
    clamped_offset = max(min_seconds, min(max_seconds, raw_offset))
    return clamped_offset


def apply_slot_jitter(
    slot_dt: datetime,
    jitter_seconds: int,
) -> datetime:
    """Return the jittered target start timestamp."""
    return slot_dt + timedelta(seconds=jitter_seconds)
