"""The application-facing boundary implemented by each job-board adapter."""

from typing import Protocol

from .contracts import JobCollectionResult, JobSearchRequest, JobSourceName


class JobSource(Protocol):
    """Collect one bounded request; scheduling and retries belong to orchestration."""

    @property
    def source_name(self) -> JobSourceName:
        """Identify the board that owns the returned postings."""
        ...

    def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
        """Return valid postings plus sanitized errors and warnings for this request."""
        ...


class JobDescriptionFetcher(Protocol):
    """Fetch the full description of a single posting from its job link."""

    def fetch_description(
        self,
        source: JobSourceName,
        job_link: str,
    ) -> str | None:
        """Return markdown description or None if unavailable or expired."""
        ...
