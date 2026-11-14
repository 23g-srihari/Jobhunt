"""Exhaustive URL-based identity, content fingerprint, and deduplication tests."""

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import HttpUrl, ValidationError

from jobhunt_api.modules.collection.contracts import (
    DiscoveredJobPosting,
    JobSourceName,
    build_job_identifier,
)
from jobhunt_api.modules.collection.deduplication.content_fingerprint import (
    calculate_job_content_hash,
)
from jobhunt_api.modules.collection.deduplication.models import JobChangeType
from jobhunt_api.modules.collection.deduplication.service import (
    classify_job_against_history,
    classify_jobs_against_history,
    deduplicate_job_batch,
    version_job_posting,
)
from tests.test_collection_contracts import make_discovered_job

LINKEDIN_URL = "https://www.linkedin.com/jobs/view/123"
ANOTHER_URL = "https://www.linkedin.com/jobs/view/999"
INDEED_URL = "https://in.indeed.com/viewjob?jk=123"


def make_job(
    url: str = LINKEDIN_URL,
    source: JobSourceName = JobSourceName.LINKEDIN,
    **overrides: Any,
) -> DiscoveredJobPosting:
    """Create a test job with the given URL and source."""

    canonical_url = url.replace("www.linkedin.com", "linkedin.com")
    return make_discovered_job(
        source=source,
        job_link=HttpUrl(url),
        job_id=build_job_identifier(source, canonical_url),
        **overrides,
    )


def test_five_jobs_sharing_title_and_company_have_distinct_ids() -> None:
    urls = [f"https://www.linkedin.com/jobs/view/{n}" for n in range(5)]
    canonical = [u.replace("www.linkedin.com", "linkedin.com") for u in urls]
    jobs = [
        make_discovered_job(
            job_id=build_job_identifier(JobSourceName.LINKEDIN, c),
            job_link=HttpUrl(u),
            source=JobSourceName.LINKEDIN,
        )
        for u, c in zip(urls, canonical, strict=True)
    ]

    result = deduplicate_job_batch(jobs)

    assert len(result.unique_jobs) == 5
    assert result.duplicate_count == 0


def test_same_url_on_different_sources_does_not_merge() -> None:
    linkedin_job = make_job(LINKEDIN_URL, JobSourceName.LINKEDIN)
    indeed_job = make_job(INDEED_URL, JobSourceName.INDEED)

    result = deduplicate_job_batch([linkedin_job, indeed_job])

    assert len(result.unique_jobs) == 2


def test_same_url_twice_in_one_batch_is_a_conflict() -> None:
    result = deduplicate_job_batch([make_job(), make_job()])

    assert result.unique_jobs == ()
    assert len(result.conflicts) == 1
    assert len(result.conflicts[0].conflicting_versions) == 2


def test_unrelated_job_stays_usable_when_one_url_conflicts() -> None:
    unrelated = make_job(ANOTHER_URL)

    result = deduplicate_job_batch([make_job(), make_job(), unrelated])

    assert len(result.unique_jobs) == 1
    assert result.unique_jobs[0].identity.job_id == unrelated.job_id
    assert result.duplicate_count == 1


def test_collection_timestamp_does_not_change_content_fingerprint() -> None:
    first = make_job(collected_at=datetime(2026, 11, 13, 9, 0, tzinfo=UTC))
    later = make_job(collected_at=datetime(2026, 11, 13, 10, 0, tzinfo=UTC))

    assert calculate_job_content_hash(first) == calculate_job_content_hash(later)


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("  Python Developer  ", "Python Developer"),
        ("First line\r\nSecond line", "First line\nSecond line"),
        ("", None),
    ],
)
def test_whitespace_normalization_avoids_false_content_changes(
    first: str | None,
    second: str | None,
) -> None:
    first_job = make_job(role=first or "Python Developer", description=first)
    second_job = make_job(role=second or "Python Developer", description=second)

    assert calculate_job_content_hash(first_job) == calculate_job_content_hash(
        second_job
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"role": "python developer"},
        {"description": "- Parent\n  - Nested skill"},
        {"role": "Senior Python Developer"},
        {"company": "Different Company"},
        {"location": "Hyderabad, India"},
        {"description": "New required experience."},
        {"is_remote": True},
    ],
)
def test_meaningful_content_changes_produce_different_fingerprints(
    overrides: dict[str, Any],
) -> None:
    assert calculate_job_content_hash(make_job()) != calculate_job_content_hash(
        make_job(**overrides)
    )


