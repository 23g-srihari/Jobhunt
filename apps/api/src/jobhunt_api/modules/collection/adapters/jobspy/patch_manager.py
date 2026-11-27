"""Manage JobSpy package lifecycle, upgrades, and source quarantine health."""

import importlib.metadata
import subprocess
import sys
from collections.abc import Callable, Sequence
from enum import StrEnum

from pydantic import BaseModel

from ...contracts import JobSearchRequest, JobSourceName
from ...job_source import JobSource
from ...planning.state import CollectionStateStore, clear_source_quarantine
from .indeed.collector import IndeedJobCollector
from .linkedin.collector import LinkedInJobCollector
from .naukri.collector import NaukriJobCollector


class PatchUpgradeStatus(StrEnum):
    """Possible outcomes of an upgrade and verification cycle."""

    NO_PATCH_AVAILABLE = "NO_PATCH_AVAILABLE"
    PATCH_VERIFIED = "PATCH_VERIFIED"
    PATCH_PROBE_FAILED = "PATCH_PROBE_FAILED"
    UPGRADE_FAILED = "UPGRADE_FAILED"


class SourceQuarantineStatus(BaseModel):
    """Health and quarantine posture of one candidate job source."""

    source: JobSourceName
    is_quarantined: bool
    reason: str | None = None
    failures: int = 0


class PatchUpgradeResult(BaseModel):
    """The outcome of a JobSpy package update and probe check."""

    status: PatchUpgradeStatus
    previous_version: str
    current_version: str
    source: JobSourceName | None = None
    quarantine_cleared: bool = False
    units_unquarantined: int = 0
    message: str


def get_default_version() -> str:
    """Return the installed version of python-jobspy or not-installed."""
    try:
        return importlib.metadata.version("python-jobspy")
    except importlib.metadata.PackageNotFoundError:
        return "not-installed"


def run_default_pip_upgrade() -> tuple[bool, str]:
    """Execute python -m pip install --upgrade python-jobspy when unfrozen."""
    if getattr(sys, "frozen", False):
        return True, "Packaged build uses bundled python-jobspy."
    try:
        process = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--upgrade", "python-jobspy"],
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
        if process.returncode == 0:
            return True, process.stdout.strip()
        return False, process.stderr.strip() or process.stdout.strip()
    except Exception as exc:
        return False, str(exc)


def default_probe_runner(
    source: JobSourceName,
    collectors: Sequence[JobSource] | None = None,
) -> tuple[bool, str]:
    """Run a single-query verification probe against one job source."""
    from ...runners.reporting import SmokeSourceStatus
    from ...runners.runner import SourceSmokeRunner

    active_collectors = collectors or (
        LinkedInJobCollector(),
        IndeedJobCollector(),
        NaukriJobCollector(),
    )
    runner = SourceSmokeRunner(collectors=active_collectors)
    search_request = JobSearchRequest(
        role="Software Engineer",
        location="India",
        hours_old=24,
        results_wanted=1,
        country_code="IN",
    )
    report = runner.run_requests({source: search_request})
    for source_report in report.source_reports:
        if source_report.source == source:
            if source_report.status is SmokeSourceStatus.FAILED:
                errors = "; ".join(error.message for error in source_report.errors)
                return False, errors or "Probe returned failed status."
            return True, f"Probe succeeded ({source_report.result_count} jobs found)."
    return False, f"No report returned for source {source.value}."


