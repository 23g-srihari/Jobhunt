"""Public provider-independent collection contracts."""

from .collection_result import (
    CollectionError,
    CollectionErrorCategory,
    CollectionWarning,
    JobCollectionResult,
)
from .errors import InvalidJobPostingError
from .job_posting import DiscoveredJobPosting, build_job_identifier
from .job_search import CollectionSettings, JobSearchRequest
from .search_profile import (
    ProfileId,
    SearchKeywords,
    SearchProfile,
    SearchProfileResponse,
    SearchProfileUpdate,
)
from .sources import JobSourceName

__all__ = [
    "CollectionError",
    "CollectionErrorCategory",
    "CollectionSettings",
    "CollectionWarning",
    "DiscoveredJobPosting",
    "InvalidJobPostingError",
    "JobCollectionResult",
    "JobSearchRequest",
    "JobSourceName",
    "ProfileId",
    "SearchKeywords",
    "SearchProfile",
    "SearchProfileResponse",
    "SearchProfileUpdate",
    "build_job_identifier",
]
