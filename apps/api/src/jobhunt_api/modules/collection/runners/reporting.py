"""Reports for controlled, manually approved source smoke tests."""

from datetime import datetime
from enum import StrEnum

from ..contracts import (
    CollectionError,
    CollectionErrorCategory,
    CollectionWarning,
    DiscoveredJobPosting,
    JobCollectionResult,
    JobSearchRequest,
    JobSourceName,
)
from ..contracts.base import CollectionContract


class SmokeSourceStatus(StrEnum):
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"


class SourceSmokeReport(CollectionContract):
    """Safe, serializable diagnostics for one role/source request."""

    role: str
    source: JobSourceName
    status: SmokeSourceStatus
    elapsed_seconds: float
    result_count: int
    duplicate_job_id_count: int
    missing_company_count: int
    missing_location_count: int
    missing_description_count: int
    errors: tuple[CollectionError, ...] = ()
    warnings: tuple[CollectionWarning, ...] = ()
    jobs: tuple[DiscoveredJobPosting, ...] = ()

    @property
    def is_throttled(self) -> bool:
        """Return true if any error on this report indicates a rate-limit."""
        return any(
            error.category is CollectionErrorCategory.RATE_LIMITED
            for error in self.errors
        )

    @classmethod
    def from_collection_result(
        cls,
        *,
        search_request: JobSearchRequest,
        source: JobSourceName,
        elapsed_seconds: float,
        result: JobCollectionResult,
    ) -> SourceSmokeReport:
        """Summarize one source result without hiding partial/failed outcomes."""
        job_ids = [job.job_id for job in result.jobs]
        duplicate_count = len(job_ids) - len(set(job_ids))
        if result.is_complete:
            status = SmokeSourceStatus.COMPLETED
        elif result.jobs:
            status = SmokeSourceStatus.PARTIAL
        else:
            status = SmokeSourceStatus.FAILED
        return cls(
            role=search_request.role,
            source=source,
            status=status,
            elapsed_seconds=round(elapsed_seconds, 3),
            result_count=len(result.jobs),
            duplicate_job_id_count=duplicate_count,
            missing_company_count=sum(job.company is None for job in result.jobs),
            missing_location_count=sum(job.location is None for job in result.jobs),
            missing_description_count=sum(
                job.description is None for job in result.jobs
            ),
            errors=result.errors,
            warnings=result.warnings,
            jobs=result.jobs,
        )


class SmokeRunReport(CollectionContract):
    """All source/role outcomes from one explicitly initiated smoke run."""

    started_at: datetime
    elapsed_seconds: float
    source_reports: tuple[SourceSmokeReport, ...]

    @property
    def completed_source_count(self) -> int:
        return sum(
            report.status is SmokeSourceStatus.COMPLETED
            for report in self.source_reports
        )

    @property
    def failed_source_count(self) -> int:
        return sum(
            report.status is SmokeSourceStatus.FAILED for report in self.source_reports
        )