class JobSpyPatchManager:
    """Check, upgrade, and verify JobSpy patches to resolve parser breaks."""

    def __init__(
        self,
        state_store: CollectionStateStore,
        collectors: Sequence[JobSource] | None = None,
        version_provider: Callable[[], str] | None = None,
        upgrader: Callable[[], tuple[bool, str]] | None = None,
        probe_runner: Callable[[JobSourceName], tuple[bool, str]] | None = None,
    ) -> None:
        """Compose the state store, collectors, and external tool runners."""
        self._state_store = state_store
        self._collectors = collectors
        self._version_provider = version_provider or get_default_version
        self._upgrader = upgrader or run_default_pip_upgrade
        self._probe_runner = probe_runner or (
            lambda source: default_probe_runner(source, self._collectors)
        )

    def get_installed_version(self) -> str:
        """Return the installed version string for python-jobspy."""
        return self._version_provider()

    def get_sources_status(self) -> tuple[SourceQuarantineStatus, ...]:
        """Aggregate quarantine and failure information across all units."""
        statuses: list[SourceQuarantineStatus] = []
        all_states = self._state_store.list_states()
        for source in JobSourceName:
            max_failures = 0
            quarantine_reason: str | None = None
            for state in all_states:
                failures = state.source_failures.get(source, 0)
                if failures > max_failures:
                    max_failures = failures
                if source in state.quarantined_sources:
                    quarantine_reason = state.quarantined_sources[source]
            statuses.append(
                SourceQuarantineStatus(
                    source=source,
                    is_quarantined=quarantine_reason is not None,
                    reason=quarantine_reason,
                    failures=max_failures,
                )
            )
        return tuple(statuses)

    def clear_quarantine_for_source(self, source: JobSourceName) -> int:
        """Clear quarantine and reset failures for one source across all units."""
        cleared_count = 0
        for state in self._state_store.list_states():
            if (
                source in state.quarantined_sources
                or state.source_failures.get(source, 0) > 0
            ):
                updated = clear_source_quarantine(state, source=source)
                self._state_store.save_state(updated)
                cleared_count += 1
        return cleared_count

    def upgrade_and_verify(
        self,
        source: JobSourceName | None = None,
        *,
        force_probe: bool = False,
    ) -> PatchUpgradeResult:
        """Upgrade python-jobspy, compare versions, and verify with a probe."""
        previous_version = self.get_installed_version()
        upgrade_ok, upgrade_output = self._upgrader()
        if not upgrade_ok:
            return PatchUpgradeResult(
                status=PatchUpgradeStatus.UPGRADE_FAILED,
                previous_version=previous_version,
                current_version=previous_version,
                source=source,
                quarantine_cleared=False,
                units_unquarantined=0,
                message=f"Upgrade failed: {upgrade_output}",
            )

        current_version = self.get_installed_version()
        if not force_probe and current_version == previous_version:
            return PatchUpgradeResult(
                status=PatchUpgradeStatus.NO_PATCH_AVAILABLE,
                previous_version=previous_version,
                current_version=current_version,
                source=source,
                quarantine_cleared=False,
                units_unquarantined=0,
                message=(
                    f"No patch available. python-jobspy is already up-to-date "
                    f"at v{current_version}."
                ),
            )

        return self._verify_and_resolve(
            source=source,
            previous_version=previous_version,
            current_version=current_version,
        )

    def _verify_and_resolve(
        self,
        *,
        source: JobSourceName | None,
        previous_version: str,
        current_version: str,
    ) -> PatchUpgradeResult:
        """Run the probe on the target source and un-quarantine on success."""
        target_sources = (
            (source,) if source is not None else self._get_quarantined_source_names()
        )
        if not target_sources:
            return PatchUpgradeResult(
                status=PatchUpgradeStatus.PATCH_VERIFIED,
                previous_version=previous_version,
                current_version=current_version,
                source=source,
                quarantine_cleared=False,
                units_unquarantined=0,
                message=(
                    f"Updated python-jobspy to v{current_version}. "
                    "No sources were quarantined."
                ),
            )

        probe_failures: list[str] = []
        total_cleared = 0
        for target in target_sources:
            probe_ok, probe_message = self._probe_runner(target)
            if probe_ok:
                total_cleared += self.clear_quarantine_for_source(target)
            else:
                probe_failures.append(f"{target.value}: {probe_message}")

        if probe_failures:
            return PatchUpgradeResult(
                status=PatchUpgradeStatus.PATCH_PROBE_FAILED,
                previous_version=previous_version,
                current_version=current_version,
                source=source,
                quarantine_cleared=total_cleared > 0,
                units_unquarantined=total_cleared,
                message=(
                    f"Updated to v{current_version}, but probe failed: "
                    + "; ".join(probe_failures)
                ),
            )

        return PatchUpgradeResult(
            status=PatchUpgradeStatus.PATCH_VERIFIED,
            previous_version=previous_version,
            current_version=current_version,
            source=source,
            quarantine_cleared=True,
            units_unquarantined=total_cleared,
            message=(
                f"Successfully updated python-jobspy from v{previous_version} "
                f"to v{current_version}. Verification probe passed!"
            ),
        )

    def _get_quarantined_source_names(self) -> tuple[JobSourceName, ...]:
        """Return the unique set of sources currently in quarantine."""
        quarantined: set[JobSourceName] = set()
        for state in self._state_store.list_states():
            quarantined.update(state.quarantined_sources.keys())
        return tuple(sorted(quarantined, key=lambda item: item.value))
