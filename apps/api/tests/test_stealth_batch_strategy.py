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
        """Page ceiling must be <= 10; offset matches index * 10."""
        policy = create_stealth_pagination_policy(max_pages=10)
        pages = list(policy.generate_pages())
        assert len(pages) == 10
        assert pages[0].page_number == 1
        assert pages[0].results_offset == 0
        assert pages[9].page_number == 10
        assert pages[9].results_offset == 90

    def test_stealth_runner_terminates_strictly_at_10_pages(self) -> None:
        """Runner must stop and not fetch page 11 even if more jobs exist."""
        source = InfinitePageSource()
        runner = PaginatedSourceRunner(
            source=source,
            pagination_policy=create_stealth_pagination_policy(max_pages=10),
            jitter_fn=lambda _page: 0.0,
        )
        request = JobSearchRequest(
            role="Python Developer",
            location="Bengaluru",
            hours_old=24,
        )
        report, reason, pages = runner.paginate(request)
        assert len(pages) == 10
        assert source.call_count == 10
        assert reason == PaginationTerminationReason.MAX_PAGES_REACHED
        assert len(report.jobs) == 200

    def test_boolean_syntax_preservation_in_search_keywords(self) -> None:
        """Complex Boolean expressions must not be mangled or stripped."""
        keywords = SearchKeywords(
            primary="Python (FastAPI OR Django)",
            secondary="backend AND NOT intern",
        )
        assert "OR" in keywords.primary
        assert "NOT" in keywords.secondary
        # Roundtrip serialization preserved
        data = keywords.model_dump()
        assert data["primary"] == "Python (FastAPI OR Django)"
        assert data["secondary"] == "backend AND NOT intern"

    def test_mandatory_location_field_validation(self) -> None:
        """Location cannot be empty or blank string."""
        with pytest.raises(ValidationError):
            JobSearchRequest(
                role="Python Developer",
                location="",  # Must reject empty location
                hours_old=24,
            )

        with pytest.raises(ValidationError):
            JobSearchRequest(
                role="Python Developer",
                location="   ",  # Must reject whitespace-only location
                hours_old=24,
            )

    def test_delta_seeding_on_fresh_startup(self) -> None:
        """When state store has no record, planner must default to BOOTSTRAP mode."""
        store = InMemoryCollectionStateStore()
        planner = CollectionPlanner(store=store, clock=lambda: BASE_TIME)
        profile = SearchProfile(
            name="Backend Eng",
            target_roles=("Python",),
            target_locations=("Bengaluru",),
            country_code="india",
        )
        batch = planner.plan([profile])
        assert len(batch.units) == 3
        for unit in batch.units:
            assert unit.mode == CollectionMode.BOOTSTRAP
            assert unit.window_hours == 24

    def test_incremental_mode_selected_after_bootstrap_success(self) -> None:
        """Once bootstrapped within 24h, next run must switch to INCREMENTAL."""
        store = InMemoryCollectionStateStore()
        planner = CollectionPlanner(store=store, clock=lambda: BASE_TIME)
        unit = SearchUnit(
            role="Python",
            location="Bengaluru",
            country_code="india",
            source=JobSourceName.LINKEDIN,
        )
        record_unit_success(
            store,
            unit,
            collected_at=BASE_TIME,
            jobs_found=15,
            new_jobs_found=15,
        )

        profile = SearchProfile(
            name="Backend Eng",
            target_roles=("Python",),
            target_locations=("Bengaluru",),
            country_code="india",
        )
        # 3 hours later
        later_clock = lambda: datetime(2026, 11, 15, 12, 0, tzinfo=UTC)
        planner_later = CollectionPlanner(store=store, clock=later_clock)
        batch = planner_later.plan([profile])
        linkedin_units = [
            u for u in batch.units if u.source == JobSourceName.LINKEDIN
        ]
        assert len(linkedin_units) == 1
        assert linkedin_units[0].mode == CollectionMode.INCREMENTAL
        # Incremental window covers interval since last run (3h + safety margin)
        assert linkedin_units[0].window_hours <= 8
