"""The result contracts of executing one collection plan."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from ..contracts import DiscoveredJobPosting
from ..contracts.sources import JobSourceName
from .models import CollectionMode, CollectionPlan, SearchUnit


class UnitOutcomeStatus(StrEnum):
    """Roll-up of the source outcomes collected for one search unit."""

    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"


@dataclass(frozen=True)
class SourceRunSummary:
    """Diagnostic summary for one unit and source combination."""

    keyword_group: str
    source: str
    status: str
    found: int
    elapsed_seconds: float
    errors: tuple[str, ...]
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class PlannedUnitOutcome:
    """What one planned unit produced and how its progress changed."""

    unit: SearchUnit
    mode: CollectionMode
    hours_old_by_source: Mapping[JobSourceName, int]
    status: UnitOutcomeStatus
    completed_sources: frozenset[JobSourceName]
    failed_sources: frozenset[JobSourceName]
    jobs: tuple[DiscoveredJobPosting, ...]
    total_raw: int
    duplicate_count: int
    source_summaries: tuple[SourceRunSummary, ...]
    throttled_sources: frozenset[JobSourceName] = frozenset()

    @property
    def hours_old(self) -> int:
        return max(self.hours_old_by_source.values())


@dataclass(frozen=True)
class PlannedCollectionResult:
    """The combined result of executing one collection plan."""

    plan: CollectionPlan
    unit_outcomes: tuple[PlannedUnitOutcome, ...]
    jobs: tuple[DiscoveredJobPosting, ...]
    total_raw: int
    duplicate_count: int
    run_id: str | None = None

    @property
    def effective_run_id(self) -> str:
        return self.run_id or self.plan.run_id

    def __repr__(self) -> str:
        return (
            f"PlannedCollectionResult("
            f"run_id='{self.effective_run_id}', "
            f"units={len(self.unit_outcomes)}, "
            f"jobs={len(self.jobs)}, "
            f"raw={self.total_raw}, "
            f"duplicates={self.duplicate_count})"
        )
