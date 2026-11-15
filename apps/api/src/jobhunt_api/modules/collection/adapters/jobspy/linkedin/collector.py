"""Public LinkedIn collector entry point backed by the pinned JobSpy client."""

from collections.abc import Callable
from datetime import UTC, datetime

import pandas as pd
from jobspy import scrape_jobs

from ....contracts import JobCollectionResult, JobSearchRequest, JobSourceName
from ....job_source import JobSource
from ..common.collection_runner import JobSpyCollectionRunner
from .diagnostics import (
    LinkedInLogDiagnostics,
    capture_linkedin_log_diagnostics,
    convert_log_diagnostics_to_errors,
)

JobSpyClient = Callable[..., pd.DataFrame]
CollectionClock = Callable[[], datetime]


class LinkedInJobCollector(JobSource):
    """Fetch and translate one bounded LinkedIn search; no retries or persistence."""

    def __init__(
        self,
        jobspy_client: JobSpyClient = scrape_jobs,
        collection_clock: CollectionClock | None = None,
        collection_runner: JobSpyCollectionRunner | None = None,
        user_agent: str | None = None,
    ) -> None:
        """Accept the provider client, clock, and composed collection runner."""
        self._jobspy_client = jobspy_client
        self._collection_clock = collection_clock or (lambda: datetime.now(UTC))
        self._collection_runner = collection_runner or JobSpyCollectionRunner()
        self._user_agent = user_agent

    @property
    def source_name(self) -> JobSourceName:
        """Return the stable LinkedIn source identifier."""
        return JobSourceName.LINKEDIN

    def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
        """Return normalized LinkedIn jobs and every detected collection failure."""
        log_diagnostics = LinkedInLogDiagnostics()
        return self._collection_runner.run(
            source=self.source_name,
            collected_at=self._collection_clock(),
            fetch_jobs=lambda: self._fetch_jobs_frame(search_request),
            capture_diagnostics=lambda: capture_linkedin_log_diagnostics(
                log_diagnostics
            ),
            convert_diagnostics=lambda: convert_log_diagnostics_to_errors(
                log_diagnostics
            ),
        )

    def _fetch_jobs_frame(self, search_request: JobSearchRequest) -> pd.DataFrame:
        """Translate the provider-neutral request into one LinkedIn JobSpy call."""
        call_kwargs: dict[str, object] = {
            "site_name": [self.source_name.value],
            "search_term": search_request.role,
            "location": search_request.location,
            "hours_old": search_request.hours_old,
            "results_wanted": search_request.results_wanted,
            "offset": search_request.offset,
            "fetch_description": search_request.fetch_descriptions,
            "description_format": "markdown",
            "country_indeed": search_request.country_code,
            "verbose": 0,
        }
        if self._user_agent is not None:
            call_kwargs["user_agent"] = self._user_agent

        return self._jobspy_client(**call_kwargs)
