"""Demonstrate Step 5: Transient 429 Throttle Isolation, Lookback Debt & Auto-Recovery."""

import shutil
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from jobhunt_api.modules.collection.contracts import (
    CollectionError,
    CollectionErrorCategory,
    DiscoveredJobPosting,
    JobCollectionResult,
    JobSearchRequest,
    JobSourceName,
    SearchKeywords,
    SearchProfile,
    build_job_identifier,
)
from jobhunt_api.modules.collection.job_source import JobSource
from jobhunt_api.modules.collection.planning import (
    CollectionMode,
    CollectionPlanner,
    JsonFileCollectionStateStore,
    PlannedCollectionService,
    SearchUnit,
)
from jobhunt_api.modules.collection.runners import (
    PaginatedSourceRunner,
    PaginationPolicy,
    PaginationTerminationReason,
)
from pydantic import HttpUrl

BASE_TIME = datetime(2026, 11, 15, 9, 0, tzinfo=UTC)


def make_dummy_job(url_id: str, source: JobSourceName) -> DiscoveredJobPosting:
    url = f"https://example.com/jobs/{url_id}"
    return DiscoveredJobPosting(
        job_id=build_job_identifier(source, url),
        job_link=HttpUrl(url),
        role="Backend Engineer",
        company="Tech Corp",
        location="Bengaluru",
        source=source,
        collected_at=BASE_TIME,
    )


class StubSource(JobSource):
    def __init__(
        self,
        source_name: JobSourceName,
        result: JobCollectionResult | None = None,
    ) -> None:
        self._source_name = source_name
        self._result = result or JobCollectionResult()

    @property
    def source_name(self) -> JobSourceName:
        return self._source_name

    def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
        return self._result


