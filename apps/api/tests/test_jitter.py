"""Tests for Gaussian jitter generator and timing bounds."""

import pytest

from jobhunt_api.shared.jitter import (
    default_page_flip_jitter,
    default_platform_breather_jitter,
    gaussian_jitter,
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
