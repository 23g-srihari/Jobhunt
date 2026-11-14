"""Provider-independent collection input, posting, result, and identity contracts."""

import subprocess
import sys
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from pydantic import HttpUrl, ValidationError

from jobhunt_api.modules.collection.contracts import (
    CollectionError,
    CollectionErrorCategory,
    CollectionSettings,
    DiscoveredJobPosting,
    JobCollectionResult,
    JobSearchRequest,
    JobSourceName,
    build_job_identifier,
)
from jobhunt_api.modules.collection.contracts.job_posting import _URL_HASH_LENGTH

CONTRACTS_DIRECTORY = (
    Path(__file__).parents[1]
    / "src"
    / "jobhunt_api"
    / "modules"
    / "collection"
    / "contracts"
)

CANONICAL_LINKEDIN_URL = "https://www.linkedin.com/jobs/view/123"
CANONICAL_INDEED_URL = "https://in.indeed.com/viewjob?jk=123"


def make_discovered_job(**overrides: Any) -> DiscoveredJobPosting:
    canonical_url = str(overrides.pop("job_link", HttpUrl(CANONICAL_LINKEDIN_URL)))
    source = overrides.get("source", JobSourceName.LINKEDIN)
    values: dict[str, Any] = {
        "job_id": build_job_identifier(source, canonical_url),
        "source": source,
        "company": "Example",
        "role": "Python Developer",
        "location": "Bengaluru",
        "job_link": HttpUrl(canonical_url),
        "collected_at": datetime(2026, 11, 13, 18, 0, tzinfo=UTC),
    }
    values.update(overrides)
    return DiscoveredJobPosting(**values)


def test_bootstrap_window_is_explicitly_fifteen_days() -> None:
    """The bootstrap window is the agreed fifteen-day history."""

    settings = CollectionSettings()

    assert settings.bootstrap_window_days == 15
    assert settings.bootstrap_window_hours == 360


def test_collection_settings_reject_invalid_window() -> None:
    with pytest.raises(ValidationError):
        CollectionSettings(bootstrap_window_days=0)


def test_search_request_trims_role_and_location() -> None:
    search_request = JobSearchRequest(
        role="  Python Developer  ", location="  Bengaluru  ", hours_old=336
    )

    assert search_request.role == "Python Developer"
    assert search_request.location == "Bengaluru"


@pytest.mark.parametrize("field_name", ["role", "location"])
def test_search_request_rejects_whitespace_only_required_fields(
    field_name: str,
) -> None:
    values: dict[str, Any] = {
        "role": "Python Developer",
        "location": "Bengaluru",
        "hours_old": 336,
    }
    values[field_name] = "   "

    with pytest.raises(ValidationError):
        JobSearchRequest(**values)


def test_job_id_is_url_derived_and_source_qualified() -> None:
    job = make_discovered_job()

    assert job.job_id.startswith("linkedin:")
    assert len(job.job_id) == len("linkedin:") + _URL_HASH_LENGTH


def test_same_url_always_produces_the_same_job_id() -> None:
    first = make_discovered_job()
    second = make_discovered_job()

    assert first.job_id == second.job_id


def test_different_urls_produce_different_job_ids() -> None:
    linkedin_job = make_discovered_job()
    other_url_job = make_discovered_job(
        job_link=HttpUrl("https://www.linkedin.com/jobs/view/999"),
        job_id=build_job_identifier(
            JobSourceName.LINKEDIN,
            "https://linkedin.com/jobs/view/999",
        ),
    )

    assert linkedin_job.job_id != other_url_job.job_id


def test_different_sources_with_same_path_produce_different_job_ids() -> None:
    linkedin_job = make_discovered_job()
    indeed_job = make_discovered_job(
        source=JobSourceName.INDEED,
        job_link=HttpUrl(CANONICAL_INDEED_URL),
        job_id=build_job_identifier(JobSourceName.INDEED, CANONICAL_INDEED_URL),
    )

    assert linkedin_job.job_id != indeed_job.job_id


def test_collected_at_is_normalized_to_utc() -> None:
    india_timezone = timezone(timedelta(hours=5, minutes=30))
    job = make_discovered_job(
        collected_at=datetime(2026, 11, 13, 18, 0, tzinfo=india_timezone)
    )

    assert job.collected_at.tzinfo == UTC
    assert job.collected_at.hour == 12
    assert job.collected_at.minute == 30


def test_naive_collected_at_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_discovered_job(collected_at=datetime(2026, 11, 13, 18, 0))


def test_search_request_defaults_to_india_without_implicit_usa_search() -> None:
    search_request = JobSearchRequest(
        role="Python Developer", location="Bengaluru", hours_old=336
    )

    assert search_request.country_code == "india"


def test_domain_contract_is_immutable_after_construction() -> None:
    job = make_discovered_job()

    with pytest.raises(ValidationError):
        job.role = "Changed later"


def test_empty_result_without_errors_is_complete() -> None:
    result = JobCollectionResult()

    assert result.jobs == ()
    assert result.is_complete is True


def test_error_result_is_not_complete() -> None:
    result = JobCollectionResult(
        errors=(
            CollectionError(
                category=CollectionErrorCategory.RATE_LIMITED,
                message="Rate limited.",
                retryable=True,
            ),
        )
    )

    assert result.is_complete is False


def test_contract_modules_do_not_load_jobspy_or_pandas() -> None:
    import_script = """
import sys
from pathlib import Path
contracts = Path(sys.argv[1])
for file_path in contracts.glob('*.py'):
    module_name = file_path.stem
    if module_name != '__init__':
        __import__(f'jobhunt_api.modules.collection.contracts.{module_name}')
assert 'jobspy' not in sys.modules
assert 'pandas' not in sys.modules
"""
    completed_process = subprocess.run(
        [sys.executable, "-c", import_script, str(CONTRACTS_DIRECTORY)],
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed_process.returncode == 0, completed_process.stderr
