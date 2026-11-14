"""Failures raised while translating untrusted provider job postings."""

from .sources import JobSourceName


class InvalidJobPostingError(Exception):
    """A provider posting cannot satisfy the normalized job-posting contract."""

    def __init__(self, source: JobSourceName, reason: str) -> None:
        """Create a safe, source-qualified validation error."""

        super().__init__(f"{source.value}: {reason}")
        self.source = source
