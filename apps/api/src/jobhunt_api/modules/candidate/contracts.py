"""Domain models and data contracts for candidate profile."""

from pydantic import BaseModel, ConfigDict, Field


class ExperienceItem(BaseModel):
    """Single work experience entry."""

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    id: str
    title: str
    company: str
    location: str | None = None
    start_date: str
    end_date: str | None = None
    is_current: bool = False
    description: str = ""


class EducationItem(BaseModel):
    """Single education qualification entry."""

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    id: str
    institution: str
    degree: str
    field: str
    graduation_date: str
    gpa: str | None = None


class CandidateProfileUpdate(BaseModel):
    """Payload to update the candidate profile."""

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    full_name: str = ""
    headline: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    avatar_url: str = ""
    linkedin_url: str = ""
    github_url: str = ""
    portfolio_url: str = ""
    leetcode_url: str = ""
    experiences: list[ExperienceItem] = Field(default_factory=list)
    education: list[EducationItem] = Field(default_factory=list)


class CandidateProfile(CandidateProfileUpdate):
    """Stored candidate profile with audit timestamps."""

    created_at: str | None = None
    updated_at: str | None = None
