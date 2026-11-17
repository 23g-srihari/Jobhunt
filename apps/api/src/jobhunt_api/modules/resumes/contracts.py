"""Domain contracts and models for user markdown resumes."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

ResumeSlot = Annotated[int, Field(ge=1, le=4, description="Resume slot number (1-4)")]


class ResumeUploadRequest(BaseModel):
    """Payload to create or overwrite a markdown resume in a slot."""

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    custom_name: str = Field(
        min_length=1,
        max_length=100,
        description="User-defined label (e.g. Senior Java Fullstack)",
    )
    years_of_experience: float = Field(
        ge=0.0,
        le=50.0,
        description="Mandatory years of experience for this profile (0.0 - 50.0)",
    )
    raw_markdown: str = Field(
        min_length=10,
        description="Raw markdown resume content",
    )

    @field_validator("custom_name")
    @classmethod
    def validate_name_not_blank(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("custom_name cannot be blank.")
        return trimmed

    @field_validator("raw_markdown")
    @classmethod
    def validate_content_not_blank(cls, value: str) -> str:
        trimmed = value.strip()
        if len(trimmed) < 10:
            raise ValueError(
                "raw_markdown must contain at least 10 non-whitespace characters."
            )
        return trimmed


class ResumeSummary(BaseModel):
    """View model for a stored resume in a slot."""

    model_config = ConfigDict(frozen=True)

    slot: int
    custom_name: str
    years_of_experience: float
    file_name: str
    char_count: int
    created_at: str
    updated_at: str


class ResumeDetail(ResumeSummary):
    """Detailed view including full raw markdown content."""

    raw_markdown: str


class ResumeListResponse(BaseModel):
    """Response containing all configured resumes and slot availability."""

    model_config = ConfigDict(frozen=True)

    total_resumes: int
    max_slots: int = 4
    can_start_collection: bool
    resumes: list[ResumeSummary]
