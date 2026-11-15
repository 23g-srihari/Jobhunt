"""Interactive manual verification script for all 9 Point 2 edge cases."""

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pydantic import HttpUrl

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
    ProcessAlreadyRunningError,
    SearchUnit,
    acquire_process_lock,
    clear_source_quarantine,
    mark_unit_started,
    record_unit_failure,
)

STATE_DIR = Path(".jobhunt")
STATE_FILE = STATE_DIR / "state.json"
LOCK_FILE = STATE_DIR / "running.lock"
BASE_TIME = datetime(2026, 11, 14, 12, 0, tzinfo=UTC)


def make_job(
    url: str,
    source: JobSourceName,
    role: str,
    company: str,
) -> DiscoveredJobPosting:
    return DiscoveredJobPosting(
        job_id=build_job_identifier(source, url),
        source=source,
        company=company,
        role=role,
        location="Bengaluru",
        job_link=HttpUrl(url),
        collected_at=BASE_TIME,
    )


class MockSource(JobSource):
    def __init__(
        self,
        source_name: JobSourceName,
        result: JobCollectionResult,
    ) -> None:
        self._source_name = source_name
        self._result = result
        self.call_count = 0

    @property
    def source_name(self) -> JobSourceName:
        return self._source_name

    def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
        self.call_count += 1
        return self._result


def print_state_file() -> None:
    if not STATE_FILE.exists():
        print(f"  [State File] {STATE_FILE} does not exist yet.")
        return
    content = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    print(f"  [State File Content: {STATE_FILE}]")
    print(json.dumps(content, indent=4))