def test_content_hash_is_stable_across_repeated_calls() -> None:
    job = make_job()

    assert calculate_job_content_hash(job) == calculate_job_content_hash(job)
    assert len(calculate_job_content_hash(job)) == 64


def test_domain_contract_is_immutable_after_construction() -> None:
    job = make_job()

    with pytest.raises(ValidationError):
        job.role = "Changed later"


def test_new_job_is_classified_as_new_and_needs_analysis() -> None:
    outcome = classify_job_against_history(make_job(), None)

    assert outcome.change_type is JobChangeType.NEW
    assert outcome.should_reanalyze is True


def test_same_url_and_content_is_unchanged_and_skips_analysis() -> None:
    existing = version_job_posting(make_job())

    outcome = classify_job_against_history(make_job(), existing)

    assert outcome.change_type is JobChangeType.UNCHANGED
    assert outcome.should_reanalyze is False


def test_same_url_with_updated_description_is_changed() -> None:
    existing = version_job_posting(make_job(description="Old details."))

    outcome = classify_job_against_history(
        make_job(description="New responsibilities."),
        existing,
    )

    assert outcome.change_type is JobChangeType.CHANGED
    assert outcome.should_reanalyze is True
    assert outcome.retained_job.description == "New responsibilities."


def test_missing_new_description_does_not_erase_richer_existing_description() -> None:
    existing = version_job_posting(make_job(description="Full details."))

    outcome = classify_job_against_history(make_job(description=None), existing)

    assert outcome.change_type is JobChangeType.UNCHANGED
    assert outcome.should_reanalyze is False
    assert outcome.retained_job.description == "Full details."


def test_missing_existing_description_keeps_new_enrichment() -> None:
    existing = version_job_posting(make_job(description=None))

    outcome = classify_job_against_history(
        make_job(description="Full details."), existing
    )

    assert outcome.change_type is JobChangeType.UNCHANGED
    assert outcome.should_reanalyze is False
    assert outcome.retained_job.description == "Full details."


def test_metadata_change_is_changed_even_when_descriptions_match() -> None:
    existing = version_job_posting(make_job(description="Same details."))

    outcome = classify_job_against_history(
        make_job(company="Different Company", description="Same details."),
        existing,
    )

    assert outcome.change_type is JobChangeType.CHANGED
    assert outcome.should_reanalyze is True


def test_mismatched_identity_is_rejected() -> None:
    unrelated = version_job_posting(make_job(ANOTHER_URL))

    with pytest.raises(ValueError, match="identity"):
        classify_job_against_history(make_job(), unrelated)


def test_batch_history_isolates_conflicts_without_blocking_other_outcomes() -> None:
    existing = version_job_posting(make_job())
    new_job = make_job(ANOTHER_URL)

    result = classify_jobs_against_history(
        [new_job, make_job(), make_job()],
        {existing.identity.job_id: existing},
    )

    assert len(result.outcomes) == 1
    assert result.outcomes[0].change_type is JobChangeType.NEW
    assert len(result.conflicts) == 1


def test_empty_batch_produces_no_work() -> None:
    result = deduplicate_job_batch([])
    history = classify_jobs_against_history([], {})

    assert result.unique_jobs == ()
    assert result.duplicate_count == 0
    assert history.outcomes == ()
    assert history.conflicts == ()
