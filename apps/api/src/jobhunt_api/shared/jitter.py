"""Gaussian jitter generators for unpredictable human-like pacing."""

import random
from collections.abc import Callable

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
