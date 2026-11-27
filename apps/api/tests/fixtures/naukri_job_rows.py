"""Sanitized Naukri JobSpy/search/detail records; no live provider content."""

from datetime import UTC, datetime
from typing import Any


def naukri_job_row(**overrides: Any) -> dict[str, Any]:
    """Return one JobSpy-shaped Naukri row with a stable synthetic identity."""

    row: dict[str, Any] = {
        "id": "nk-naukri-python-001",
        "site": "naukri",
        "job_url": (
            "https://www.naukri.com/job-listings-python-developer"
            "-example-naukri-python-001?utm_source=test"
        ),
        "job_url_direct": "https://careers.example.com/jobs/naukri-python-001",
        "title": "Python Developer",
        "company": "Example Technologies",
        "location": "Bengaluru, India",
        "date_posted": datetime(2026, 11, 13, tzinfo=UTC).date(),
        "description": None,
        "is_remote": False,
    }
    row.update(overrides)
    return row


def naukri_search_job(**overrides: Any) -> dict[str, Any]:
    """Return the minimal raw Naukri search record required by JobSpy 1.4.1."""

    current_epoch_milliseconds = int(datetime.now(UTC).timestamp() * 1000)
    job: dict[str, Any] = {
        "jobId": "naukri-python-001",
        "companyApplyJob": False,
        "title": "Python Developer",
        "companyName": "Example Technologies",
        "staticUrl": "example-technologies",
        "jdURL": (
            "/job-listings-python-developer-example-naukri-python-001?utm_source=test"
        ),
        "logoPathV3": None,
        "createdDate": current_epoch_milliseconds,
        "employmentType": "Full Time",
        "applyRedirectUrl": "https://careers.example.com/jobs/naukri-python-001",
        "placeholders": [
            {"type": "location", "label": "Bengaluru"},
            {"type": "salary", "label": "Not disclosed"},
        ],
        "salaryDetail": {
            "hideSalary": True,
            "minimumSalary": None,
            "maximumSalary": None,
            "currency": "INR",
        },
        "tagsAndSkills": "Python,FastAPI,AWS",
        "experienceText": "1-3 Years",
        "ambitionBoxData": {},
    }
    job.update(overrides)
    return job


def naukri_search_response(
    jobs: list[dict[str, Any]], *, total_jobs: int | None = None
) -> dict[str, Any]:
    """Wrap raw jobs in the Naukri search response shape used by JobSpy."""

    return {
        "noOfJobs": len(jobs) if total_jobs is None else total_jobs,
        "jobDetails": jobs,
    }


def naukri_details_response() -> dict[str, Any]:
    """Return a sanitized successful Naukri description-enrichment response."""

    return {
        "jobDetails": {
            "createdDate": datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"),
            "description": "<p>Build Python and FastAPI services.</p>",
            "industry": "IT Services",
            "functionalArea": "Engineering",
            "employmentType": "Full Time",
            "applyRedirectUrl": "https://careers.example.com/jobs/naukri-python-001",
            "companyDetail": {"details": "Example company", "address": "Bengaluru"},
        }
    }
