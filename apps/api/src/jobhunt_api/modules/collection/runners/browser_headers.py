"""Authentic modern Chrome-on-Windows browser header and fingerprint generator."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from ..contracts import JobSourceName

_DEFAULT_WINDOWS_PLATFORM: Final[str] = "Windows NT 10.0; Win64; x64"

_MODERN_CHROME_VERSIONS: Final[tuple[tuple[str, str, str], ...]] = (
    ("131.0.6778.86", "131", "24"),
    ("130.0.6723.116", "130", "24"),
    ("129.0.6668.100", "129", "8"),
)

_ACCEPT_HEADER: Final[str] = (
    "text/html,application/xhtml+xml,application/xml;q=0.9,"
    "image/avif,image/webp,image/apng,*/*;q=0.8,"
    "application/signed-exchange;v=b3;q=0.7"
)

ChoiceFn = Callable[
    [tuple["BrowserFingerprintProfile", ...]],
    "BrowserFingerprintProfile",
]


@dataclass(frozen=True, slots=True)
class BrowserFingerprintProfile:
    """An authentic, internally consistent browser identity."""

    chrome_version: str
    major_version: str
    user_agent: str
    sec_ch_ua: str
    sec_ch_ua_platform: str
    sec_ch_ua_mobile: str
    standard_headers: dict[str, str]


def build_browser_profile(
    *,
    version_tuple: tuple[str, str, str] = _MODERN_CHROME_VERSIONS[0],
    platform: str = _DEFAULT_WINDOWS_PLATFORM,
) -> BrowserFingerprintProfile:
    """Construct an authentic Chrome-on-Windows fingerprint profile."""
    full_ver, major_ver, brand_ver = version_tuple
    ua = (
        f"Mozilla/5.0 ({platform}) AppleWebKit/537.36 "
        f"(KHTML, like Gecko) Chrome/{full_ver} Safari/537.36"
    )
    sec_ch_ua = (
        f'"Chromium";v="{major_ver}", '
        f'"Google Chrome";v="{major_ver}", '
        f'"Not?A_Brand";v="{brand_ver}"'
    )

    headers: dict[str, str] = {
        "user-agent": ua,
        "accept": _ACCEPT_HEADER,
        "accept-language": "en-US,en;q=0.9",
        "accept-encoding": "gzip, deflate, br, zstd",
        "sec-ch-ua": sec_ch_ua,
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Windows"',
        "sec-fetch-dest": "document",
        "sec-fetch-mode": "navigate",
        "sec-fetch-site": "none",
        "sec-fetch-user": "?1",
        "upgrade-insecure-requests": "1",
    }

    return BrowserFingerprintProfile(
        chrome_version=full_ver,
        major_version=major_ver,
        user_agent=ua,
        sec_ch_ua=sec_ch_ua,
        sec_ch_ua_platform='"Windows"',
        sec_ch_ua_mobile="?0",
        standard_headers=headers,
    )


class FingerprintRotator:
    """Manage session-consistent and randomized browser fingerprint rotation."""

    def __init__(
        self,
        *,
        profiles: tuple[BrowserFingerprintProfile, ...] | None = None,
        choice_fn: ChoiceFn | None = None,
    ) -> None:
        self._profiles = profiles or tuple(
            build_browser_profile(version_tuple=v) for v in _MODERN_CHROME_VERSIONS
        )
        self._choice_fn = choice_fn

    @property
    def available_profiles(self) -> tuple[BrowserFingerprintProfile, ...]:
        return self._profiles

    def get_profile(self, session_key: str | None = None) -> BrowserFingerprintProfile:
        """Return a deterministic profile for session_key, or rotate cleanly."""
        if session_key is not None:
            key_hash = hash(session_key)
            index = abs(key_hash) % len(self._profiles)
            return self._profiles[index]

        if self._choice_fn is not None:
            return self._choice_fn(self._profiles)
        return self._profiles[0]


def build_platform_headers(
    source: JobSourceName,
    profile: BrowserFingerprintProfile | None = None,
) -> dict[str, str]:
    """Assemble headers customized for the target job board platform."""
    selected_profile = profile or build_browser_profile()
    platform_headers = dict(selected_profile.standard_headers)

    if source == JobSourceName.LINKEDIN:
        platform_headers["referer"] = "https://www.linkedin.com/jobs/"
        platform_headers["sec-fetch-site"] = "same-origin"
    elif source == JobSourceName.INDEED:
        platform_headers["referer"] = "https://in.indeed.com/"
        platform_headers["sec-fetch-site"] = "same-origin"
    elif source == JobSourceName.NAUKRI:
        platform_headers["referer"] = "https://www.naukri.com/"
        platform_headers["appid"] = "109"
        platform_headers["systemid"] = "Naukri"

    return platform_headers
