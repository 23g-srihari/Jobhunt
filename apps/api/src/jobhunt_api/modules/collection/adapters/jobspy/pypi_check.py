"""Read-only PyPI version lookup for python-jobspy update notifications."""

import contextlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from urllib.request import Request, urlopen

from .patch_manager import get_default_version

PYPI_JOBSPY_URL = "https://pypi.org/pypi/python-jobspy/json"
_DIGIT_GROUP_RE = re.compile(r"^\d+")


@dataclass(frozen=True, slots=True)
class JobSpyUpdateCheck:
    """Result of comparing installed python-jobspy against latest PyPI."""

    installed_version: str
    latest_version: str | None
    update_available: bool
    checked: bool
    message: str


def _parse_version_tuple(version: str) -> tuple[int, ...]:
    parts: list[int] = []
    for segment in version.strip().lstrip("vV").split("."):
        match = _DIGIT_GROUP_RE.match(segment)
        if not match:
            break
        parts.append(int(match.group(0)))
    return tuple(parts)


def is_newer_version(installed: str, latest: str | None) -> bool:
    """Return True only when latest resolves strictly higher than installed."""
    if not latest or not installed or installed == "not-installed":
        return False
    installed_tuple = _parse_version_tuple(installed)
    latest_tuple = _parse_version_tuple(latest)
    if not installed_tuple or not latest_tuple:
        return False
    return latest_tuple > installed_tuple


def fetch_latest_pypi_version(timeout: float = 3.0) -> str | None:
    """Fetch latest python-jobspy version string from PyPI, failing open offline."""
    request = Request(
        PYPI_JOBSPY_URL,
        headers={"Accept": "application/json", "User-Agent": "JobHunt-Desktop"},
    )
    with contextlib.suppress(Exception):
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
        version = payload.get("info", {}).get("version")
        return str(version).strip() if isinstance(version, str) and version else None
    return None


def check_jobspy_update(
    *,
    version_provider: Callable[[], str] | None = None,
    pypi_fetcher: Callable[[], str | None] | None = None,
) -> JobSpyUpdateCheck:
    """Compare installed python-jobspy against PyPI without installing."""
    installed = (version_provider or get_default_version)()
    latest = (pypi_fetcher or fetch_latest_pypi_version)()
    if latest is None:
        return JobSpyUpdateCheck(
            installed_version=installed,
            latest_version=None,
            update_available=False,
            checked=False,
            message="Could not reach PyPI to check for python-jobspy updates.",
        )
    newer = is_newer_version(installed, latest)
    msg = (
        f"New python-jobspy v{latest} available on PyPI (installed v{installed})."
        if newer
        else f"python-jobspy v{installed} is up to date (latest v{latest})."
    )
    return JobSpyUpdateCheck(
        installed_version=installed,
        latest_version=latest,
        update_available=newer,
        checked=True,
        message=msg,
    )
