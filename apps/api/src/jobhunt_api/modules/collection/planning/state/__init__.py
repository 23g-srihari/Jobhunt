"""Collection progress: port, implementations, and pure transitions."""

from .file import JsonFileCollectionStateStore
from .lock import ProcessAlreadyRunningError, acquire_process_lock
from .memory import InMemoryCollectionStateStore
from .port import CollectionStateStore
from .sqlite import SqliteCollectionStateStore
from .transitions import (
    clear_source_quarantine,
    mark_unit_bootstrapped,
    mark_unit_started,
    record_unit_failure,
    record_unit_success,
    record_unit_throttled,
)

__all__ = [
    "CollectionStateStore",
    "InMemoryCollectionStateStore",
    "JsonFileCollectionStateStore",
    "ProcessAlreadyRunningError",
    "SqliteCollectionStateStore",
    "acquire_process_lock",
    "clear_source_quarantine",
    "mark_unit_bootstrapped",
    "mark_unit_started",
    "record_unit_failure",
    "record_unit_success",
    "record_unit_throttled",
]
