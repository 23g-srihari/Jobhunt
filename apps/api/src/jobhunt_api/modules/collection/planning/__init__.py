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
    JsonFileCollectionStateStore,
    ProcessAlreadyRunningError,
    SqliteCollectionStateStore,
    acquire_process_lock,
    clear_source_quarantine,
    mark_unit_bootstrapped,
    mark_unit_started,
    record_unit_failure,
    record_unit_success,
    record_unit_throttled,
)

__all__ = [
    "CollectionMode",
    "CollectionPlan",
    "CollectionPlanner",
    "CollectionStateStore",
    "InMemoryCollectionStateStore",
    "JsonFileCollectionStateStore",
    "PlannedCollectionResult",
    "PlannedCollectionService",
    "PlannedUnit",
    "PlannedUnitOutcome",
    "ProcessAlreadyRunningError",
    "SearchUnit",
    "SearchUnitState",
    "SourceRunSummary",
    "SqliteCollectionStateStore",
    "UnitOutcomeStatus",
    "acquire_process_lock",
    "build_unit_id",
    "clear_source_quarantine",
    "mark_unit_bootstrapped",
    "mark_unit_started",
    "record_unit_failure",
    "record_unit_success",
    "record_unit_throttled",
]
