"""Multi-source collection runners, reporting, and pagination."""

from .paginated_runner import PaginatedSourceRunner
from .pagination_policy import (
    PaginationPacing,
    PaginationPolicy,
    PaginationTerminationReason,
    default_ceiling_generator,
)
from .reporting import SmokeRunReport, SmokeSourceStatus, SourceSmokeReport
from .runner import (
    SourceSmokeRunner,
    build_default_smoke_runner,
    build_role_smoke_report,
)

__all__ = [
    "PaginatedSourceRunner",
    "PaginationPacing",
    "PaginationPolicy",
    "PaginationTerminationReason",
    "SmokeRunReport",
    "SmokeSourceStatus",
    "SourceSmokeReport",
    "SourceSmokeRunner",
    "build_default_smoke_runner",
    "build_role_smoke_report",
    "default_ceiling_generator",
]
