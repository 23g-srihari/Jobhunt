"""In-memory implementation of the collection progress port."""

from threading import Lock

from ..models import SearchUnitState


class InMemoryCollectionStateStore:
    """Process-local state store for tests and local development."""

    def __init__(self) -> None:
        self._states: dict[str, SearchUnitState] = {}
        self._retired_unit_ids: set[str] = set()
        self._lock = Lock()

    def get_state(self, unit_id: str) -> SearchUnitState | None:
        with self._lock:
            return self._states.get(unit_id)

    def save_state(self, state: SearchUnitState) -> None:
        with self._lock:
            self._states[state.unit_id] = state

    def is_retired(self, unit_id: str) -> bool:
        with self._lock:
            return unit_id in self._retired_unit_ids

    def retire_unit(self, unit_id: str) -> None:
        with self._lock:
            self._retired_unit_ids.add(unit_id)

    def clear_retirement(self, unit_id: str) -> None:
        with self._lock:
            self._retired_unit_ids.discard(unit_id)

    def list_states(self) -> tuple[SearchUnitState, ...]:
        with self._lock:
            return tuple(self._states[unit_id] for unit_id in sorted(self._states))

    def clear(self) -> None:
        with self._lock:
            self._states.clear()
            self._retired_unit_ids.clear()
