"""Sanitized JobSpy-shaped LinkedIn rows; no live provider data."""

from typing import Any


def linkedin_row(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": "li-4312345678",
        "site": "linkedin",
        "job_url": "https://www.linkedin.com/jobs/view/4312345678/?trk=public_jobs",
        "job_url_direct": "https://www.linkedin.com/jobs/view/4312345678/apply",
        "title": "Python Developer",
        "company": "Example Technologies",
        "location": "Bengaluru, Karnataka, India",
        "date_posted": "2026-11-13",
        "description": "Build backend services.",
        "is_remote": False,
        "job_type": "fulltime",
        "min_amount": None,
    }
    row.update(overrides)
    return row
