"""Candidate profile persistence module."""

from .contracts import (
    CandidateProfile,
    CandidateProfileUpdate,
    EducationItem,
    ExperienceItem,
)
from .service import CandidateProfileService

__all__ = [
    "CandidateProfile",
    "CandidateProfileService",
    "CandidateProfileUpdate",
    "EducationItem",
    "ExperienceItem",
]
