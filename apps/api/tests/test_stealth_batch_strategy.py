"""Tests for 10-page stealth pagination, Boolean keywords, and delta seeding."""

from datetime import UTC, datetime

import pytest
from pydantic import HttpUrl, ValidationError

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
                job_link=HttpUrl(
                    f"https://linkedin.com/jobs/view/{self.call_count}_{i}"
                ),
                role=search_request.role,
                company="TechCorp",
                location=search_request.location,
                source=JobSourceName.LINKEDIN,
                collected_at=BASE_TIME,
            )
            for i in range(20)
        )
        return JobCollectionResult(jobs=jobs)


class TestStealthBatchStrategy:
    def test_stealth_policy_generates_strict_page_bounds(self) -> None:
        bootstrap_policy = create_stealth_pagination_policy(CollectionMode.BOOTSTRAP)
        assert bootstrap_policy.bootstrap_min_pages == 8
        assert bootstrap_policy.bootstrap_max_pages == 10
        assert bootstrap_policy.duplicate_saturation_threshold == 0.90

        incremental_policy = create_stealth_pagination_policy(
            CollectionMode.INCREMENTAL
        )
        assert incremental_policy.incremental_min_pages == 2
        assert incremental_policy.incremental_max_pages == 10
        assert incremental_policy.duplicate_saturation_threshold == 0.90

    def test_boolean_keywords_preserved_in_search_term(self) -> None:
        boolean_query = '("Python" OR "FastAPI") AND "Backend"'
        keywords = SearchKeywords(keywords=boolean_query)
        assert keywords.search_term == boolean_query

        standard_query = "Python, Backend, Django"
        std_keywords = SearchKeywords(keywords=standard_query)
        assert std_keywords.search_term == "Python Backend Django"

    def test_location_is_strictly_required_for_all_batches(self) -> None:
        with pytest.raises(ValidationError):
            SearchProfile(
                name="Invalid No Location",
                keywords_list=(SearchKeywords(keywords="Python"),),
                location="",
            )

        with pytest.raises(ValidationError):
            SearchProfile(
                name="Invalid Whitespace Location",
                keywords_list=(SearchKeywords(keywords="Python"),),
                location="   ",
            )

        valid = SearchProfile(
            name="Valid Bengaluru",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
        )
        assert valid.location == "Bengaluru"

    def test_stealth_runner_enforces_10_page_ceiling_on_infinite_stream(self) -> None:
        source = InfinitePageSource()
        policy = create_stealth_pagination_policy(CollectionMode.BOOTSTRAP)
        runner = PaginatedSourceRunner(
            collector=source,
            policy=policy,
            ceiling_generator=lambda: policy.bootstrap_max_pages,
        )
        request = JobSearchRequest(
            role="Backend Engineer", location="Bengaluru", hours_old=24
        )
        report, reason, pages = runner.paginate(request)

        assert reason is PaginationTerminationReason.CEILING_REACHED
        assert pages == 10
        assert source.call_count == 10
        assert len(report.jobs) == 200

    def test_delta_seeding_only_bootstraps_new_batch(self) -> None:
        store = InMemoryCollectionStateStore()
        batch_1_unit = SearchUnit.from_keywords(
            SearchKeywords(keywords='("Python" OR "FastAPI") AND "Backend"'),
            location="Bengaluru",
            country_code="india",
        )
        store.save_state(
            record_unit_success(
                None,
                unit_id=batch_1_unit.unit_id,
                completed_sources=frozenset(JobSourceName),
                failed_sources=frozenset(),
                completed_at=BASE_TIME,
            )
        )

        profile = SearchProfile(
            name="Multi-Batch Profile",
            keywords_list=(
                SearchKeywords(keywords='("Python" OR "FastAPI") AND "Backend"'),
                SearchKeywords(keywords='("Python" OR "Django") AND "Cloud"'),
            ),
            location="Bengaluru",
            country_code="india",
        )
        planner = CollectionPlanner(store, clock=lambda: BASE_TIME)
        plan = planner.plan([profile])

        assert len(plan.units) == 2
        unit_modes = {u.unit.search_term: u.mode for u in plan.units}

        b1_term = '("Python" OR "FastAPI") AND "Backend"'
        b2_term = '("Python" OR "Django") AND "Cloud"'
        assert unit_modes[b1_term] is CollectionMode.INCREMENTAL
        assert unit_modes[b2_term] is CollectionMode.BOOTSTRAP
