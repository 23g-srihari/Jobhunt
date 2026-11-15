"""Tests for Gaussian jitter generator, timing bounds, and interruptible sleep."""

import pytest

from jobhunt_api.shared.jitter import (
    default_micro_breather_jitter,
    default_page_flip_jitter,
    default_platform_breather_jitter,
    gaussian_jitter,
    human_reading_pause_jitter,
    interruptible_sleep,
    progressive_milestone_breather_jitter,
    progressive_page_flip_jitter,
)


def test_gaussian_jitter_clamps_to_min_floor() -> None:
    delay = gaussian_jitter(
        mean=10.0,
        std_dev=2.0,
        min_floor=8.0,
        max_ceiling=15.0,
        rng=lambda: 2.0,
    )
    assert delay == 8.0


def test_gaussian_jitter_clamps_to_max_ceiling() -> None:
    delay = gaussian_jitter(
        mean=10.0,
        std_dev=2.0,
        min_floor=8.0,
        max_ceiling=15.0,
        rng=lambda: 28.0,
    )
    assert delay == 15.0


def test_gaussian_jitter_returns_exact_sample_when_in_bounds() -> None:
    delay = gaussian_jitter(
        mean=10.0,
        std_dev=2.0,
        min_floor=5.0,
        max_ceiling=20.0,
        rng=lambda: 11.2345,
    )
    assert delay == 11.23


def test_gaussian_jitter_raises_when_floor_exceeds_ceiling() -> None:
    with pytest.raises(ValueError, match="min_floor cannot exceed max_ceiling"):
        gaussian_jitter(mean=10.0, std_dev=2.0, min_floor=20.0, max_ceiling=10.0)


def test_default_platform_breather_stays_within_bounds() -> None:
    for _ in range(50):
        delay = default_platform_breather_jitter()
        assert 10.0 <= delay <= 22.0


def test_default_page_flip_jitter_stays_within_bounds() -> None:
    for _ in range(50):
        delay = default_page_flip_jitter()
        assert 5.0 <= delay <= 12.0


def test_default_micro_breather_stays_within_bounds() -> None:
    for _ in range(50):
        delay = default_micro_breather_jitter()
        assert 20.0 <= delay <= 35.0


def test_human_reading_pause_jitter_stays_within_bounds() -> None:
    for _ in range(50):
        delay = human_reading_pause_jitter()
        assert 20.0 <= delay <= 30.0


def test_progressive_page_flip_bounds_by_page() -> None:
    for _ in range(30):
        assert 5.0 <= progressive_page_flip_jitter(page=1) <= 10.0
        assert 5.0 <= progressive_page_flip_jitter(page=5) <= 10.0
        assert 7.0 <= progressive_page_flip_jitter(page=6) <= 14.0
        assert 7.0 <= progressive_page_flip_jitter(page=10) <= 14.0
        assert 12.0 <= progressive_page_flip_jitter(page=11) <= 22.0


def test_progressive_milestone_breather_bounds_by_page() -> None:
    for _ in range(30):
        assert 20.0 <= progressive_milestone_breather_jitter(page=6) <= 35.0
        assert 20.0 <= progressive_milestone_breather_jitter(page=10) <= 35.0
        assert 35.0 <= progressive_milestone_breather_jitter(page=12) <= 55.0


def test_interruptible_sleep_completes_when_not_cancelled() -> None:
    current_time = 0.0
    slept_slices: list[float] = []

    def mock_clock() -> float:
        return current_time

    def mock_sleep(duration: float) -> None:
        nonlocal current_time
        slept_slices.append(duration)
        current_time += duration

    completed = interruptible_sleep(
        total_seconds=1.5,
        poll_interval=0.5,
        clock_fn=mock_clock,
        sleep_fn=mock_sleep,
    )

    assert completed is True
    assert current_time == 1.5
    assert slept_slices == [0.5, 0.5, 0.5]


def test_interruptible_sleep_aborts_immediately_on_cancellation() -> None:
    current_time = 0.0
    cancellation_requested = False
    slept_slices: list[float] = []

    def mock_clock() -> float:
        return current_time

    def mock_sleep(duration: float) -> None:
        nonlocal current_time, cancellation_requested
        slept_slices.append(duration)
        current_time += duration
        cancellation_requested = True

    completed = interruptible_sleep(
        total_seconds=25.0,
        poll_interval=0.5,
        should_cancel=lambda: cancellation_requested,
        clock_fn=mock_clock,
        sleep_fn=mock_sleep,
    )

    assert completed is False
    assert current_time == 0.5
    assert slept_slices == [0.5]


def test_interruptible_sleep_zero_or_negative_returns_immediately() -> None:
    assert interruptible_sleep(0.0) is True
    assert interruptible_sleep(-5.0) is True
