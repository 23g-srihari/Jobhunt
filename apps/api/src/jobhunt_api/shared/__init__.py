"""Shared time, clock, and jitter utilities."""

from .clock import Clock, as_utc, utc_now
from .jitter import (
    JitterGenerator,
    default_micro_breather_jitter,
    default_page_flip_jitter,
    default_platform_breather_jitter,
    gaussian_jitter,
    human_reading_pause_jitter,
    interruptible_sleep,
    progressive_milestone_breather_jitter,
    progressive_page_flip_jitter,
)

__all__ = [
    "Clock",
    "JitterGenerator",
    "as_utc",
    "default_micro_breather_jitter",
    "default_page_flip_jitter",
    "default_platform_breather_jitter",
    "gaussian_jitter",
    "human_reading_pause_jitter",
    "interruptible_sleep",
    "progressive_milestone_breather_jitter",
    "progressive_page_flip_jitter",
    "utc_now",
]
