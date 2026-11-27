"""JobSpy-specific integrations; no provider-independent domain rules live here."""

from .description_fetcher import JobSpyDescriptionFetcher
from .patch_manager import (
    JobSpyPatchManager,
    PatchUpgradeResult,
    PatchUpgradeStatus,
    SourceQuarantineStatus,
)
from .pypi_check import JobSpyUpdateCheck, check_jobspy_update

__all__ = [
    "JobSpyDescriptionFetcher",
    "JobSpyPatchManager",
    "JobSpyUpdateCheck",
    "PatchUpgradeResult",
    "PatchUpgradeStatus",
    "SourceQuarantineStatus",
    "check_jobspy_update",
]
