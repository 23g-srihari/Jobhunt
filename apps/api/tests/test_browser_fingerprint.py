"""Tests for browser fingerprint generation, rotation, and headers."""

import pandas as pd

from jobhunt_api.modules.collection.adapters.jobspy.indeed.collector import (
    IndeedJobCollector,
)
from jobhunt_api.modules.collection.adapters.jobspy.linkedin.collector import (
    LinkedInJobCollector,
)
from jobhunt_api.modules.collection.adapters.jobspy.naukri.collector import (
    NaukriJobCollector,
)
from jobhunt_api.modules.collection.contracts import (
    JobSearchRequest,
    JobSourceName,
)
from jobhunt_api.modules.collection.runners.browser_headers import (
    FingerprintRotator,
    build_browser_profile,
    build_platform_headers,
)

SEARCH_REQUEST = JobSearchRequest(
    role="Backend Engineer",
    location="India",
    hours_old=24,
    results_wanted=10,
)


def test_default_profile_matches_windows_os_and_chrome_version() -> None:
    profile = build_browser_profile()

    assert "Windows NT 10.0; Win64; x64" in profile.user_agent
    assert "Chrome/131" in profile.user_agent
    assert profile.sec_ch_ua_platform == '"Windows"'
    assert profile.sec_ch_ua_mobile == "?0"
    assert '"Google Chrome";v="131"' in profile.sec_ch_ua


def test_standard_headers_contain_browser_navigation_hints() -> None:
    profile = build_browser_profile()
    headers = profile.standard_headers

    assert "text/html" in headers["accept"]
    assert "en-US" in headers["accept-language"]
    assert "gzip" in headers["accept-encoding"]
    assert headers["sec-fetch-dest"] == "document"
    assert headers["sec-fetch-mode"] == "navigate"
    assert headers["upgrade-insecure-requests"] == "1"


def test_platform_headers_customized_for_each_source() -> None:
    linkedin_headers = build_platform_headers(JobSourceName.LINKEDIN)
    assert linkedin_headers["referer"] == "https://www.linkedin.com/jobs/"
    assert linkedin_headers["sec-fetch-site"] == "same-origin"

    indeed_headers = build_platform_headers(JobSourceName.INDEED)
    assert indeed_headers["referer"] == "https://in.indeed.com/"
    assert indeed_headers["sec-fetch-site"] == "same-origin"

    naukri_headers = build_platform_headers(JobSourceName.NAUKRI)
    assert naukri_headers["referer"] == "https://www.naukri.com/"
    assert naukri_headers["appid"] == "109"
    assert naukri_headers["systemid"] == "Naukri"


def test_fingerprint_rotator_deterministic_for_same_session_key() -> None:
    rotator = FingerprintRotator()

    profile_a1 = rotator.get_profile(session_key="morning_session_1")
    profile_a2 = rotator.get_profile(session_key="morning_session_1")
    assert profile_a1 == profile_a2

    # Verify that rotator has multiple modern Chrome versions available
    assert len(rotator.available_profiles) >= 3


def test_collectors_forward_user_agent_to_jobspy() -> None:
    custom_ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0"
    captured_kwargs: list[dict[str, object]] = []

    def fake_jobspy(**kwargs: object) -> pd.DataFrame:
        captured_kwargs.append(kwargs)
        return pd.DataFrame()

    collectors = (
        LinkedInJobCollector(jobspy_client=fake_jobspy, user_agent=custom_ua),
        IndeedJobCollector(jobspy_client=fake_jobspy, user_agent=custom_ua),
        NaukriJobCollector(jobspy_client=fake_jobspy, user_agent=custom_ua),
    )

    for collector in collectors:
        collector.collect_jobs(SEARCH_REQUEST)

    assert len(captured_kwargs) == 3
    for call in captured_kwargs:
        assert call.get("user_agent") == custom_ua
