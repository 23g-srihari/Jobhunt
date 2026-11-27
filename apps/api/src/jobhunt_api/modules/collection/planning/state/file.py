"""Atomic JSON file persistence for collection progress and retirements."""

import json
import logging
import os
import time
from pathlib import Path

from ..models import SearchUnitState
from .port import CollectionStateStore
from .serialization import deserialize_unit_state, serialize_unit_state

_LOGGER = logging.getLogger(__name__)


class JsonFileCollectionStateStore(CollectionStateStore):
    """Durable state store that atomically writes progress to a JSON file."""

    def __init__(self, file_path: Path | str) -> None:
        self._path = Path(file_path).resolve()
        self._states: dict[str, SearchUnitState] = {}
        self._retired: set[str] = set()
        self._load()

    def get_state(self, unit_id: str) -> SearchUnitState | None:
        return self._states.get(unit_id)

    def save_state(self, state: SearchUnitState) -> None:
        self._states[state.unit_id] = state
        self._flush()

    def is_retired(self, unit_id: str) -> bool:
        return unit_id in self._retired

    def retire_unit(self, unit_id: str) -> None:
        self._retired.add(unit_id)
        self._flush()

    def clear_retirement(self, unit_id: str) -> None:
        if unit_id in self._retired:
            self._retired.discard(unit_id)
            self._flush()

    def list_states(self) -> tuple[SearchUnitState, ...]:
        return tuple(self._states[unit_id] for unit_id in sorted(self._states))

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            self._retired = set(raw.get("retired_units", []))
            units_raw = raw.get("units", {})
            self._states = {
                unit_id: deserialize_unit_state(data)
                for unit_id, data in units_raw.items()
            }
        except Exception as exc:
            _LOGGER.warning(
                "State file %s corrupt, starting fresh: %s", self._path, exc
            )
            self._states = {}
            self._retired = set()

    def _flush(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._path.with_suffix(f"{self._path.suffix}.tmp")
        payload = {
            "version": 1,
            "retired_units": sorted(self._retired),
            "units": {
                unit_id: serialize_unit_state(state)
                for unit_id, state in sorted(self._states.items())
            },
        }
        with tmp_path.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())

        for attempt in range(3):
            try:
                os.replace(tmp_path, self._path)
                break
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(0.05)
