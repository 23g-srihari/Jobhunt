"""Durable and in-memory persistence ports for bounded scheduler slot state."""

import logging
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from typing import Protocol

from ..storage.database import get_connection, init_database
from .models import SchedulerState

_LOGGER = logging.getLogger(__name__)


class SchedulerStateStore(Protocol):
    """Persistence contract for scheduler completion timestamps."""

    def load_state(self) -> SchedulerState:
        """Load durable scheduler state with runtime lock reset."""
        ...

    def save_state(self, state: SchedulerState) -> None:
        """Persist scheduler completion metadata atomically."""
        ...


class InMemorySchedulerStateStore:
    """In-memory scheduler state store for isolated deterministic unit tests."""

    def __init__(self, initial_state: SchedulerState | None = None) -> None:
        self._state = (initial_state or SchedulerState()).model_copy(
            update={"is_running": False}
        )

    def load_state(self) -> SchedulerState:
        """Return stored state with is_running reset to False."""
        return self._state.model_copy(update={"is_running": False})

    def save_state(self, state: SchedulerState) -> None:
        """Store scheduler completion metadata in memory."""
        self._state = state.model_copy(update={"is_running": False})


class SqliteSchedulerStateStore:
    """SQLite-backed singleton store for bounded scheduler progress."""

    def __init__(self, db_path: Path | str) -> None:
        self._db_path = Path(db_path)
        self._lock = Lock()
        init_database(self._db_path)

    def load_state(self) -> SchedulerState:
        """Load persisted slot state, clearing any stale crash lock flag."""
        with self._lock, get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT last_completed_slot_id, last_run_at "
                "FROM scheduler_state WHERE id = 1;"
            ).fetchone()
        if row is None:
            return SchedulerState()

        slot_raw = row["last_completed_slot_id"]
        slot_id = str(slot_raw).strip() if isinstance(slot_raw, str) else None
        if not slot_id:
            slot_id = None

        last_run_at = _parse_iso_datetime(row["last_run_at"])
        return SchedulerState(
            last_completed_slot_id=slot_id,
            last_run_at=last_run_at,
            is_running=False,
        )

    def save_state(self, state: SchedulerState) -> None:
        """Persist completed slot metadata atomically into row id=1."""
        last_run_iso = (
            state.last_run_at.isoformat() if state.last_run_at is not None else None
        )
        updated_iso = datetime.now(UTC).isoformat()
        with self._lock, get_connection(self._db_path) as conn:
            conn.execute(
                """
                INSERT INTO scheduler_state (
                    id, last_completed_slot_id, last_run_at, updated_at
                )
                VALUES (1, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    last_completed_slot_id = excluded.last_completed_slot_id,
                    last_run_at = excluded.last_run_at,
                    updated_at = excluded.updated_at;
                """,
                (state.last_completed_slot_id, last_run_iso, updated_iso),
            )
            conn.commit()


def _parse_iso_datetime(raw_value: object) -> datetime | None:
    """Parse stored ISO timestamp cleanly, logging and ignoring bad data."""
    if raw_value is None or raw_value == "":
        return None
    if not isinstance(raw_value, str):
        _LOGGER.warning("Ignoring non-string scheduler last_run_at value.")
        return None
    try:
        parsed = datetime.fromisoformat(raw_value)
    except ValueError as exc:
        _LOGGER.warning("Ignoring corrupt scheduler last_run_at timestamp: %s", exc)
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
