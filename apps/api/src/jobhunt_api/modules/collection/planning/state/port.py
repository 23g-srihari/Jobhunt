"""The port that collection planning reads and writes progress through."""

from typing import Protocol

from ..models import SearchUnitState


class CollectionStateStore(Protocol):
    """Persistence boundary for per-unit collection progress."""

    def get_state(self, unit_id: str) -> SearchUnitState | None:
        """Return the stored progress for one unit, or None when unknown."""
        ...

    def save_state(self, state: SearchUnitState) -> None:
        """Replace the stored progress for one unit atomically."""
        ...

    def is_retired(self, unit_id: str) -> bool:
        """Report whether a unit was removed from every profile."""
        ...

    def retire_unit(self, unit_id: str) -> None:
        """Mark a unit as removed from every profile."""
        ...

    def clear_retirement(self, unit_id: str) -> None:
        """Remove the retirement marker from a unit."""
        ...

    def list_states(self) -> tuple[SearchUnitState, ...]:
        """Return every stored progress record, ordered by unit identity."""
        ...