def main() -> None:
    print("=" * 80)
    print(" STEP 5: TRANSIENT 429 THROTTLE ISOLATION & LOOKBACK DEBT RECOVERY")
    print("=" * 80)

    temp_dir = Path(tempfile.mkdtemp(prefix="jobhunt_step5_"))
    try:
        # ---------------------------------------------------------------------
        # Invariant 1: Distinction between 429 Throttle and Structural Code Breaks
        # ---------------------------------------------------------------------
        print("\n--- 1. Error Classification (RATE_LIMITED vs. PROVIDER_ERROR) ---")
        throttle_err = CollectionError(
            category=CollectionErrorCategory.RATE_LIMITED,
            message="Indeed HTTP 429 Too Many Requests (Transient cooldown)",
            retryable=True,
        )
        parser_err = CollectionError(
            category=CollectionErrorCategory.PROVIDER_ERROR,
            message="Indeed DOM changed (Selector broken)",
            retryable=False,
        )

        throttle_res = JobCollectionResult(errors=(throttle_err,))
        parser_res = JobCollectionResult(errors=(parser_err,))

        assert throttle_res.is_throttled, "RATE_LIMITED must flag is_throttled=True"
        assert not parser_res.is_throttled, "PROVIDER_ERROR must NOT flag is_throttled"
        print(f"  Throttle Error:   category={throttle_err.category} (is_throttled={throttle_res.is_throttled})")
        print(f"  Code Break Error: category={parser_err.category} (is_throttled={parser_res.is_throttled})")
        print("  [CHECK 1] Transient 429 correctly classified separate from parser breaks -> PASS")

        # ---------------------------------------------------------------------
        # Invariant 2: Transient 429 Throttling Immunity from Quarantine
        # ---------------------------------------------------------------------
        print("\n--- 2. Quarantine Immunity (4 Consecutive 429s Never Triggers Quarantine) ---")
        store_q = JsonFileCollectionStateStore(temp_dir / "state_q.json")
        profile = SearchProfile(
            name="Python Backend",
            keywords_list=(SearchKeywords(keywords="Python Backend"),),
            location="Bengaluru",
            country_code="india",
        )
        unit = SearchUnit.from_keywords(
            SearchKeywords(keywords="Python Backend"),
            location="Bengaluru",
            country_code="india",
        )

        throttled_indeed = StubSource(JobSourceName.INDEED, throttle_res)
        good_linkedin = StubSource(
            JobSourceName.LINKEDIN,
            JobCollectionResult(jobs=(make_dummy_job("li-1", JobSourceName.LINKEDIN),)),
        )

        for step in range(4):
            cycle_time = BASE_TIME + timedelta(hours=3 * step)
            service = PlannedCollectionService(
                collectors=[good_linkedin, throttled_indeed],
                state_store=store_q,
                clock=lambda t=cycle_time: t,
            )
            planner = CollectionPlanner(store_q, clock=lambda t=cycle_time: t)
            service.execute(planner.plan([profile]))

        state = store_q.get_state(unit.unit_id)
        assert state is not None
        assert not state.is_source_quarantined(JobSourceName.INDEED), "429 must NEVER quarantine a source"
        assert state.source_failures.get(JobSourceName.INDEED, 0) == 0, "429 must NOT increment failure counter"
        print(f"  Indeed consecutive failures: {state.source_failures.get(JobSourceName.INDEED, 0)} (Quarantined: {state.is_source_quarantined(JobSourceName.INDEED)})")
        print("  [CHECK 2] 4 Consecutive 429 Throttles Safely Ignored by Quarantine Counter -> PASS")

        # ---------------------------------------------------------------------
        # Invariant 3: Sibling Isolation (Indeed 429 does not affect LinkedIn)
        # ---------------------------------------------------------------------
        print("\n--- 3. Sibling Source Isolation ---")
        store_rec = JsonFileCollectionStateStore(temp_dir / "state_rec.json")
        good_indeed = StubSource(
            JobSourceName.INDEED,
            JobCollectionResult(jobs=(make_dummy_job("in-1", JobSourceName.INDEED),)),
        )

        # Baseline Cycle 0: Both succeed at BASE_TIME
        service_c0 = PlannedCollectionService(
            collectors=[good_linkedin, good_indeed],
            state_store=store_rec,
            clock=lambda: BASE_TIME,
        )
        service_c0.execute(CollectionPlanner(store_rec, clock=lambda: BASE_TIME).plan([profile]))

        # Cycle 1 (3 hours later): LinkedIn succeeds, Indeed encounters HTTP 429
        t_c1 = BASE_TIME + timedelta(hours=3)
        service_c1 = PlannedCollectionService(
            collectors=[good_linkedin, throttled_indeed],
            state_store=store_rec,
            clock=lambda: t_c1,
        )
        res_c1 = service_c1.execute(CollectionPlanner(store_rec, clock=lambda: t_c1).plan([profile]))
        outcome = res_c1.unit_outcomes[0]

        assert outcome.completed_sources == frozenset({JobSourceName.LINKEDIN})
        assert outcome.throttled_sources == frozenset({JobSourceName.INDEED})
        assert len(res_c1.jobs) == 1
        print(f"  Completed Sources: {[s.value for s in outcome.completed_sources]}")
        print(f"  Throttled Sources: {[s.value for s in outcome.throttled_sources]}")
        print(f"  Saved Jobs:        {len(res_c1.jobs)} (LinkedIn unaffected by Indeed 429)")
        print("  [CHECK 3] Sibling Isolation Confirmed: LinkedIn Saved 100% Organically -> PASS")

        # ---------------------------------------------------------------------
        # Invariant 4: Watermark Preservation & Lookback Debt Auto-Expansion
        # ---------------------------------------------------------------------
        print("\n--- 4. Watermark Preservation & Lookback Debt Recovery ---")
        state_c1 = store_rec.get_state(unit.unit_id)
        assert state_c1 is not None
        print(f"  LinkedIn Last Success Watermark: {state_c1.last_success_by_source.get(JobSourceName.LINKEDIN)}")
        print(f"  Indeed Last Success Watermark:   {state_c1.last_success_by_source.get(JobSourceName.INDEED)} (Preserved from prior run)")

        t_c2 = BASE_TIME + timedelta(hours=6)
        plan_c2 = CollectionPlanner(store_rec, clock=lambda: t_c2).plan([profile])
        planned_unit = plan_c2.units[0]

        li_hours = planned_unit.hours_old_by_source[JobSourceName.LINKEDIN]
        in_hours = planned_unit.hours_old_by_source[JobSourceName.INDEED]
        print(f"  Next Cycle Planned Hours (LinkedIn): {li_hours}h (Standard 3h window + buffer)")
        print(f"  Next Cycle Planned Hours (Indeed):   {in_hours}h (Expanded 6h window + buffer = Lookback Debt recovered!)")

        assert in_hours > li_hours, "Indeed lookback window must expand to recover missed interval"
        assert in_hours - li_hours == 3, "Lookback debt must exactly equal the 3-hour missed interval"

        # Auto-recovery: Cycle 2 runs with both operational again
        service_c2 = PlannedCollectionService(
            collectors=[good_linkedin, good_indeed],
            state_store=store_rec,
            clock=lambda: t_c2,
        )
        res_c2 = service_c2.execute(plan_c2)
        assert res_c2.unit_outcomes[0].completed_sources == frozenset({JobSourceName.LINKEDIN, JobSourceName.INDEED})
        state_c2 = store_rec.get_state(unit.unit_id)
        assert state_c2 is not None
        assert state_c2.last_success_by_source[JobSourceName.INDEED] == t_c2
        print(f"  Cycle 2 Auto-Recovery: Indeed Watermark Advanced to {state_c2.last_success_by_source[JobSourceName.INDEED]}")
        print("  [CHECK 4] Lookback Debt Automatically Recovered: Indeed Hours Expanded -> PASS")

        # ---------------------------------------------------------------------
        # Invariant 5: Paginator Immediate Throttle Backoff & Job Preservation
        # ---------------------------------------------------------------------
        print("\n--- 5. Paginator Immediate Throttle Backoff & Partial Job Preservation ---")
        class MockPagingSource(JobSource):
            def __init__(self) -> None:
                self.calls = 0

            @property
            def source_name(self) -> JobSourceName:
                return JobSourceName.INDEED

            def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
                self.calls += 1
                if self.calls == 1:
                    # Page 1 succeeds with 20 jobs
                    return JobCollectionResult(jobs=tuple(make_dummy_job(f"in-pg1-{i}", JobSourceName.INDEED) for i in range(20)))
                # Page 2 receives HTTP 429
                return JobCollectionResult(errors=(CollectionError(
                    category=CollectionErrorCategory.RATE_LIMITED,
                    message="HTTP 429 Too Many Requests",
                ),))

        runner = PaginatedSourceRunner(
            collector=MockPagingSource(),
            policy=PaginationPolicy(mode=CollectionMode.BOOTSTRAP),
            ceiling_generator=lambda: 10,
        )
        report, reason, _ = runner.paginate(JobSearchRequest(role="Python", location="Bengaluru", hours_old=24))

        assert reason is PaginationTerminationReason.THROTTLE_BACKOFF
        assert len(report.jobs) == 20, "Page 1 jobs must be preserved despite Page 2 throttle"
        assert report.is_throttled, "Report must record throttle flag"
        print(f"  Paginator Termination: {reason.value}")
        print(f"  Jobs Preserved:        {len(report.jobs)} jobs from Page 1 safely saved")
        print(f"  Is Throttled:          {report.is_throttled}")
        print("  [CHECK 5] Paginator Immediately Halts on 429 & Preserves All Prior Jobs -> PASS")

        print("\n" + "=" * 80)
        print(" ALL 5 STEP 5 INVARIANTS VERIFIED SUCCESSFULLY! READY FOR COMMIT.")
        print("=" * 80)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
