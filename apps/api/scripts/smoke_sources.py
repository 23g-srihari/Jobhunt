"""Run an explicit bounded multi-source smoke test from the command line.

Example from the repository root:
    .venv/Scripts/python apps/api/scripts/smoke_sources.py --limit-per-source 5

This is an opt-in live test, not a scheduler, durable crawl, or unit-test dependency.
"""

import argparse
import sys
from collections.abc import Sequence

from jobhunt_api.modules.collection.contracts import JobSearchRequest
from jobhunt_api.modules.collection.runners.reporting import SmokeRunReport
from jobhunt_api.modules.collection.runners.runner import (
    build_default_smoke_runner,
    build_role_smoke_report,
)

DEFAULT_ROLES = (
    "Python Developer",
    "Backend Developer",
    "AI Engineer",
    "Software Engineer",
    "Full Stack Developer",
)
DEFAULT_LOCATION = "Bengaluru"
DEFAULT_HOURS_OLD = 336
DEFAULT_LIMIT_PER_SOURCE = 5
MAX_RESULTS_PER_SOURCE = 20


def parse_arguments(arguments: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse bounded live-smoke settings; no credentials are accepted or printed."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--role",
        action="append",
        dest="roles",
        help=(
            "Role to search. Repeat for multiple roles; defaults to five agreed roles."
        ),
    )
    parser.add_argument("--location", default=DEFAULT_LOCATION)
    parser.add_argument("--hours-old", type=int, default=DEFAULT_HOURS_OLD)
    parser.add_argument(
        "--fetch-descriptions",
        action="store_true",
        help=(
            "Fetch full descriptions where supported. LinkedIn/Naukri make one "
            "additional request per job; Indeed usually includes them inline."
        ),
    )
    parser.add_argument(
        "--limit-per-source",
        type=int,
        default=DEFAULT_LIMIT_PER_SOURCE,
        choices=range(1, MAX_RESULTS_PER_SOURCE + 1),
        metavar="1-20",
    )
    return parser.parse_args(arguments)


def main(arguments: Sequence[str] | None = None) -> int:
    """Run roles sequentially and sources concurrently; print safe summaries."""

    settings = parse_arguments(arguments)
    roles = settings.roles or list(DEFAULT_ROLES)
    runner = build_default_smoke_runner()

    for role in roles:
        report = build_role_smoke_report(
            runner,
            JobSearchRequest(
                role=role,
                location=settings.location,
                hours_old=settings.hours_old,
                results_wanted=settings.limit_per_source,
                fetch_descriptions=settings.fetch_descriptions,
            ),
        )
        print_report(report)
    return 0


def print_report(report: SmokeRunReport) -> None:
    """Print source status and job links, excluding descriptions/provider payloads."""

    print(f"\nROLE: {report.source_reports[0].role}")
    print(f"Elapsed: {report.elapsed_seconds:.3f}s")
    for source_report in report.source_reports:
        print(
            f"\n{source_report.source.display_name}: "
            f"{source_report.status.value}, "
            f"jobs={source_report.result_count}, "
            f"duplicates={source_report.duplicate_job_id_count}, "
            f"missing_company={source_report.missing_company_count}, "
            f"missing_location={source_report.missing_location_count}, "
            f"missing_description={source_report.missing_description_count}, "
            f"elapsed={source_report.elapsed_seconds:.3f}s"
        )
        for error in source_report.errors:
            print(
                f"  ERROR {error.category.value}: {error.message} "
                f"(retryable={error.retryable})"
            )
        for warning in source_report.warnings:
            print(f"  WARNING: {warning.message}")
        for job in source_report.jobs:
            description_length = len(job.description) if job.description else 0
            print(
                f"  {job.job_id} | {job.company or 'Unknown company'} | "
                f"{job.role} | {job.location or 'Unknown location'} | "
                f"{job.date_posted or 'Unknown date'} | "
                f"description_length={description_length} | {job.job_link}"
            )


if __name__ == "__main__":
    sys.exit(main())
