"""Pure identity-based deduplication and content-change classification."""

from collections.abc import Iterable, Mapping

from ..contracts import DiscoveredJobPosting
from .content_fingerprint import (
    calculate_job_content_hash,
    calculate_metadata_hash,
    canonical_description,
)
from .models import (
    DuplicateJobConflict,
    JobBatchDeduplicationResult,
    JobBatchHistoryResult,
    JobChangeType,
    JobDeduplicationOutcome,
    JobIdentity,
    VersionedJobPosting,
)


def version_job_posting(job: DiscoveredJobPosting) -> VersionedJobPosting:
    """Create an immutable identity/content snapshot from a validated job."""

    return VersionedJobPosting(
        identity=JobIdentity.from_job_posting(job),
        content_hash=calculate_job_content_hash(job),
        job=job,
    )


def classify_job_against_history(
    incoming_job: DiscoveredJobPosting,
    existing_job: VersionedJobPosting | None,
) -> JobDeduplicationOutcome:
    """Compare one known ID without using title/company as identity."""

    incoming_version = version_job_posting(incoming_job)
    if existing_job is None:
        return _new_job_outcome(incoming_version)
    if incoming_version.identity.job_id != existing_job.identity.job_id:
        raise ValueError("Existing job identity does not match the incoming job.")
    return _compare_existing_job(incoming_version, existing_job)


def deduplicate_job_batch(
    jobs: Iterable[DiscoveredJobPosting],
) -> JobBatchDeduplicationResult:
    """Collapse identical IDs and isolate conflicting versions from usable output."""

    versions_by_identity: dict[str, list[VersionedJobPosting]] = {}
    for job in jobs:
        version = version_job_posting(job)
        versions_by_identity.setdefault(version.identity.job_id, []).append(version)

    unique_jobs: list[VersionedJobPosting] = []
    conflicts: list[DuplicateJobConflict] = []
    duplicate_count = 0
    for job_id, versions in versions_by_identity.items():
        duplicate_count += len(versions) - 1
        if len(versions) > 1:
            conflicts.append(
                DuplicateJobConflict(
                    job_id=job_id,
                    conflicting_versions=tuple(versions),
                )
            )
        else:
            unique_jobs.append(versions[0])
    return JobBatchDeduplicationResult(
        unique_jobs=tuple(unique_jobs),
        duplicate_count=duplicate_count,
        conflicts=tuple(conflicts),
    )


def classify_jobs_against_history(
    incoming_jobs: Iterable[DiscoveredJobPosting],
    existing_jobs_by_id: Mapping[str, VersionedJobPosting],
) -> JobBatchHistoryResult:
    """Classify usable jobs while isolating conflicts instead of aborting the batch."""

    batch_result = deduplicate_job_batch(incoming_jobs)
    outcomes = tuple(
        classify_job_against_history(
            version.job,
            existing_jobs_by_id.get(version.identity.job_id),
        )
        for version in batch_result.unique_jobs
    )
    return JobBatchHistoryResult(
        outcomes=outcomes,
        conflicts=batch_result.conflicts,
    )


def _new_job_outcome(incoming: VersionedJobPosting) -> JobDeduplicationOutcome:
    return JobDeduplicationOutcome(
        change_type=JobChangeType.NEW,
        incoming=incoming,
        existing=None,
        should_reanalyze=True,
        retained_job=incoming.job,
    )


def _compare_existing_job(
    incoming: VersionedJobPosting,
    existing: VersionedJobPosting,
) -> JobDeduplicationOutcome:
    if incoming.content_hash == existing.content_hash:
        return _comparison_outcome(incoming, existing, JobChangeType.UNCHANGED)

    metadata_changed = calculate_metadata_hash(incoming.job) != calculate_metadata_hash(
        existing.job
    )
    if metadata_changed:
        return _comparison_outcome(incoming, existing, JobChangeType.CHANGED)

    incoming_description = canonical_description(incoming.job.description)
    existing_description = canonical_description(existing.job.description)
    if incoming_description is None or existing_description is None:
        return _comparison_outcome(incoming, existing, JobChangeType.UNCHANGED)
    return _comparison_outcome(incoming, existing, JobChangeType.CHANGED)


def _comparison_outcome(
    incoming: VersionedJobPosting,
    existing: VersionedJobPosting,
    change_type: JobChangeType,
) -> JobDeduplicationOutcome:
    return JobDeduplicationOutcome(
        change_type=change_type,
        incoming=incoming,
        existing=existing,
        should_reanalyze=change_type is not JobChangeType.UNCHANGED,
        retained_job=_retain_richer_description(incoming.job, existing.job),
    )


def _retain_richer_description(
    incoming_job: DiscoveredJobPosting,
    existing_job: DiscoveredJobPosting,
) -> DiscoveredJobPosting:
    """Keep available enrichment when one observation has no description."""

    if canonical_description(incoming_job.description) is not None:
        return incoming_job
    if canonical_description(existing_job.description) is not None:
        return existing_job.model_copy(
            update={"collected_at": incoming_job.collected_at}
        )
    return incoming_job
