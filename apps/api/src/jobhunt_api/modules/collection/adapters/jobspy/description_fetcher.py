"""Fetch full markdown job descriptions from supported platforms using JobSpy."""

import logging
import re
from typing import Any
from urllib.parse import urlsplit

import requests
from bs4 import BeautifulSoup
from jobspy.model import DescriptionFormat
from jobspy.naukri.constant import job_page_headers as naukri_page_headers
from jobspy.naukri.util import generate_nkparam
from jobspy.util import TLSRotating, description_fields
from markdownify import markdownify as md

from ...contracts import JobSourceName
from ...job_source import JobDescriptionFetcher

_DEFAULT_TIMEOUT_SECONDS = 15
_LINKEDIN_ID_PATTERN = re.compile(r"/jobs/view/(\d+)")
_NAUKRI_ID_PATTERN = re.compile(r"(\d+)(?:\?|$)")
_INDEED_ID_PATTERN = re.compile(r"[?&]jk=([a-zA-Z0-9]+)")

logger = logging.getLogger(__name__)


def _build_default_session() -> Any:
    try:
        return TLSRotating()
    except Exception:
        return requests.Session()


def _extract_listing_id(source: JobSourceName, job_link: str) -> str | None:
    if source is JobSourceName.LINKEDIN:
        match = _LINKEDIN_ID_PATTERN.search(job_link)
        return match.group(1) if match else None
    if source is JobSourceName.NAUKRI:
        match = _NAUKRI_ID_PATTERN.search(job_link)
        return match.group(1) if match else None
    if source is JobSourceName.INDEED:
        match = _INDEED_ID_PATTERN.search(job_link)
        return match.group(1) if match else None
    return None


class JobSpyDescriptionFetcher(JobDescriptionFetcher):
    """Retrieve full markdown job descriptions from LinkedIn, Indeed, and Naukri."""

    def __init__(
        self,
        *,
        session: Any | None = None,
        timeout_seconds: int = _DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self._session = session or _build_default_session()
        self._timeout = timeout_seconds

    def fetch_description(
        self,
        source: JobSourceName,
        job_link: str,
    ) -> str | None:
        """Fetch and return normalized markdown description or None on failure."""
        listing_id = _extract_listing_id(source, job_link)
        if not listing_id:
            return None

        try:
            if source is JobSourceName.LINKEDIN:
                return self._fetch_linkedin(listing_id)
            if source is JobSourceName.NAUKRI:
                return self._fetch_naukri(listing_id)
            if source is JobSourceName.INDEED:
                return self._fetch_indeed(listing_id)
        except Exception as exc:
            logger.warning("Failed to fetch %s description: %s", source.value, exc)
            return None
        return None

    def _fetch_linkedin(self, listing_id: str) -> str | None:
        url = f"https://www.linkedin.com/jobs/view/{listing_id}"
        response = self._session.get(url, timeout=self._timeout)
        if response.status_code != 200:
            return None

        path = urlsplit(response.url).path
        if not path.startswith("/jobs/view/"):
            return None

        soup = BeautifulSoup(response.text, "html.parser")
        div_content = soup.find("div", class_="show-more-less-html__markup")
        if not div_content:
            return None

        div_content.attrs.clear()
        html = div_content.prettify(formatter="html")
        markdown_text = md(html).strip()
        return markdown_text if len(markdown_text) > 20 else None

    def _fetch_naukri(self, listing_id: str) -> str | None:
        url = f"https://www.naukri.com/jobapi/v4/job/{listing_id}"
        headers = naukri_page_headers | {"nkparam": generate_nkparam(listing_id)}
        response = self._session.get(url, headers=headers, timeout=self._timeout)
        if response.status_code != 200:
            return None

        data = response.json()
        raw_desc = data.get("jobDetails", {}).get("description")
        if not raw_desc:
            return None

        fields = description_fields(raw_desc, DescriptionFormat.MARKDOWN)
        description = fields.get("description")
        return str(description).strip() if description else None

    def _fetch_indeed(self, listing_id: str) -> str | None:
        url = f"https://www.indeed.com/viewjob?jk={listing_id}"
        response = self._session.get(url, timeout=self._timeout)
        if response.status_code != 200:
            return None

        soup = BeautifulSoup(response.text, "html.parser")
        desc_div = soup.find("div", id="jobDescriptionText")
        if not desc_div:
            return None

        html = desc_div.prettify(formatter="html")
        markdown_text = md(html).strip()
        return markdown_text if len(markdown_text) > 20 else None
