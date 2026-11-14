"""Validate and canonicalize job-board URLs for display and fallback identity."""

from urllib.parse import SplitResult, parse_qsl, urlencode, urlsplit, urlunsplit

from ....contracts import InvalidJobPostingError, JobSourceName

_ALLOWED_HOSTS = {
    JobSourceName.LINKEDIN: {"linkedin.com", "www.linkedin.com"},
    JobSourceName.INDEED: {"indeed.com", "in.indeed.com", "www.indeed.com"},
    JobSourceName.NAUKRI: {"naukri.com", "www.naukri.com"},
}
_CANONICAL_HOSTS = {
    "www.linkedin.com": "linkedin.com",
    "www.naukri.com": "naukri.com",
}
_IDENTITY_QUERY_KEYS = {"jk", "jobid", "job_id", "vacancyid"}
_TRACKING_QUERY_PREFIXES = ("utm_", "trk", "ref", "source", "tracking")


def validate_https_url(raw_url: str, source: JobSourceName) -> str:
    """Return a syntactically safe HTTPS URL or raise InvalidJobPostingError."""

    parse_job_url(raw_url, source)
    return raw_url


def canonicalize_job_url(raw_url: str, source: JobSourceName) -> str:
    """Normalize known host aliases and tracking while preserving listing identity."""

    parsed_url = parse_job_url(raw_url, source)
    hostname = parsed_url.hostname
    assert hostname is not None  # parse_job_url enforces a hostname.
    if hostname not in _ALLOWED_HOSTS[source]:
        raise InvalidJobPostingError(source, "Unexpected job URL host.")

    canonical_host = _CANONICAL_HOSTS.get(hostname, hostname)
    canonical_path = _canonical_path(parsed_url.path)
    canonical_query = _canonical_query(parsed_url.query)
    return urlunsplit(("https", canonical_host, canonical_path, canonical_query, ""))


def parse_job_url(raw_url: str, source: JobSourceName) -> SplitResult:
    """Parse an absolute HTTPS URL without credentials or explicit ports."""

    try:
        parsed_url = urlsplit(raw_url)
        has_credentials = (
            parsed_url.username is not None or parsed_url.password is not None
        )
        has_explicit_port = parsed_url.port is not None
    except ValueError as error:
        raise InvalidJobPostingError(source, "Malformed job URL.") from error

    if parsed_url.scheme.lower() != "https" or not parsed_url.hostname:
        raise InvalidJobPostingError(source, "Job URLs must be absolute HTTPS URLs.")
    if has_credentials or has_explicit_port:
        raise InvalidJobPostingError(
            source, "Job URL must not contain credentials/ports."
        )
    return parsed_url


def _canonical_path(path: str) -> str:
    path_segments = [segment for segment in path.split("/") if segment]
    return f"/{'/'.join(path_segments)}" if path_segments else ""


def _canonical_query(query: str) -> str:
    retained_parameters = [
        (key, value)
        for key, value in parse_qsl(query, keep_blank_values=True)
        if _is_identity_or_content_parameter(key)
    ]
    return urlencode(retained_parameters)


def _is_identity_or_content_parameter(key: str) -> bool:
    normalized_key = key.lower()
    return normalized_key in _IDENTITY_QUERY_KEYS or not normalized_key.startswith(
        _TRACKING_QUERY_PREFIXES
    )
