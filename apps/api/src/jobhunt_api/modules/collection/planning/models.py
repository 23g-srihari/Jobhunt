"""Domain contracts for per-keyword-group collection planning."""

import hashlib
from collections.abc import Mapping
from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated
from uuid import uuid4

from pydantic import Field, field_validator, model_validator

from ..contracts.base import CollectionContract, RequiredText
from ..contracts.job_search import CountryCode
from ..contracts.search_profile import SearchKeywords
from ..contracts.sources import JobSourceName

UnitId = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]

_UNIT_ID_SEPARATOR = "\x1f"


class CollectionMode(StrEnum):
    """How much history a planned unit must fetch on its next run."""

    BOOTSTRAP = "bootstrap"
    INCREMENTAL = "incremental"


def build_unit_id(*, search_term: str, location: str, country_code: str) -> str:
    """Derive the stable identity of one searchable unit."""
    canonical_identity = _UNIT_ID_SEPARATOR.join(
        (
            search_term.strip().casefold(),
            location.strip().casefold(),
            country_code.strip().casefold(),
        )
    )
    return hashlib.sha256(canonical_identity.encode("utf-8")).hexdigest()


class SearchUnit(CollectionContract):
    """One independent search target shared by any number of profiles."""

    unit_id: UnitId
    search_term: RequiredText
    location: RequiredText
    country_code: CountryCode

    @classmethod
    def from_keywords(
        cls,
        keywords: SearchKeywords,
        *,
        location: str,
        country_code: str,
    ) -> SearchUnit:
        normalized_location = location.strip()
        normalized_country = country_code.strip().lower()
        search_term = keywords.search_term
        return cls(
            unit_id=build_unit_id(
                search_term=search_term,
                location=normalized_location,
                country_code=normalized_country,
            ),
            search_term=search_term,
            location=normalized_location,
            country_code=normalized_country,
        )


class SearchUnitState(CollectionContract):
    """Durable collection progress for one search unit."""

    unit_id: UnitId
    bootstrapped_at: datetime | None = None
    last_collected_at: datetime | None = None
    consecutive_failures: int = Field(default=0, ge=0)
    completed_sources: frozenset[JobSourceName] = frozenset()
    pending_sources: frozenset[JobSourceName] = frozenset()
    last_success_by_source: Mapping[JobSourceName, datetime] = Field(
        default_factory=dict
    )
    source_failures: Mapping[JobSourceName, int] = Field(default_factory=dict)
    quarantined_sources: Mapping[JobSourceName, str] = Field(default_factory=dict)
    active_run_id: str | None = None

    @field_validator("bootstrapped_at", "last_collected_at")
    @classmethod
    def timestamps_must_be_utc(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return value
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamps must include a timezone.")
        return value.astimezone(UTC)

    @field_validator("last_success_by_source")
    @classmethod
    def source_timestamps_must_be_utc(
        cls, value: Mapping[JobSourceName, datetime]
    ) -> Mapping[JobSourceName, datetime]:
        return {source: _as_utc(timestamp) for source, timestamp in value.items()}

    @property
    def has_bootstrapped(self) -> bool:
        return self.bootstrapped_at is not None

    def is_source_quarantined(self, source: JobSourceName) -> bool:
        return source in self.quarantined_sources


class PlannedUnit(CollectionContract):
    """A search unit together with the lookback windows chosen for this run."""

    unit: SearchUnit
    mode: CollectionMode
    planned_at: datetime
    sources_to_collect: frozenset[JobSourceName] = Field(min_length=1)
    hours_old_by_source: Mapping[JobSourceName, int] = Field(default_factory=dict)
    paused_reasons: Mapping[JobSourceName, str] = Field(default_factory=dict)

    @field_validator("planned_at")
    @classmethod
    def planned_at_must_be_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("planned_at must include a timezone.")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def windows_must_cover_exactly_the_selected_sources(self) -> PlannedUnit:
        if set(self.hours_old_by_source) != set(self.sources_to_collect):
            raise ValueError(
                "Every selected source must have exactly one lookback window."
            )
        return self

    @property
    def hours_old(self) -> int:
        return max(self.hours_old_by_source.values())


class CollectionPlan(CollectionContract):
    """The immutable work list for one collection cycle."""

    planned_at: datetime
    units: tuple[PlannedUnit, ...] = ()
    run_id: str = Field(default_factory=lambda: uuid4().hex)

    @field_validator("planned_at")
    @classmethod
    def planned_at_must_be_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("planned_at must include a timezone.")
        return value.astimezone(UTC)

    @property
    def bootstrap_units(self) -> tuple[PlannedUnit, ...]:
        return tuple(
            planned_unit
            for planned_unit in self.units
            if planned_unit.mode is CollectionMode.BOOTSTRAP
        )

    @property
    def incremental_units(self) -> tuple[PlannedUnit, ...]:
        return tuple(
            planned_unit
            for planned_unit in self.units
            if planned_unit.mode is CollectionMode.INCREMENTAL
        )


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamps must include a timezone.")
    return value.astimezone(UTC)
