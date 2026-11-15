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