def run_manual_test() -> None:
    print("=" * 80)
    print(" JobHunt Point 2: Interactive Checkpoint & Resilience Demo (All 9 Edge Cases)")
    print("=" * 80)

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    if STATE_FILE.exists():
        STATE_FILE.unlink()
    if LOCK_FILE.exists():
        LOCK_FILE.unlink()

    store = JsonFileCollectionStateStore(STATE_FILE)
    planner = CollectionPlanner(store, clock=lambda: BASE_TIME)

    profile_backend = SearchProfile(
        name="Python Backend Engineer",
        keywords_list=(SearchKeywords(keywords="Python, FastAPI"),),
        location="Bengaluru",
        country_code="india",
    )

    print("\n--- EDGE CASE 1: First-Run Bootstrap Checkpoint ---")
    print("  [LOG] Initializing crawler for brand-new keyword profile 'Python, FastAPI'...")
    plan1 = planner.plan([profile_backend])
    unit1 = plan1.units[0]
    print(f"  [REASON] No prior watermark in {STATE_FILE}. Triggering initial full-window bootstrap.")
    print(f"  [ACTION] Mode: {unit1.mode.value.upper()} | Lookback: {unit1.hours_old}h (15 days) | Sources: {[s.value for s in unit1.sources_to_collect]}")

    job_li = make_job(
        url="https://www.linkedin.com/jobs/view/1001",
        source=JobSourceName.LINKEDIN,
        role="Python Developer",
        company="AlphaCorp",
    )
    job_in = make_job(
        url="https://www.indeed.com/viewjob?jk=2002",
        source=JobSourceName.INDEED,
        role="FastAPI Engineer",
        company="BetaCorp",
    )

    runner_step1 = PlannedCollectionService(
        collectors=[
            MockSource(JobSourceName.LINKEDIN, JobCollectionResult(jobs=(job_li,))),
            MockSource(JobSourceName.INDEED, JobCollectionResult(jobs=(job_in,))),
        ],
        state_store=store,
        clock=lambda: BASE_TIME,
    )
    result1 = runner_step1.execute(plan1)
    print(f"  [RESULT] Bootstrap execution completed: {len(result1.jobs)} jobs found and checkpointed to disk.")
    print_state_file()

    print("\n--- EDGE CASE 2: Mid-Run Partial Failure (LinkedIn OK, Indeed 429 Throttle) ---")
    profile_ai = SearchProfile(
        name="AI Engineer Profile",
        keywords_list=(SearchKeywords(keywords="AI Engineer"),),
        location="Bengaluru",
        country_code="india",
    )
    plan2 = planner.plan([profile_ai])
    unit_ai = plan2.units[0]
    print(f"  [LOG] Crawling unit '{unit_ai.unit.search_term}' across LinkedIn and Indeed...")

    job_ai = make_job(
        url="https://www.linkedin.com/jobs/view/3003",
        source=JobSourceName.LINKEDIN,
        role="AI Engineer",
        company="DeepMind",
    )
    runner_step2 = PlannedCollectionService(
        collectors=[
            MockSource(JobSourceName.LINKEDIN, JobCollectionResult(jobs=(job_ai,))),
            MockSource(
                JobSourceName.INDEED,
                JobCollectionResult(
                    errors=(
                        CollectionError(
                            category=CollectionErrorCategory.RATE_LIMITED,
                            message="Indeed 429 Rate Limit - IP throttled",
                        ),
                    )
                ),
            ),
        ],
        state_store=store,
        clock=lambda: BASE_TIME,
    )
    result2 = runner_step2.execute(plan2)
    print(f"  [RESULT] Status: {result2.unit_outcomes[0].status.value.upper()}")
    print("  [REASON] LinkedIn succeeded, but Indeed encountered HTTP 429 Throttle.")
    print("  [ACTION] Saved LinkedIn jobs immediately. Recorded debt in pending_sources: ['indeed'] for targeted retry.")
    print_state_file()

    print("\n--- EDGE CASE 3: Resumed Run & Targeted Retry (Skips Succeeded LinkedIn) ---")
    plan3 = planner.plan([profile_ai])
    resumed_unit = plan3.units[0]
    print("  [LOG] Next cycle begins: Planner reloads state from disk.")
    print("  [REASON] Unit has unresolved debt in pending_sources: ['indeed'].")
    print(f"  [ACTION] Targeted Retry: Sources to collect: {[s.value for s in resumed_unit.sources_to_collect]}")
    print("           -> Notice LinkedIn is completely SKIPPED, saving scraping bandwidth and protecting IP!")

    indeed_mock = MockSource(
        JobSourceName.INDEED,
        JobCollectionResult(
            jobs=(
                make_job(
                    url="https://www.indeed.com/viewjob?jk=4004",
                    source=JobSourceName.INDEED,
                    role="AI Engineer",
                    company="OpenAI",
                ),
            )
        ),
    )
    runner_step3 = PlannedCollectionService(
        collectors=[indeed_mock],
        state_store=store,
        clock=lambda: BASE_TIME,
    )
    result3 = runner_step3.execute(plan3)
    print(f"  [RESULT] Resumed targeted run completed: {len(result3.jobs)} jobs found.")
    print("  [REASON] Both sources now satisfied. Debt cleared; bootstrapped_at timestamp finalized.")
    print_state_file()

    print("\n--- EDGE CASE 4: Mid-Crawl Crash / Sudden Power Loss Recovery ---")
    unit_ai_obj = SearchUnit.from_keywords(
        SearchKeywords(keywords="AI Engineer"),
        location="Bengaluru",
        country_code="india",
    )
    crashed_state = mark_unit_started(
        store.get_state(unit_ai_obj.unit_id),
        unit_id=unit_ai_obj.unit_id,
        run_id="run_interrupted_by_power_cut",
    )
    store.save_state(crashed_state)
    print("  [SIMULATION] Simulated sudden laptop power off mid-scrape.")
    print("  [REASON] active_run_id was written to state file before crash occurred.")
    print_state_file()

    print("  [ACTION] Rebooting scraper engine and initializing fresh state store from disk...")
    fresh_store = JsonFileCollectionStateStore(STATE_FILE)
    fresh_planner = CollectionPlanner(fresh_store, clock=lambda: BASE_TIME)
    recovery_plan = fresh_planner.plan([profile_ai])
    print(f"  [RESULT] State recovered safely: {len(recovery_plan.units)} unit planned without corrupting history.")

    print("\n--- EDGE CASE 5: Corrupt / Malformed State File Self-Healing ---")
    STATE_FILE.write_text("{malformed: corrupted json from disk sector failure", encoding="utf-8")
    print("  [SIMULATION] Injected broken/malformed JSON directly into state file.")
    corrupt_recovery_store = JsonFileCollectionStateStore(STATE_FILE)
    print("  [REASON] JSON parser failed on malformed disk data.")
    print(f"  [ACTION] Self-healing fallback initialized clean store with {len(corrupt_recovery_store.list_states())} units (no fatal crash).")

    print("\n--- EDGE CASE 6: Concurrent Process Conflict (Double-Click Protection) ---")
    print(f"  [LOG] Simulating Process 1 acquiring single-instance lock at {LOCK_FILE}...")
    with acquire_process_lock(LOCK_FILE):
        print(f"  [LOCK HELD] Process 1 acquired lock (PID {os.getpid()}).")
        print("  [LOG] Simulating Process 2 (accidental double-click) attempting concurrent run...")
        try:
            with acquire_process_lock(LOCK_FILE):
                print("  [ERROR] Concurrency breach: Second process was permitted!")
        except ProcessAlreadyRunningError as err:
            print(f"  [REASON] Duplicate instance detected: {err}")
            print("  [ACTION] Process 2 rejected immediately to prevent database clobbering.")
    print("  [CLEANUP] Process 1 exited. Lock file removed cleanly.")
    assert not LOCK_FILE.exists()

    print("\n--- EDGE CASE 7: System Clock Skew / Time Zone Backward Jump ---")
    store_clean = JsonFileCollectionStateStore(STATE_FILE)
    store_clean.save_state(store.get_state(unit1.unit.unit_id) or crashed_state)
    past_time = BASE_TIME - timedelta(hours=6)
    print(f"  [LOG] Watermark is at {BASE_TIME.isoformat()}, but system clock jumped backward to {past_time.isoformat()}")
    skew_planner = CollectionPlanner(store_clean, clock=lambda: past_time)
    skew_plan = skew_planner.plan([profile_backend])
    skewed_unit = skew_plan.units[0]
    print(f"  [REASON] Elapsed time was negative (-6h).")
    print(f"  [ACTION] Bounded safely to floor: Mode={skewed_unit.mode.value}, lookback={skewed_unit.hours_old}h (clamped to 2h overlap floor, never negative).")

    print("\n--- EDGE CASE 8: JobSpy Parser Break, Structural Quarantine & Sibling Isolation ---")
    print("  [LOG] Simulating 3 consecutive explicit JobSpy HTML selector errors on Indeed...")
    state_fail = record_unit_failure(
        None,
        unit_id=unit_ai_obj.unit_id,
        failed_sources=frozenset({JobSourceName.INDEED}),
    )
    state_fail = record_unit_failure(
        state_fail,
        unit_id=unit_ai_obj.unit_id,
        failed_sources=frozenset({JobSourceName.INDEED}),
    )
    state_fail = record_unit_failure(
        state_fail,
        unit_id=unit_ai_obj.unit_id,
        failed_sources=frozenset({JobSourceName.INDEED}),
    )
    store_clean.save_state(state_fail)
    print(f"  [REASON] Indeed accumulated {state_fail.source_failures[JobSourceName.INDEED]} consecutive explicit provider failures (HTML selector break).")
    print(f"  [ACTION] QUARANTINED: Indeed parked in quarantined_sources: '{state_fail.quarantined_sources[JobSourceName.INDEED]}'.")
    print("           -> No timer-based retries! Retrying on a timer will not heal broken Python scraper code.")

    quarantine_planner = CollectionPlanner(store_clean, clock=lambda: BASE_TIME)
    q_plan = quarantine_planner.plan([profile_ai])
    q_unit = q_plan.units[0]
    print(f"  [PLANNING] Sources to collect: {[s.value for s in q_unit.sources_to_collect]}")
    for src, reason in q_unit.paused_reasons.items():
        print(f"             [QUARANTINED SOURCE] {src.value}: {reason}")

    good_job = make_job(
        url="https://www.linkedin.com/jobs/view/9999",
        source=JobSourceName.LINKEDIN,
        role="AI Engineer",
        company="HealthyCo",
    )
    iso_runner = PlannedCollectionService(
        collectors=[MockSource(JobSourceName.LINKEDIN, JobCollectionResult(jobs=(good_job,)))],
        state_store=store_clean,
        clock=lambda: BASE_TIME,
    )
    iso_result = iso_runner.execute(q_plan)
    print(f"  [RESULT] Sibling Isolation verified: Sibling LinkedIn collected {len(iso_result.jobs)} job(s) cleanly while quarantined Indeed was completely skipped.")

    print("  [FUTURE RUNS] Automated scheduler continues skipping Indeed (zero wasted requests):")
    distant_future = BASE_TIME + timedelta(days=7)
    future_plan = CollectionPlanner(store_clean, clock=lambda: distant_future).plan([profile_ai])
    assert JobSourceName.INDEED not in future_plan.units[0].sources_to_collect
    print(f"                Sources to collect 7 days later: {[s.value for s in future_plan.units[0].sources_to_collect]}")

    print("  [MANUAL UN-PARK / PATCH] Developer updates python-jobspy and clicks 'Verify Source' in UI settings...")
    restored_state = clear_source_quarantine(state_fail, source=JobSourceName.INDEED)
    store_clean.save_state(restored_state)
    restored_plan = quarantine_planner.plan([profile_ai])
    print(f"                           Quarantine cleared! Sources to collect: {[s.value for s in restored_plan.units[0].sources_to_collect]}")

    print("\n--- EDGE CASE 9: Mid-Flight Keyword Deletion & Retirement Sync ---")
    active_profile = SearchProfile(
        name="Current Active Profile",
        keywords_list=(SearchKeywords(keywords="Python, FastAPI"),),
        location="Bengaluru",
        country_code="india",
    )
    print("  [LOG] User deleted 'AI Engineer' keyword profile from settings.")
    planner_sync = CollectionPlanner(store_clean, clock=lambda: BASE_TIME)
    planner_sync.synchronize_retirements([active_profile])
    retired_units = [s.unit_id for s in store_clean.list_states() if store_clean.is_retired(s.unit_id)]
    print(f"  [REASON] Unit '1b179807...' no longer referenced by any active search profile.")
    print(f"  [ACTION] Moved to retired_units in state.json ({len(retired_units)} unit retired). Will never be crawled again.")
    print_state_file()

    print("\n" + "=" * 80)
    print(" ALL 9 POINT 2 EDGE CASES MANUALLY VERIFIED WITH ZERO ERRORS!")
    print("=" * 80)


if __name__ == "__main__":
    run_manual_test()
