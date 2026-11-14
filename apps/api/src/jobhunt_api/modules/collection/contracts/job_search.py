"""User-independent input for one bounded job-board search."""

from typing import Annotated

from pydantic import Field, StringConstraints

from .base import CollectionContract, RequiredText

CountryCode = Annotated[
    str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=1)
]


class CollectionSettings(CollectionContract):
    """Named collection windows; orchestration and retry policy are later concerns."""

    bootstrap_window_days: int = Field(default=14, ge=1, le=31)
    incremental_overlap_minutes: int = Field(default=120, ge=60, le=1440)

    @property
    def bootstrap_window_hours(self) -> int:
        """Return the bootstrap window in the unit expected by JobSpy."""

        hours_per_day = 24
        return self.bootstrap_window_days * hours_per_day


class JobSearchRequest(CollectionContract):
    """Describe one source/role/location search without provider-specific arguments."""

    role: RequiredText
    location: RequiredText
    hours_old: int = Field(gt=0, le=744)
    results_wanted: int = Field(default=20, ge=1, le=1000)
    offset: int = Field(default=0, ge=0)
    fetch_descriptions: bool = False
    country_code: CountryCode = "india"
