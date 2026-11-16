"""JobSpy-specific integrations; no provider-independent domain rules live here."""

from .description_fetcher import JobSpyDescriptionFetcher
from .patch_manager import (
    JobSpyPatchManager,
    PatchUpgradeResult,
    PatchUpgradeStatus,
    SourceQuarantineStatus,
)

__all__ = [
    "JobSpyDescriptionFetcher",
    "JobSpyPatchManager",
    "PatchUpgradeResult",
    "PatchUpgradeStatus",
    "SourceQuarantineStatus",
]
