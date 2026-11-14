"""JobSpy row mapping tests using URL-based job identity."""

import math
from datetime import UTC, datetime
from typing import cast

import pytest

from jobhunt_api.modules.collection.adapters.jobspy.common.job_posting_mapper import (
    JobSpyJobPostingMapper,
)
from jobhunt_api.modules.collection.contracts import (
    DiscoveredJobPosting,
    InvalidJobPostingError,
    JobSourceName,
    build_job_identifier,
)
from tests.conftest import FIXED_COLLECTED_AT
from tests.fixtures.linkedin_job_rows import linkedin_row

_CANONICAL_LINKEDIN_VIEW = "https://linkedin.com/jobs/view/4312345678"
_CANONICAL_LINKEDIN_999 = "https://linkedin.com/jobs/view/999"


def map_linkedin_job(**overrides: object) -> DiscoveredJobPosting:
    """Build a sanitized provider row for each boundary case."""

    return JobSpyJobPostingMapper().map_job_posting(
        cast("dict[str, object]", linkedin_row(**overrides)),
        source=JobSourceName.LINKEDIN,
        collected_at=FIXED_COLLECTED_AT,
    )


def test_normalizes_linkedin_record_without_losing_source_fields() -> None:
    job = map_linkedin_job()

    assert job.job_id == build_job_identifier(
        JobSourceName.LINKEDIN, _CANONICAL_LINKEDIN_VIEW
    )
    assert job.source == JobSourceName.LINKEDIN
    assert job.company == "Example Technologies"
    assert job.role == "Python Developer"
    assert job.location == "Bengaluru, Karnataka, India"
    assert str(job.job_link) == _CANONICAL_LINKEDIN_VIEW
    assert (
        str(job.direct_job_link)
        == "https://www.linkedin.com/jobs/view/4312345678/apply"
    )
    assert job.date_posted is not None
    assert job.date_posted.isoformat() == "2026-11-13"
    assert job.description == "Build backend services."
    assert job.is_remote is False
    assert job.collected_at == FIXED_COLLECTED_AT


def test_different_job_urls_produce_different_ids() -> None:
    job_a = map_linkedin_job(id=None, job_url="https://www.linkedin.com/jobs/view/999")
    job_b = map_linkedin_job(id=None, job_url="https://www.linkedin.com/jobs/view/888")

    assert job_a.job_id != job_b.job_id


def test_same_job_url_always_produces_the_same_id() -> None:
    job_a = map_linkedin_job(
        id="li-123", job_url="https://www.linkedin.com/jobs/view/999"
    )
    job_b = map_linkedin_job(id=None, job_url="https://www.linkedin.com/jobs/view/999")

    assert job_a.job_id == job_b.job_id


def test_tracking_parameters_are_removed_from_canonical_url() -> None:
    job_tracking = map_linkedin_job(
        job_url="https://www.linkedin.com/jobs/view/999?utm_source=google"
    )
    job_clean = map_linkedin_job(job_url="https://www.linkedin.com/jobs/view/999")

    assert job_tracking.job_id == job_clean.job_id
    assert "utm_source" not in str(job_tracking.job_link)


def test_host_aliases_produce_the_same_canonical_url_and_id() -> None:
    job_www = map_linkedin_job(job_url="https://www.linkedin.com/jobs/view/999")
    job_bare = map_linkedin_job(job_url="https://linkedin.com/jobs/view/999")

    assert job_www.job_id == job_bare.job_id
    assert str(job_www.job_link) == str(job_bare.job_link)


@pytest.mark.parametrize("missing_value", [None, "", "   ", math.nan])
def test_missing_title_fails_safely(missing_value: object) -> None:
    with pytest.raises(InvalidJobPostingError):
        map_linkedin_job(title=missing_value)


@pytest.mark.parametrize(
    ("field_name", "value"),
    [
        ("job_url", "http://www.linkedin.com/jobs/view/123"),
        ("job_url", "https://evil.example/jobs/view/123"),
        ("job_url", "https://user:password@www.linkedin.com/jobs/view/123"),
        ("job_url", "https://www.linkedin.com:invalid/jobs/view/123"),
        ("job_url", "https://www.linkedin.com:443/jobs/view/123"),
        ("job_url", "not a URL"),
        ("date_posted", "yesterday"),
        ("date_posted", "2026-13-01"),
        ("is_remote", "false"),
    ],
)
def test_invalid_provider_values_are_rejected(field_name: str, value: object) -> None:
    with pytest.raises(InvalidJobPostingError):
        map_linkedin_job(**{field_name: value})


def test_missing_optional_fields_are_preserved_as_none() -> None:
    job = map_linkedin_job(
        description=math.nan,
        is_remote=math.nan,
        date_posted=math.nan,
    )

    assert job.description is None
    assert job.is_remote is None
    assert job.date_posted is None


def test_provider_optional_company_and_location_are_preserved_as_missing() -> None:
    job = map_linkedin_job(company=None, location=float("nan"))

    assert job.company is None
    assert job.location is None
    assert job.job_id.startswith("linkedin:")


def test_numpy_scalars_are_normalized_to_supported_python_values() -> None:
    np = pytest.importorskip("numpy")

    job = map_linkedin_job(
        is_remote=np.bool_(True),
        date_posted=np.datetime64("2026-11-13"),
        company=np.str_("Example Technologies"),
    )

    assert job.is_remote is True
    assert job.company == "Example Technologies"
    assert job.date_posted is not None
    assert job.date_posted.isoformat() == "2026-11-13"


def test_datetime_publication_value_preserves_only_its_explicit_date() -> None:
    job = map_linkedin_job(date_posted=datetime(2026, 11, 13, 18, 30, tzinfo=UTC))

    assert job.date_posted is not None
    assert job.date_posted.isoformat() == "2026-11-13"
