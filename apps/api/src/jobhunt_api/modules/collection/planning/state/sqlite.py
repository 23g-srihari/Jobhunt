"""SQLite-backed persistence for collection progress and retirements."""

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock

from ...storage.database import get_connection, init_database
from ..models import SearchUnitState
from .port import CollectionStateStore
from .serialization import deserialize_unit_state, serialize_unit_state

_LOGGER = logging.getLogger(__name__)


class SqliteCollectionStateStore(CollectionStateStore):
    """Durable SQLite store for per-unit progress and retirements."""

    def __init__(self, db_path: Path | str) -> None:
        self._db_path = Path(db_path)
        self._lock = Lock()
        init_database(self._db_path)

    def get_state(self, unit_id: str) -> SearchUnitState | None:
        """Return stored progress for one unit, or None when absent."""
        with self._lock, get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT state_json FROM collection_state WHERE unit_id = ?;",
                (unit_id,),
            ).fetchone()
        if row is None or row["state_json"] is None:
            return None
        return self._decode_state(unit_id, str(row["state_json"]))

    def save_state(self, state: SearchUnitState) -> None:
        """Upsert unit state atomically without overwriting its retired flag."""
        payload = json.dumps(serialize_unit_state(state), sort_keys=True)
        now_iso = datetime.now(UTC).isoformat()
        with self._lock, get_connection(self._db_path) as conn:
            conn.execute(
                """
                INSERT INTO collection_state (unit_id, state_json, retired, updated_at)
                VALUES (?, ?, 0, ?)
                ON CONFLICT(unit_id) DO UPDATE SET
                    state_json = excluded.state_json,
                    updated_at = excluded.updated_at;
                """,
                (state.unit_id, payload, now_iso),
            )
            conn.commit()

    def is_retired(self, unit_id: str) -> bool:
        """Report whether a unit is marked as retired."""
        with self._lock, get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT retired FROM collection_state WHERE unit_id = ?;",
                (unit_id,),
            ).fetchone()
        return bool(row is not None and row["retired"])

    def retire_unit(self, unit_id: str) -> None:
        """Mark a unit as retired while preserving any recorded progress."""
        now_iso = datetime.now(UTC).isoformat()
        with self._lock, get_connection(self._db_path) as conn:
            conn.execute(
                """
                INSERT INTO collection_state (unit_id, state_json, retired, updated_at)
                VALUES (?, NULL, 1, ?)
                ON CONFLICT(unit_id) DO UPDATE SET
                    retired = 1,
                    updated_at = excluded.updated_at;
                """,
                (unit_id, now_iso),
            )
            conn.commit()

    def clear_retirement(self, unit_id: str) -> None:
        """Clear a unit's retired flag if present."""
        now_iso = datetime.now(UTC).isoformat()
        with self._lock, get_connection(self._db_path) as conn:
            conn.execute(
                """
                UPDATE collection_state
                SET retired = 0, updated_at = ?
                WHERE unit_id = ? AND retired != 0;
                """,
                (now_iso, unit_id),
            )
            conn.commit()

    def list_states(self) -> tuple[SearchUnitState, ...]:
        """Return every stored progress record ordered by unit identity."""
        with self._lock, get_connection(self._db_path) as conn:
            rows = conn.execute(
                """
                SELECT unit_id, state_json
                FROM collection_state
                WHERE state_json IS NOT NULL
                ORDER BY unit_id ASC;
                """
            ).fetchall()
        states: list[SearchUnitState] = []
        for row in rows:
            decoded = self._decode_state(str(row["unit_id"]), str(row["state_json"]))
            if decoded is not None:
                states.append(decoded)
        return tuple(states)

    def _decode_state(self, unit_id: str, raw_json: str) -> SearchUnitState | None:
        try:
            payload = json.loads(raw_json)
            if not isinstance(payload, dict):
                raise ValueError("collection_state state_json must be a JSON object.")
            return deserialize_unit_state(payload)
        except Exception as exc:
            _LOGGER.warning("Corrupt collection_state for %s ignored: %s", unit_id, exc)
            return None
