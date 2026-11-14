"""Sanitized Indeed JobSpy and GraphQL records; no live provider content."""

from datetime import UTC, datetime
from typing import Any


def indeed_job_row(**overrides: Any) -> dict[str, Any]:
    """Return one JobSpy-shaped Indeed row with a stable synthetic identity."""

    row: dict[str, Any] = {
        "id": "in-india-python-001",
        "site": "indeed",
        "job_url": "https://in.indeed.com/viewjob?jk=india-python-001&utm_source=test",
        "job_url_direct": "https://careers.example.com/jobs/python-001",
        "title": "Python Developer",
        "company": "Example Technologies",
        "location": "Bengaluru, Karnataka, India",
        "date_posted": datetime(2026, 11, 13, tzinfo=UTC).date(),
        "description": "Build Python and FastAPI services.",
        "is_remote": False,
    }
    row.update(overrides)
    return row


def indeed_graphql_job(**overrides: Any) -> dict[str, Any]:
    """Return the minimal sanitized raw job required by JobSpy's Indeed model."""

    job: dict[str, Any] = {
        "key": "india-python-001",
        "title": "Python Developer",
        "sourceEmployerName": "Example Technologies",
        "dateOnIndeed": 1763539200000,
        "description": {"html": "<p>Build Python and FastAPI services.</p>"},
        "employer": {"name": "Example Technologies"},
        "location": {"countryCode": "IN", "admin1Code": "KA", "city": "Bengaluru"},
        "recruit": {"viewJobUrl": "https://careers.example.com/jobs/python-001"},
        "attributes": [],
        "compensation": {
            "estimated": None,
            "baseSalary": None,
            "currencyCode": "INR",
        },
    }
    job.update(overrides)
    return job


def indeed_graphql_response(
    jobs: list[dict[str, Any]], *, next_cursor: str | None = None
) -> dict[str, Any]:
    """Wrap raw jobs in the GraphQL shape consumed by JobSpy 1.4.1."""

    return {
        "data": {
            "jobSearch": {
                "results": [{"job": job} for job in jobs],
                "pageInfo": {"nextCursor": next_cursor},
            }
        }
    }
