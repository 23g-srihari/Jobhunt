"""Manual smoke-script argument and safe-output tests; no live provider calls."""

from datetime import UTC, datetime

import pytest

from jobhunt_api.modules.collection.contracts import (
    CollectionError,
    CollectionErrorCategory,
    JobCollectionResult,
    JobSearchRequest,
    JobSourceName,
)
from jobhunt_api.modules.collection.runners.reporting import (
    SmokeRunReport,
    SourceSmokeReport,
)
from scripts.smoke_sources import parse_arguments, print_report
from tests.test_collection_contracts import make_discovered_job


def test_cli_defaults_to_bounded_five_result_samples() -> None:
    settings = parse_arguments([])

    assert settings.location == "Bengaluru"
    assert settings.hours_old == 336
    assert settings.limit_per_source == 5
    assert settings.fetch_descriptions is False
    assert len(settings.roles or []) == 0


def test_cli_enables_description_enrichment_only_explicitly() -> None:
    settings = parse_arguments(["--fetch-descriptions"])

    assert settings.fetch_descriptions is True


def test_cli_rejects_unbounded_result_count() -> None:
    with pytest.raises(SystemExit):
        parse_arguments(["--limit-per-source", "1000"])


def test_print_report_includes_source_status_and_safe_job_metadata(
    capsys: pytest.CaptureFixture[str],
) -> None:
    source_result = JobCollectionResult(
        jobs=(make_discovered_job(description="Sensitive description"),)
    )
    source_report = SourceSmokeReport.from_collection_result(
        search_request=JobSearchRequest(
            role="Python Developer", location="Bengaluru", hours_old=336
        ),
        source=JobSourceName.LINKEDIN,
        elapsed_seconds=1.25,
        result=source_result,
    )
    report = SmokeRunReport(
        started_at=datetime(2026, 11, 13, 12, 30, tzinfo=UTC),
        elapsed_seconds=1.25,
        source_reports=(source_report,),
    )

    print_report(report)
    output = capsys.readouterr().out

    assert "Python Developer" in output
    assert "LinkedIn: completed" in output
    assert "linkedin:" in output
    assert "Sensitive description" not in output
    assert "description_length=21" in output


def test_print_report_does_not_include_provider_payload(
    capsys: pytest.CaptureFixture[str],
) -> None:
    source_result = JobCollectionResult(
        errors=(
            CollectionError(
                category=CollectionErrorCategory.RATE_LIMITED,
                message="Source throttled safely.",
            ),
        )
    )
    source_report = SourceSmokeReport.from_collection_result(
        search_request=JobSearchRequest(
            role="Python Developer", location="Bengaluru", hours_old=336
        ),
        source=JobSourceName.NAUKRI,
        elapsed_seconds=0.5,
        result=source_result,
    )
    report = SmokeRunReport(
        started_at=datetime(2026, 11, 13, 12, 30, tzinfo=UTC),
        elapsed_seconds=0.5,
        source_reports=(source_report,),
    )

    print_report(report)
    output = capsys.readouterr().out

    assert "Naukri: failed" in output
    assert "Source throttled safely." in output
    assert "provider_payload" not in output
