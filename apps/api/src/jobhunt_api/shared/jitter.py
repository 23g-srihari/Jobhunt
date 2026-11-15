"""Gaussian jitter generators for unpredictable human-like pacing."""

import random
import time
from collections.abc import Callable
from time import perf_counter

JitterGenerator = Callable[[], float]


def gaussian_jitter(
    mean: float,
    std_dev: float,
    *,
    min_floor: float,
    max_ceiling: float,
    rng: Callable[[], float] | None = None,
) -> float:
    """Return a bounded Gaussian delay clamped between min_floor and max_ceiling."""
    if min_floor > max_ceiling:
        raise ValueError("min_floor cannot exceed max_ceiling.")

    random_sample = rng() if rng is not None else random.gauss(mean, std_dev)
    clamped = max(min_floor, min(max_ceiling, random_sample))
    return round(clamped, 2)


def default_platform_breather_jitter() -> float:
    """Generate an unpredictable breather between platforms (10.0s to 22.0s)."""
    return gaussian_jitter(
        mean=15.0,
        std_dev=3.0,
        min_floor=10.0,
        max_ceiling=22.0,
    )


def default_page_flip_jitter() -> float:
    """Generate an unpredictable delay between page flips (5.0s to 12.0s)."""
    return gaussian_jitter(
        mean=8.0,
        std_dev=2.0,
        min_floor=5.0,
        max_ceiling=12.0,
    )


def default_micro_breather_jitter() -> float:
    """Generate a coffee/reading micro-breather every few pages (20.0s to 35.0s)."""
    return gaussian_jitter(
        mean=26.0,
        std_dev=4.0,
        min_floor=20.0,
        max_ceiling=35.0,
    )


def human_reading_pause_jitter() -> float:
    """Generate an occasional 25s human reading pause (20.0s to 30.0s)."""
    return gaussian_jitter(
        mean=25.0,
        std_dev=3.0,
        min_floor=20.0,
        max_ceiling=30.0,
    )


def progressive_page_flip_jitter(page: int = 1) -> float:
    """Generate human fatigue page delay: faster early, slower deeper."""
    if page <= 5:
        return gaussian_jitter(mean=7.5, std_dev=1.5, min_floor=5.0, max_ceiling=10.0)
    if page <= 10:
        return gaussian_jitter(mean=10.0, std_dev=2.0, min_floor=7.0, max_ceiling=14.0)
    return gaussian_jitter(mean=16.0, std_dev=3.0, min_floor=12.0, max_ceiling=22.0)


def progressive_milestone_breather_jitter(page: int = 6) -> float:
    """Generate human fatigue milestone breather: deeper pages need longer breathers."""
    if page <= 10:
        return gaussian_jitter(mean=26.0, std_dev=4.0, min_floor=20.0, max_ceiling=35.0)
    return gaussian_jitter(mean=45.0, std_dev=6.0, min_floor=35.0, max_ceiling=55.0)


def interruptible_sleep(
    total_seconds: float,
    *,
    should_cancel: Callable[[], bool] | None = None,
    poll_interval: float = 0.1,
    sleep_fn: Callable[[float], None] | None = None,
    clock_fn: Callable[[], float] = perf_counter,
) -> bool:
    """Sleep in small intervals; abort immediately if cancellation is requested."""
    if total_seconds <= 0.0:
        return True
    actual_sleep = sleep_fn if sleep_fn is not None else time.sleep
    deadline = clock_fn() + total_seconds
    while True:
        if should_cancel is not None and should_cancel():
            return False
        remaining = deadline - clock_fn()
        if remaining <= 0.0:
            return True
        actual_sleep(min(poll_interval, remaining))
