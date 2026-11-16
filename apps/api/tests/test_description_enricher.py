"""Unit tests for the two-stage decoupled background description enricher."""

from datetime import UTC, datetime
from pathlib import Path

from pydantic import HttpUrl

from jobhunt_api.modules.collection.contracts import (
    DiscoveredJobPosting,
    JobSourceName,
    build_job_identifier,
)
from jobhunt_api.modules.collection.job_source import JobDescriptionFetcher
from jobhunt_api.modules.collection.observability import LogEventBroadcaster
from jobhunt_api.modules.collection.runners import (
    EnricherPacing,
    EnrichmentRunReport,
    JobDescriptionEnricher,
)
from jobhunt_api.modules.collection.storage import JobHuntRepository, get_connection


class MockDescriptionFetcher(JobDescriptionFetcher):
    """Stub fetcher returning controlled descriptions without network calls."""

    def __init__(self, responses: dict[str, str | None] | None = None) -> None:
        self.responses = responses or {}
        self.call_count = 0

    def fetch_description(
        self,
        source: JobSourceName,
        job_link: str,
    ) -> str | None:
        self.call_count += 1
        return self.responses.get(job_link, "Default mock job description.")


class CrashingDescriptionFetcher(JobDescriptionFetcher):
    """Stub fetcher raising network exceptions to verify resilience."""

    def fetch_description(
        self,
        source: JobSourceName,
        job_link: str,
    ) -> str | None:
        raise RuntimeError("Simulated gateway timeout 504")


def _seed_job(
    repo: JobHuntRepository,
    job_id_suffix: str,
    *,
    source: JobSourceName = JobSourceName.LINKEDIN,
    description: str | None = None,
) -> str:
    url = f"https://www.linkedin.com/jobs/view/{job_id_suffix}"
    job_id = build_job_identifier(source, url)
    repo.save_jobs(
        [
            DiscoveredJobPosting(
                job_id=job_id,
                source=source,
                role="Software Engineer",
                company="TechCorp",
                location="Bengaluru",
                job_link=HttpUrl(url),
                collected_at=datetime.now(UTC),
                description=description,
            )
        ]
    )
    return job_id


def test_enrich_pending_jobs_success(tmp_path: Path) -> None:
    repo = JobHuntRepository(tmp_path / "test.db")
    _seed_job(repo, "1001")
    _seed_job(repo, "1002")

    fetcher = MockDescriptionFetcher()
    sleep_calls: list[float] = []
    enricher = JobDescriptionEnricher(
        repository=repo,
        fetcher=fetcher,
        pacing=EnricherPacing(
            jitter_fn=lambda: 1.5,
            sleep_fn=sleep_calls.append,
        ),
    )

    report = enricher.enrich_pending_jobs()
    assert isinstance(report, EnrichmentRunReport)
    assert report.total_checked == 2
    assert report.enriched_count == 2
    assert report.unavailable_count == 0
    assert report.failed_count == 0
    assert len(sleep_calls) == 1
    assert sleep_calls[0] == 1.5

    with get_connection(repo.db_path) as conn:
        cursor = conn.execute(
            "SELECT job_id, description, enrichment_status, enriched_at "
            "FROM raw_job_hunt ORDER BY job_id;"
        )
        rows = cursor.fetchall()
        assert len(rows) == 2
        assert rows[0]["description"] == "Default mock job description."
        assert rows[0]["enrichment_status"] == "ENRICHED"
        assert rows[0]["enriched_at"] is not None
        assert rows[1]["description"] == "Default mock job description."
        assert rows[1]["enrichment_status"] == "ENRICHED"

    assert len(repo.get_pending_description_jobs()) == 0


def test_enrich_pending_jobs_empty(tmp_path: Path) -> None:
    repo = JobHuntRepository(tmp_path / "test.db")
    fetcher = MockDescriptionFetcher()
    enricher = JobDescriptionEnricher(repository=repo, fetcher=fetcher)

    report = enricher.enrich_pending_jobs()
    assert report.total_checked == 0
    assert report.enriched_count == 0
    assert fetcher.call_count == 0


def test_enrich_handles_unavailable_job_safely(tmp_path: Path) -> None:
    repo = JobHuntRepository(tmp_path / "test.db")
    url = "https://www.linkedin.com/jobs/view/404"
    _seed_job(repo, "404")

    fetcher = MockDescriptionFetcher(responses={url: None})
    enricher = JobDescriptionEnricher(
        repository=repo,
        fetcher=fetcher,
        pacing=EnricherPacing(jitter_fn=lambda: 0.0),
    )

    report = enricher.enrich_pending_jobs()
    assert report.total_checked == 1
    assert report.enriched_count == 0
    assert report.unavailable_count == 1

    with get_connection(repo.db_path) as conn:
        cursor = conn.execute(
            "SELECT description, enrichment_status, enriched_at "
            "FROM raw_job_hunt LIMIT 1;"
        )
        row = cursor.fetchone()
        assert row["description"] is None
        assert row["enrichment_status"] == "UNAVAILABLE"
        assert row["enriched_at"] is not None

    assert len(repo.get_pending_description_jobs()) == 0


def test_enrich_handles_exception_safely(tmp_path: Path) -> None:
    repo = JobHuntRepository(tmp_path / "test.db")
    _seed_job(repo, "fail-1")

    fetcher = CrashingDescriptionFetcher()
    enricher = JobDescriptionEnricher(
        repository=repo,
        fetcher=fetcher,
        pacing=EnricherPacing(jitter_fn=lambda: 0.0),
    )

    report = enricher.enrich_pending_jobs()
    assert report.total_checked == 1
    assert report.failed_count == 1
    assert report.enriched_count == 0


def test_enrich_bounded_by_limit(tmp_path: Path) -> None:
    repo = JobHuntRepository(tmp_path / "test.db")
    for i in range(5):
        _seed_job(repo, f"limit-{i}")

    fetcher = MockDescriptionFetcher()
    enricher = JobDescriptionEnricher(
        repository=repo,
        fetcher=fetcher,
        pacing=EnricherPacing(jitter_fn=lambda: 0.0),
    )

    report = enricher.enrich_pending_jobs(limit=2)
    assert report.total_checked == 2
    assert report.enriched_count == 2
    assert len(repo.get_pending_description_jobs()) == 3


def test_enrich_chunks_all_jobs_when_no_limit(tmp_path: Path) -> None:
    repo = JobHuntRepository(tmp_path / "test.db")
    for i in range(7):
        _seed_job(repo, f"chunk-{i}")

    fetcher = MockDescriptionFetcher()
    enricher = JobDescriptionEnricher(
        repository=repo,
        fetcher=fetcher,
        pacing=EnricherPacing(jitter_fn=lambda: 0.0),
    )

    report = enricher.enrich_pending_jobs(limit=None, batch_size=3)
    assert report.total_checked == 7
    assert report.enriched_count == 7
    assert len(repo.get_pending_description_jobs()) == 0


def test_enrich_emits_logs_to_broadcaster(tmp_path: Path) -> None:
    repo = JobHuntRepository(tmp_path / "test.db")
    _seed_job(repo, "log-1")

    broadcaster = LogEventBroadcaster()
    fetcher = MockDescriptionFetcher()
    enricher = JobDescriptionEnricher(
        repository=repo,
        fetcher=fetcher,
        pacing=EnricherPacing(jitter_fn=lambda: 0.0),
        broadcaster=broadcaster,
    )

    enricher.enrich_pending_jobs()
    events = broadcaster.get_history()
    assert len(events) >= 1
    assert events[0].source == "ENRICHER"
    assert "Enriched" in events[0].message
