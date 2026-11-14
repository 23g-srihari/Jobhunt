"""Per-keyword-group collection planning, progress tracking, and execution."""

from .execution import PlannedCollectionService
from .models import (
    CollectionMode,
    CollectionPlan,
    PlannedUnit,
    SearchUnit,
    SearchUnitState,
    build_unit_id,
)
from .outcomes import (
    PlannedCollectionResult,
    PlannedUnitOutcome,
    SourceRunSummary,
    UnitOutcomeStatus,
)
from .planner import CollectionPlanner
from .state import (
    CollectionStateStore,
    InMemoryCollectionStateStore,
    mark_unit_bootstrapped,
    record_unit_failure,
    record_unit_success,
)

__all__ = [
    "CollectionMode",
    "CollectionPlan",
    "CollectionPlanner",
    "CollectionStateStore",
    "InMemoryCollectionStateStore",
    "PlannedCollectionResult",
    "PlannedCollectionService",
    "PlannedUnit",
    "PlannedUnitOutcome",
    "SearchUnit",
    "SearchUnitState",
    "SourceRunSummary",
    "UnitOutcomeStatus",
    "build_unit_id",
    "mark_unit_bootstrapped",
    "record_unit_failure",
    "record_unit_success",
]
