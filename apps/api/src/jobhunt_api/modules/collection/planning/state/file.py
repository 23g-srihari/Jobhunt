"""Atomic JSON file persistence for collection progress and retirements."""

import json
import logging
import os
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

from ...contracts.sources import JobSourceName
from ..models import SearchUnitState
from .port import CollectionStateStore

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
                unit_id: _deserialize_state(data) for unit_id, data in units_raw.items()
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
                unit_id: _serialize_state(state)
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


def _serialize_state(state: SearchUnitState) -> dict[str, object]:
    return {
        "unit_id": state.unit_id,
        "bootstrapped_at": (
            state.bootstrapped_at.isoformat() if state.bootstrapped_at else None
        ),
        "last_collected_at": (
            state.last_collected_at.isoformat() if state.last_collected_at else None
        ),
        "consecutive_failures": state.consecutive_failures,
        "completed_sources": sorted(s.value for s in state.completed_sources),
        "pending_sources": sorted(s.value for s in state.pending_sources),
        "last_success_by_source": {
            source.value: dt.isoformat()
            for source, dt in sorted(state.last_success_by_source.items())
        },
        "source_failures": {
            source.value: count
            for source, count in sorted(state.source_failures.items())
        },
        "quarantined_sources": {
            source.value: reason
            for source, reason in sorted(state.quarantined_sources.items())
        },
        "active_run_id": state.active_run_id,
    }


def _deserialize_state(data: Mapping[str, object]) -> SearchUnitState:
    unit_id = str(data["unit_id"])
    bootstrapped_raw = data.get("bootstrapped_at")
    last_collected_raw = data.get("last_collected_at")
    bootstrapped_at = (
        datetime.fromisoformat(str(bootstrapped_raw)).astimezone(UTC)
        if bootstrapped_raw
        else None
    )
    last_collected_at = (
        datetime.fromisoformat(str(last_collected_raw)).astimezone(UTC)
        if last_collected_raw
        else None
    )
    completed_raw = data.get("completed_sources")
    completed = (
        frozenset(JobSourceName(str(s)) for s in completed_raw)
        if isinstance(completed_raw, (list, tuple, set, frozenset))
        else frozenset()
    )
    pending_raw = data.get("pending_sources")
    pending = (
        frozenset(JobSourceName(str(s)) for s in pending_raw)
        if isinstance(pending_raw, (list, tuple, set, frozenset))
        else frozenset()
    )
    success_raw = data.get("last_success_by_source", {})
    last_success: dict[JobSourceName, datetime] = {}
    if isinstance(success_raw, dict):
        for src, ts in success_raw.items():
            last_success[JobSourceName(str(src))] = datetime.fromisoformat(
                str(ts)
            ).astimezone(UTC)

    source_failures_raw = data.get("source_failures", {})
    source_failures: dict[JobSourceName, int] = {}
    if isinstance(source_failures_raw, dict):
        for src, count in source_failures_raw.items():
            source_failures[JobSourceName(str(src))] = int(str(count))

    quarantined_raw = data.get("quarantined_sources", {})
    quarantined: dict[JobSourceName, str] = {}
    if isinstance(quarantined_raw, dict):
        for src, reason in quarantined_raw.items():
            quarantined[JobSourceName(str(src))] = str(reason)

    failures_raw = data.get("consecutive_failures", 0)
    consecutive_failures = int(str(failures_raw)) if failures_raw else 0
    return SearchUnitState(
        unit_id=unit_id,
        bootstrapped_at=bootstrapped_at,
        last_collected_at=last_collected_at,
        consecutive_failures=consecutive_failures,
        completed_sources=completed,
        pending_sources=pending,
        last_success_by_source=last_success,
        source_failures=source_failures,
        quarantined_sources=quarantined,
        active_run_id=(
            str(data["active_run_id"]) if data.get("active_run_id") else None
        ),
    )
