"""User-defined job search profiles with keyword and location preferences."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID, uuid4

from pydantic import Field, field_validator

from .base import CollectionContract, RequiredText

ProfileId = Annotated[UUID, Field(description="Unique profile identifier")]


class SearchKeywords(CollectionContract):
    """One or more comma-separated keywords treated as AND terms for a single search."""

    keywords: RequiredText = Field(
        description="Comma-separated keywords: 'Python, Backend' finds jobs with both."
    )

    @field_validator("keywords")
    @classmethod
    def normalize_keywords(cls, value: str) -> str:
        """Preserve user intent: trim each term, keep commas as separators."""

        normalized = ", ".join(
            term.strip() for term in value.split(",") if term.strip()
        )
        if not normalized:
            raise ValueError("keywords must contain at least one non-empty term.")
        return normalized


class SearchProfile(CollectionContract):
    """User-defined search preferences for job discovery."""

    profile_id: ProfileId = Field(default_factory=uuid4)
    name: RequiredText = Field(description="User-friendly profile name")
    keywords_list: tuple[SearchKeywords, ...] = Field(
        min_length=1,
        description="Each entry is a comma-separated AND-group of keywords.",
    )
    location: RequiredText = Field(description="Job location preference")
    country_code: str = Field(default="india", description="Job market country")
    active: bool = Field(default=True, description="Whether to use this profile")
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @field_validator("country_code")
    @classmethod
    def normalize_country_code(cls, value: str) -> str:
        """Normalize country code: strip whitespace and lowercase."""

        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("updated_at")
    @classmethod
    def updated_at_must_be_utc(cls, value: datetime) -> datetime:
        """Normalize timezone to UTC."""

        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("updated_at must include a timezone.")
        return value.astimezone(UTC)

    @field_validator("created_at")
    @classmethod
    def created_at_must_be_utc(cls, value: datetime) -> datetime:
        """Normalize timezone to UTC."""

        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("created_at must include a timezone.")
        return value.astimezone(UTC)


class SearchProfileResponse(CollectionContract):
    """Standardized response for search profile operations."""

    profile_id: ProfileId
    name: str
    keywords_list: tuple[SearchKeywords, ...]
    location: str
    country_code: str
    active: bool
    created_at: datetime
    updated_at: datetime
