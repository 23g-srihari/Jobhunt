"""Identity, content-version, and deduplication outcome contracts."""

from enum import StrEnum

from ..contracts import DiscoveredJobPosting, JobSourceName
from ..contracts.base import CollectionContract

CONTENT_FINGERPRINT_VERSION = 1


class JobIdentity(CollectionContract):
    """URL-derived, source-qualified identity; no platform IDs or fallback concepts."""

    job_id: str
    source: JobSourceName

    @classmethod
    def from_job_posting(cls, job: DiscoveredJobPosting) -> JobIdentity:
        """Read identity directly from a validated, immutable job posting."""

        return cls(job_id=job.job_id, source=job.source)


class VersionedJobPosting(CollectionContract):
    """An immutable discovered job and its independently calculated content version."""

    identity: JobIdentity
    content_hash: str
    job: DiscoveredJobPosting


class JobChangeType(StrEnum):
    NEW = "new"
    UNCHANGED = "unchanged"
    CHANGED = "changed"


class JobDeduplicationOutcome(CollectionContract):
    """One incoming job's content comparison with the known version of the same ID."""

    change_type: JobChangeType
    incoming: VersionedJobPosting
    existing: VersionedJobPosting | None = None
    should_reanalyze: bool
    retained_job: DiscoveredJobPosting


class DuplicateJobConflict(CollectionContract):
    """Same-URL versions that cannot be safely unified without review."""

    job_id: str
    conflicting_versions: tuple[VersionedJobPosting, ...]


class JobBatchDeduplicationResult(CollectionContract):
    """Usable nonconflicting jobs plus conflicts isolated from the normal pipeline."""

    unique_jobs: tuple[VersionedJobPosting, ...]
    duplicate_count: int
    conflicts: tuple[DuplicateJobConflict, ...] = ()


class JobBatchHistoryResult(CollectionContract):
    """History outcomes for valid jobs; conflicts do not block unrelated work."""

    outcomes: tuple[JobDeduplicationOutcome, ...]
    conflicts: tuple[DuplicateJobConflict, ...] = ()
