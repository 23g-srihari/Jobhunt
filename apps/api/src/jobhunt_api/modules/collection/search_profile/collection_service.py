"""Run a search profile across all three sources and return deduplicated jobs."""

from collections.abc import Sequence
from dataclasses import dataclass

from ..contracts import DiscoveredJobPosting
from ..contracts.search_profile import SearchProfile
from ..deduplication.service import deduplicate_job_batch
from ..job_source import JobSource
from ..smoke.runner import SourceSmokeRunner
from .expander import expand_profile_to_requests


@dataclass(frozen=True)
class SourceRunSummary:
    """Diagnostic summary for one keyword-group/source combination."""

    keyword_group: str
    source: str
    status: str
    found: int
    elapsed_seconds: float
    errors: tuple[str, ...]


@dataclass(frozen=True)
class ProfileCollectionResult:
    """All jobs found for a profile, with per-source and per-keyword diagnostics."""

    jobs: tuple[DiscoveredJobPosting, ...]
    total_raw: int
    duplicate_count: int
    source_summaries: tuple[SourceRunSummary, ...]

    def __repr__(self) -> str:
        return (
            f"ProfileCollectionResult("
            f"jobs={len(self.jobs)}, "
            f"raw={self.total_raw}, "
            f"duplicates={self.duplicate_count})"
        )


class ProfileCollectionService:
    """Orchestrate job collection for one search profile across all sources."""

    def __init__(self, collectors: Sequence[JobSource]) -> None:
        self._runner = SourceSmokeRunner(collectors=collectors)

    def collect(
        self,
        profile: SearchProfile,
        *,
        hours_old: int,
        results_wanted: int = 20,
        fetch_descriptions: bool = False,
    ) -> ProfileCollectionResult:
        """Run every keyword group against every source and deduplicate results."""

        requests = expand_profile_to_requests(
            profile,
            hours_old=hours_old,
            results_wanted=results_wanted,
            fetch_descriptions=fetch_descriptions,
        )

        all_raw_jobs: list[DiscoveredJobPosting] = []
        source_summaries: list[SourceRunSummary] = []

        for request in requests:
            smoke_report = self._runner.run(request)
            for source_report in smoke_report.source_reports:
                all_raw_jobs.extend(source_report.jobs)
                source_summaries.append(
                    SourceRunSummary(
                        keyword_group=request.role,
                        source=source_report.source.value,
                        status=source_report.status.value,
                        found=source_report.result_count,
                        elapsed_seconds=source_report.elapsed_seconds,
                        errors=tuple(e.message for e in source_report.errors),
                    )
                )

        dedup_result = deduplicate_job_batch(all_raw_jobs)
        # Conflicts: same URL seen twice with different content — keep first version
        conflict_jobs = tuple(
            v.conflicting_versions[0].job for v in dedup_result.conflicts
        )
        final_jobs = tuple(v.job for v in dedup_result.unique_jobs) + conflict_jobs

        return ProfileCollectionResult(
            jobs=final_jobs,
            total_raw=len(all_raw_jobs),
            duplicate_count=dedup_result.duplicate_count,
            source_summaries=tuple(source_summaries),
        )
