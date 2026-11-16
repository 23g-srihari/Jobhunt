"""Unit tests for the JobSpy description fetcher adapter."""

from unittest.mock import MagicMock

from jobhunt_api.modules.collection.adapters.jobspy import JobSpyDescriptionFetcher
from jobhunt_api.modules.collection.contracts import JobSourceName


def test_fetch_linkedin_description_success() -> None:
    session = MagicMock()
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.url = "https://www.linkedin.com/jobs/view/9988776655"
    mock_response.text = """
    <html>
        <body>
            <div class="show-more-less-html__markup">
                <p>We are seeking a <strong>Python Backend Engineer</strong>.</p>
                <ul>
                    <li>3+ years Python experience</li>
                    <li>FastAPI and PostgreSQL</li>
                </ul>
            </div>
        </body>
    </html>
    """
    session.get.return_value = mock_response

    fetcher = JobSpyDescriptionFetcher(session=session)
    desc = fetcher.fetch_description(
        JobSourceName.LINKEDIN,
        "https://linkedin.com/jobs/view/9988776655",
    )

    assert desc is not None
    assert "Python Backend Engineer" in desc
    assert "FastAPI and PostgreSQL" in desc
    assert len(desc) > 30


def test_fetch_linkedin_redirect_to_login_returns_none() -> None:
    session = MagicMock()
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.url = "https://www.linkedin.com/login?from=jobs"
    mock_response.text = "<html><body>Login to view</body></html>"
    session.get.return_value = mock_response

    fetcher = JobSpyDescriptionFetcher(session=session)
    desc = fetcher.fetch_description(
        JobSourceName.LINKEDIN,
        "https://linkedin.com/jobs/view/9988776655",
    )
    assert desc is None


def test_fetch_linkedin_404_returns_none() -> None:
    session = MagicMock()
    mock_response = MagicMock()
    mock_response.status_code = 404
    session.get.return_value = mock_response

    fetcher = JobSpyDescriptionFetcher(session=session)
    desc = fetcher.fetch_description(
        JobSourceName.LINKEDIN,
        "https://linkedin.com/jobs/view/9988776655",
    )
    assert desc is None


def test_fetch_naukri_description_success() -> None:
    session = MagicMock()
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "jobDetails": {
            "description": (
                "<p>Hiring <strong>Senior Java Fullstack Engineer</strong>.</p>"
            )
        }
    }
    session.get.return_value = mock_response

    fetcher = JobSpyDescriptionFetcher(session=session)
    desc = fetcher.fetch_description(
        JobSourceName.NAUKRI,
        "https://naukri.com/job-listings-senior-java-161126020748",
    )

    assert desc is not None
    assert "Senior Java Fullstack Engineer" in desc


def test_fetch_naukri_missing_description_returns_none() -> None:
    session = MagicMock()
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"jobDetails": {}}
    session.get.return_value = mock_response

    fetcher = JobSpyDescriptionFetcher(session=session)
    desc = fetcher.fetch_description(
        JobSourceName.NAUKRI,
        "https://naukri.com/job-listings-senior-java-161126020748",
    )
    assert desc is None


def test_fetch_naukri_invalid_url_returns_none() -> None:
    fetcher = JobSpyDescriptionFetcher()
    desc = fetcher.fetch_description(
        JobSourceName.NAUKRI,
        "https://naukri.com/invalid-url-without-jobid",
    )
    assert desc is None
