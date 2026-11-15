"""JobSpy-specific integrations; no provider-independent domain rules live here."""

from .patch_manager import (
    JobSpyPatchManager,
    PatchUpgradeResult,
    PatchUpgradeStatus,
    SourceQuarantineStatus,
)

__all__ = [
    "JobSpyPatchManager",
    "PatchUpgradeResult",
    "PatchUpgradeStatus",
    "SourceQuarantineStatus",
]
