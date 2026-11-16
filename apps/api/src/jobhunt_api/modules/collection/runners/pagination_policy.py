"""Policy and bounded parameter generation for deep pagination."""

import random
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from time import perf_counter

from pydantic import BaseModel, Field

from ..planning.models import CollectionMode

CeilingGenerator = Callable[[], int]
SleepFn = Callable[[float], None]
JitterFn = Callable[[int], float] | Callable[[], float]


class PaginationTerminationReason(StrEnum):
    """Why the paginator stopped requesting subsequent pages."""

    CEILING_REACHED = "CEILING_REACHED"
    EMPTY_PAGE_RETURNED = "EMPTY_PAGE_RETURNED"
    SUB_PAGE_THRESHOLD_REACHED = "SUB_PAGE_THRESHOLD_REACHED"
    LOOP_MIRROR_DETECTED = "LOOP_MIRROR_DETECTED"
    PROVIDER_ERROR_PRESERVED = "PROVIDER_ERROR_PRESERVED"
    NO_ORGANIC_JOBS = "NO_ORGANIC_JOBS"
    DUPLICATE_SATURATION_REACHED = "DUPLICATE_SATURATION_REACHED"
    THROTTLE_BACKOFF = "THROTTLE_BACKOFF"


class PaginationPolicy(BaseModel):
    """Configuration for human-like bounded deep pagination."""

    mode: CollectionMode
    page_size: int = Field(default=20, ge=1, le=50)
    bootstrap_min_pages: int = Field(default=32, ge=1)
    bootstrap_max_pages: int = Field(default=42, ge=1)
    incremental_min_pages: int = Field(default=7, ge=1)
    incremental_max_pages: int = Field(default=12, ge=1)
    sub_page_threshold: int = Field(default=5, ge=0)
    batch_milestone_interval: int = Field(default=6, ge=2)
    duplicate_saturation_threshold: float = Field(default=0.90, ge=0.0, le=1.0)
    consecutive_saturated_pages_threshold: int = Field(default=2, ge=1)


@dataclass(frozen=True, slots=True)
class PaginationPacing:
    """Configurable pacing and timing hooks for paginated execution."""

    page_jitter: JitterFn | None = None
    micro_breather_jitter: JitterFn | None = None
    sleep_fn: SleepFn | None = None
    monotonic_clock: Callable[[], float] = perf_counter


def default_ceiling_generator(
    policy: PaginationPolicy,
    *,
    rng: Callable[[int, int], int] | None = None,
) -> int:
    """Generate an unpredictable page ceiling within the configured bounds."""
    chooser = rng or random.randint
    if policy.mode is CollectionMode.BOOTSTRAP:
        return chooser(policy.bootstrap_min_pages, policy.bootstrap_max_pages)
    return chooser(policy.incremental_min_pages, policy.incremental_max_pages)


def create_stealth_pagination_policy(
    mode: CollectionMode,
    *,
    bootstrap_max_pages: int = 10,
    incremental_max_pages: int = 10,
) -> PaginationPolicy:
    """Create a 10-page stealth pagination policy for bounded batch crawls."""
    return PaginationPolicy(
        mode=mode,
        page_size=20,
        bootstrap_min_pages=min(8, bootstrap_max_pages),
        bootstrap_max_pages=bootstrap_max_pages,
        incremental_min_pages=min(2, incremental_max_pages),
        incremental_max_pages=incremental_max_pages,
        sub_page_threshold=5,
        duplicate_saturation_threshold=0.90,
        consecutive_saturated_pages_threshold=2,
    )
