"""Result of one source request, including partial success diagnostics."""

from enum import StrEnum

from .base import CollectionContract, RequiredText
from .job_posting import DiscoveredJobPosting


class CollectionErrorCategory(StrEnum):
    """Stable categories for orchestration and observability decisions."""

    RATE_LIMITED = "rate_limited"
    BLOCKED = "blocked"
    PROVIDER_ERROR = "provider_error"
    INVALID_RESPONSE = "invalid_response"
    ADAPTER_ERROR = "adapter_error"


class CollectionError(CollectionContract):
    """A sanitized failure; valid sibling jobs may still be present in the result."""

    category: CollectionErrorCategory
    message: RequiredText
    source_listing_id: RequiredText | None = None
    retryable: bool = False


class CollectionWarning(CollectionContract):
    """A sanitized non-fatal condition that does not make a result incomplete."""

    message: RequiredText


class JobCollectionResult(CollectionContract):
    """Keep valid partial jobs while making every incomplete collection visible."""

    jobs: tuple[DiscoveredJobPosting, ...] = ()
    errors: tuple[CollectionError, ...] = ()
    warnings: tuple[CollectionWarning, ...] = ()

    @property
    def is_complete(self) -> bool:
        """Return true only when no provider/record/adapter error was reported."""
        return not self.errors

    @property
    def is_throttled(self) -> bool:
        """Return true if any reported error was due to rate-limiting."""
        return any(
            error.category is CollectionErrorCategory.RATE_LIMITED
            for error in self.errors
        )
