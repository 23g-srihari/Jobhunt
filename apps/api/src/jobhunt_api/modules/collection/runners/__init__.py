"""Multi-source collection runners, reporting, and pagination."""

from .browser_headers import (
    BrowserFingerprintProfile,
    FingerprintRotator,
    build_browser_profile,
    build_platform_headers,
)
from .description_enricher import (
    EnricherPacing,
    EnrichmentRunReport,
    JobDescriptionEnricher,
    default_enricher_jitter,
)
from .paginated_runner import PaginatedSourceRunner
from .pagination_policy import (
    PaginationPacing,
    PaginationPolicy,
    PaginationTerminationReason,
    create_stealth_pagination_policy,
    default_ceiling_generator,
)
from .reporting import SmokeRunReport, SmokeSourceStatus, SourceSmokeReport
from .runner import (
    SourceSmokeRunner,
    build_default_smoke_runner,
    build_role_smoke_report,
)

__all__ = [
    "BrowserFingerprintProfile",
    "EnricherPacing",
    "EnrichmentRunReport",
    "FingerprintRotator",
    "JobDescriptionEnricher",
    "PaginatedSourceRunner",
    "PaginationPacing",
    "PaginationPolicy",
    "PaginationTerminationReason",
    "SmokeRunReport",
    "SmokeSourceStatus",
    "SourceSmokeReport",
    "SourceSmokeRunner",
    "build_browser_profile",
    "build_default_smoke_runner",
    "build_platform_headers",
    "build_role_smoke_report",
    "create_stealth_pagination_policy",
    "default_ceiling_generator",
    "default_enricher_jitter",
]
