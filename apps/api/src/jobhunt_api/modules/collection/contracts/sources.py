"""Job-board identifiers understood by the collection domain."""

from enum import StrEnum


class JobSourceName(StrEnum):
    """Stable machine names; display-label mapping belongs to a later boundary."""

    LINKEDIN = "linkedin"
    INDEED = "indeed"
    NAUKRI = "naukri"

    @property
    def display_name(self) -> str:
        """Return the exact source label with its intended capitalization."""

        display_names = {
            JobSourceName.LINKEDIN: "LinkedIn",
            JobSourceName.INDEED: "Indeed",
            JobSourceName.NAUKRI: "Naukri",
        }
        return display_names[self]
