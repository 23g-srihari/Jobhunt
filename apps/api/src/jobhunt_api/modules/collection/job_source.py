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
