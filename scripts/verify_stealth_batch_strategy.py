"""Demonstrate 10-Page Stealth Pagination, Boolean Keyword Batches & Delta Seeding."""

from datetime import UTC, datetime

from jobhunt_api.modules.collection.contracts import (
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
    InMemoryCollectionStateStore,
    SearchUnit,
    record_unit_success,
)
from jobhunt_api.modules.collection.runners import (
    PaginatedSourceRunner,
    PaginationTerminationReason,
    create_stealth_pagination_policy,
)
from pydantic import ValidationError

BASE_TIME = datetime(2026, 11, 15, 9, 0, tzinfo=UTC)


class InfinitePageSource(JobSource):
    """Simulate a site with endless jobs on every page."""

    def __init__(self) -> None:
        self.call_count = 0

    @property
    def source_name(self) -> JobSourceName:
        return JobSourceName.LINKEDIN

    def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
        self.call_count += 1
        jobs = tuple(
            DiscoveredJobPosting(
                job_id=build_job_identifier(
                    JobSourceName.LINKEDIN,
                    f"https://linkedin.com/jobs/view/{self.call_count}_{i}",
                ),
                job_link=f"https://linkedin.com/jobs/view/{self.call_count}_{i}",
                role=search_request.role,
                company="TechCorp",
                location=search_request.location,
                source=JobSourceName.LINKEDIN,
                collected_at=BASE_TIME,
            )
            for i in range(20)
        )
        return JobCollectionResult(jobs=jobs)


def main() -> None:
    print("=" * 80)
    print(" STEALTH BATCH STRATEGY: 10-PAGE CEILING, BOOLEAN QUERIES & DELTA SEEDING")
    print("=" * 80)

    # -------------------------------------------------------------------------
    # Invariant 1: Mandatory Location Enforcement
    # -------------------------------------------------------------------------
    print("\n--- 1. Mandatory Location Enforcement ---")
    try:
        SearchProfile(
            name="Missing Location",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="",
        )
        raise AssertionError("Empty location must be rejected")
    except ValidationError:
        print("  Empty string location rejected with ValidationError -> PASS")

    try:
        SearchProfile(
            name="Whitespace Location",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="   ",
        )
        raise AssertionError("Whitespace location must be rejected")
    except ValidationError:
        print("  Whitespace-only location rejected with ValidationError -> PASS")

    valid_profile = SearchProfile(
        name="Valid Bengaluru Batch",
        keywords_list=(SearchKeywords(keywords="Python"),),
        location="Bengaluru",
    )
    print(f"  Valid Profile Accepted: name='{valid_profile.name}', location='{valid_profile.location}'")
    print("  [CHECK 1] Location Validation Invariant Confirmed -> PASS")

    # -------------------------------------------------------------------------
    # Invariant 2: Boolean Keyword Expression Preservation
    # -------------------------------------------------------------------------
    print("\n--- 2. Boolean Keyword Preservation ---")
    boolean_query = '("Python" OR "FastAPI") AND "Backend"'
    keywords = SearchKeywords(keywords=boolean_query)
    print(f"  Raw Input:    {boolean_query}")
    print(f"  Search Term:  {keywords.search_term}")
    assert keywords.search_term == boolean_query, "Boolean query must preserve quotes and operators"
    print("  [CHECK 2] Boolean Parentheses & Quotes 100% Preserved -> PASS")

    # -------------------------------------------------------------------------
    # Invariant 3: 10-Page Stealth Pagination Ceiling
    # -------------------------------------------------------------------------
    print("\n--- 3. 10-Page Stealth Ceiling (Never Trips Bot Radar) ---")
    policy = create_stealth_pagination_policy(CollectionMode.BOOTSTRAP)
    runner = PaginatedSourceRunner(
        collector=InfinitePageSource(),
        policy=policy,
        ceiling_generator=lambda: policy.bootstrap_max_pages,
    )
    report, reason, pages = runner.paginate(
        JobSearchRequest(role="Backend Engineer", location="Bengaluru", hours_old=24)
    )
    print(f"  Pages Crawled: {pages} (Strict 10-page ceiling)")
    print(f"  Jobs Collected: {len(report.jobs)} (20 jobs/page)")
    print(f"  Termination Reason: {reason.value}")
    assert pages == 10
    assert reason is PaginationTerminationReason.CEILING_REACHED
    assert len(report.jobs) == 200
    print("  [CHECK 3] Strict 10-Page Ceiling Enforced -> PASS")

    # -------------------------------------------------------------------------
    # Invariant 4: Delta Seeding Isolation (Only New Batches Bootstrap)
    # -------------------------------------------------------------------------
    print("\n--- 4. Delta Seeding Isolation ---")
    store = InMemoryCollectionStateStore()
    b1_term = '("Python" OR "FastAPI") AND "Backend"'
    b2_term = '("Python" OR "Django") AND "Cloud"'

    b1_unit = SearchUnit.from_keywords(
        SearchKeywords(keywords=b1_term),
        location="Bengaluru",
        country_code="india",
    )
    store.save_state(
        record_unit_success(
            None,
            unit_id=b1_unit.unit_id,
            completed_sources=frozenset(JobSourceName),
            failed_sources=frozenset(),
            completed_at=BASE_TIME,
        )
    )

    multi_profile = SearchProfile(
        name="Backend Profiles",
        keywords_list=(
            SearchKeywords(keywords=b1_term),
            SearchKeywords(keywords=b2_term),
        ),
        location="Bengaluru",
        country_code="india",
    )
    planner = CollectionPlanner(store, clock=lambda: BASE_TIME)
    plan = planner.plan([multi_profile])

    unit_modes = {u.unit.search_term: u.mode for u in plan.units}
    print(f"  Existing Batch 1 ('{b1_term}'): mode={unit_modes[b1_term].value.upper()} (Zero redundant re-bootstrap)")
    print(f"  New Batch 2      ('{b2_term}'): mode={unit_modes[b2_term].value.upper()} (Seeds 10-page bootstrap)")

    assert unit_modes[b1_term] is CollectionMode.INCREMENTAL
    assert unit_modes[b2_term] is CollectionMode.BOOTSTRAP
    print("  [CHECK 4] Delta Seeding Confirmed: Only Untouched Batches Bootstrap -> PASS")

    print("\n" + "=" * 80)
    print(" ALL STEALTH BATCH STRATEGY INVARIANTS VERIFIED SUCCESSFULLY!")
    print("=" * 80)


if __name__ == "__main__":
    main()
