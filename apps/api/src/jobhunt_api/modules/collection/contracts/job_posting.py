"""Normalized, source-owned job-posting data."""

import hashlib
from datetime import UTC, date, datetime
from typing import Annotated

from pydantic import Field, HttpUrl, field_validator

from .base import CollectionContract, RequiredText
from .sources import JobSourceName

JobIdentifier = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*:[^\s]+$")]

_URL_HASH_LENGTH = 64


def build_job_identifier(source: JobSourceName, canonical_job_url: str) -> str:
    """Derive a stable source-qualified ID from the canonical posting URL."""

    url_digest = hashlib.sha256(canonical_job_url.encode("utf-8")).hexdigest()
    return f"{source.value}:{url_digest[:_URL_HASH_LENGTH]}"


class DiscoveredJobPosting(CollectionContract):
    """A valid discovered posting before persistence, AI analysis, or user filtering."""

    job_id: JobIdentifier
    source: JobSourceName
    company: RequiredText | None = None
    role: RequiredText
    location: RequiredText | None = None
    job_link: HttpUrl
    direct_job_link: HttpUrl | None = None
    date_posted: date | None = None
    description: str | None = None
    is_remote: bool | None = None
    collected_at: datetime

    @field_validator("collected_at", mode="before")
    @classmethod
    def normalize_collection_time_to_utc(cls, value: object) -> object:
        """Normalize collection timestamp to UTC before the model becomes immutable."""

        if not isinstance(value, datetime):
            return value
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("collected_at must include a timezone.")
        return value.astimezone(UTC)
