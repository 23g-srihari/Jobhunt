"""Tests for Daily/Monthly/Yearly OpenRouter token usage, cache hits, and USD cost."""

import asyncio
import json
import sqlite3
from datetime import UTC, datetime
from http import HTTPStatus
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from jobhunt_api.api.app import create_app
from jobhunt_api.modules.collection.storage import (
    JobHuntRepository,
    TokenUsageEntry,
    init_database,
)
from jobhunt_api.modules.collection.storage.token_usage import (
    fetch_token_usage_breakdown,
    insert_token_usage,
)
from jobhunt_api.modules.matching.adapters.openrouter import OpenRouterEvaluator
from jobhunt_api.modules.matching.adapters.openrouter_usage import (
    OpenRouterCreditUsage,
    extract_cached_token_counts,
    extract_token_counts,
    extract_usage_cost,
    fetch_openrouter_key_usage,
)
from jobhunt_api.modules.matching.contracts import JobMatchTarget
from jobhunt_api.modules.matching.settings import MatchingSettingsUpdate
from jobhunt_api.modules.resumes import ResumeDetail


def test_token_usage_daily_monthly_yearly_and_model_breakdown(tmp_path: Path) -> None:
    """SQLite aggregates tokens, cached_tokens, by_model splits, and USD spend."""
    db_path = tmp_path / "usage.db"
    init_database(db_path)

    ref_now = datetime(2026, 6, 15, 14, 30, tzinfo=UTC)
    same_day = datetime(2026, 6, 15, 8, 0, tzinfo=UTC)
    same_month_earlier = datetime(2026, 6, 2, 10, 0, tzinfo=UTC)
    same_year_earlier = datetime(2026, 2, 10, 12, 0, tzinfo=UTC)
    prior_year = datetime(2025, 11, 5, 9, 0, tzinfo=UTC)

    insert_token_usage(
        db_path,
        TokenUsageEntry(
            model="deepseek/deepseek-chat",
            input_tokens=1000,
            cached_tokens=700,
            output_tokens=200,
            cost_usd=0.004,
            recorded_at=same_day,
        ),
    )
    insert_token_usage(
        db_path,
        TokenUsageEntry(
            model="qwen/qwen3-next-80b-a3b-instruct:free",
            input_tokens=900,
            cached_tokens=0,
            output_tokens=150,
            cost_usd=0.0,
            recorded_at=same_day,
        ),
    )
    insert_token_usage(
        db_path,
        TokenUsageEntry(
            model="deepseek/deepseek-chat",
            input_tokens=500,
            cached_tokens=300,
            output_tokens=100,
            cost_usd=0.002,
            recorded_at=same_month_earlier,
        ),
    )
    insert_token_usage(
        db_path,
        TokenUsageEntry(
            model="openai/gpt-4o-mini",
            input_tokens=300,
            cached_tokens=100,
            output_tokens=50,
            cost_usd=0.001,
            recorded_at=same_year_earlier,
        ),
    )
    insert_token_usage(
        db_path,
        TokenUsageEntry(
            model="openai/gpt-4o-mini",
            input_tokens=2000,
            cached_tokens=0,
            output_tokens=400,
            cost_usd=0.01,
            recorded_at=prior_year,
        ),
    )

    breakdown = fetch_token_usage_breakdown(db_path, reference_now=ref_now)
    assert breakdown.daily.input_tokens == 1900
    assert breakdown.daily.cached_tokens == 700
    assert breakdown.daily.output_tokens == 350
    assert breakdown.daily.total_tokens == 2250
    assert breakdown.daily.requests == 2
    assert breakdown.daily.cost_usd == 0.004
    assert len(breakdown.daily.by_model) == 2

    by_model_daily = {m.model: m for m in breakdown.daily.by_model}
    assert by_model_daily["deepseek/deepseek-chat"].is_free is False
    assert by_model_daily["deepseek/deepseek-chat"].cached_tokens == 700
    assert by_model_daily["qwen/qwen3-next-80b-a3b-instruct:free"].is_free is True

    assert breakdown.monthly.input_tokens == 2400
    assert breakdown.monthly.cached_tokens == 1000
    assert breakdown.monthly.requests == 3
    assert breakdown.monthly.cost_usd == 0.006

    assert breakdown.yearly.input_tokens == 2700
    assert breakdown.yearly.cached_tokens == 1100
    assert breakdown.yearly.requests == 4
    assert breakdown.yearly.cost_usd == 0.007

    assert breakdown.all_time.input_tokens == 4700
    assert breakdown.all_time.cost_usd == 0.017
    assert breakdown.last_model == "qwen/qwen3-next-80b-a3b-instruct:free"


def test_cached_tokens_column_migrates_legacy_database(tmp_path: Path) -> None:
    """Older SQLite files without cached_tokens column upgrade seamlessly."""
    db_path = tmp_path / "legacy_usage.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE ai_token_usage (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                model TEXT NOT NULL,
                input_tokens INTEGER NOT NULL DEFAULT 0,
                output_tokens INTEGER NOT NULL DEFAULT 0,
                cost_usd REAL NOT NULL DEFAULT 0.0,
                recorded_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            "INSERT INTO ai_token_usage "
            "(model, input_tokens, output_tokens, cost_usd, recorded_at) "
            "VALUES ('deepseek/deepseek-chat', 500, 100, 0.001, ?)",
            (datetime.now(UTC).isoformat(),),
        )
        conn.commit()

    repo = JobHuntRepository(db_path)
    repo.record_token_usage(
        "deepseek/deepseek-chat", 1000, 200, 0.002, cached_tokens=600
    )
    summary = repo.get_token_usage()
    assert summary.daily.input_tokens == 1500
    assert summary.daily.cached_tokens == 600


def test_openrouter_evaluator_extracts_and_records_usage(tmp_path: Path) -> None:
    """OpenRouterEvaluator records prompt, cached, completion tokens and cost on 200."""
    assert extract_token_counts({}) == (0, 0)
    assert extract_cached_token_counts({}) == 0
    assert extract_usage_cost({}) == 0.0
    assert extract_token_counts(
        {"usage": {"prompt_tokens": 920, "completion_tokens": 180}}
    ) == (920, 180)
    assert (
        extract_cached_token_counts(
            {"usage": {"input_tokens_details": {"cached_tokens": 410}}}
        )
        == 410
    )
    assert extract_cached_token_counts({"usage": {"cached_tokens": 250}}) == 250
    assert extract_usage_cost({"usage": {"cost": 0.00325}}) == 0.00325

    db_path = tmp_path / "openrouter_usage.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)

    llm_payload = {
        "evaluations": [
            {
                "slot": 1,
                "custom_name": "Backend Python",
                "years_of_experience": 4.0,
                "score": 88,
                "experience_verdict": "MEETS",
                "matching_skills": ["Python"],
                "gap_skills": [],
                "reasoning": "Strong backend overlap.",
            }
        ],
        "best_slot": 1,
        "best_resume_name": "Backend Python",
        "highest_score": 88,
        "key_match_summary": "Strong match.",
    }
    response_body = {
        "choices": [{"message": {"content": json.dumps(llm_payload)}}],
        "usage": {
            "prompt_tokens": 1450,
            "prompt_tokens_details": {"cached_tokens": 900},
            "completion_tokens": 310,
            "total_tokens": 1760,
            "cost": 0.0024,
        },
    }

    def _handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=response_body)

    async def _run() -> None:
        client = httpx.AsyncClient(transport=httpx.MockTransport(_handler))
        evaluator = OpenRouterEvaluator(
            api_key="sk-or-test-1234",
            selected_model="deepseek/deepseek-chat",
            client=client,
        )
        evaluator.attach_usage_recorder(repo.record_token_usage)
        target = JobMatchTarget(
            job_id="job-usage-1",
            role="Backend Engineer",
            company="Acme",
            location="Remote",
            description="Python FastAPI backend services role with SQLite.",
        )
        resume = ResumeDetail(
            slot=1,
            custom_name="Backend Python",
            years_of_experience=4.0,
            file_name="backend.md",
            raw_markdown="# 4 years Python FastAPI SQLite",
            char_count=32,
            created_at=datetime.now(UTC).isoformat(),
            updated_at=datetime.now(UTC).isoformat(),
        )
        await evaluator.evaluate_job(target=target, resumes=(resume,))
        await client.aclose()

    asyncio.run(_run())
    summary = repo.get_token_usage()
    assert summary.all_time.input_tokens == 1450
    assert summary.all_time.cached_tokens == 900
    assert summary.all_time.output_tokens == 310
    assert summary.all_time.total_tokens == 1760
    assert summary.all_time.cost_usd == 0.0024
    assert summary.last_model == "deepseek/deepseek-chat"


def test_fetch_openrouter_key_usage_reads_key_cap_quota_and_wallet(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """fetch_openrouter_key_usage reads cap, reset cadence, free quota, and credits."""

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/api/v1/key"):
            return httpx.Response(
                200,
                json={
                    "data": {
                        "usage": 0.5,
                        "usage_daily": 0.01,
                        "usage_weekly": 0.25,
                        "usage_monthly": 0.5,
                        "limit": 50.0,
                        "limit_remaining": 49.5,
                        "limit_reset": "daily",
                        "free_model_daily_requests": {
                            "used": 3,
                            "limit": 50,
                            "remaining": 47,
                        },
                        "is_free_tier": False,
                        "label": "JobHunt Key",
                    }
                },
            )
        if request.url.path.endswith("/api/v1/credits"):
            return httpx.Response(
                200,
                json={"data": {"total_credits": 10.0, "total_usage": 2.35}},
            )
        return httpx.Response(404)

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **_kw: real_async_client(transport=httpx.MockTransport(_handler)),
    )

    credits = asyncio.run(fetch_openrouter_key_usage("sk-or-test-key"))
    assert credits is not None
    assert credits.limit_remaining_usd == 49.5
    assert credits.limit_reset == "daily"
    assert credits.total_credits_usd == 10.0
    assert credits.account_balance_usd == 7.65
    assert credits.free_requests_used == 3
    assert credits.free_requests_limit == 50
    assert credits.free_requests_remaining == 47
    assert credits.usage_daily_usd == 0.01


def test_fetch_openrouter_key_usage_omits_balance_when_zero_prepaid_credits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When OpenRouter total_credits == 0, account_balance_usd stays None."""

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/api/v1/key"):
            return httpx.Response(
                200,
                json={
                    "data": {
                        "usage": 0.0024,
                        "limit": 50.0,
                        "limit_remaining": 49.9976,
                        "limit_reset": "daily",
                        "free_model_daily_requests": {
                            "used": 0,
                            "limit": 50,
                            "remaining": 50,
                        },
                        "is_free_tier": True,
                    }
                },
            )
        if request.url.path.endswith("/api/v1/credits"):
            return httpx.Response(
                200,
                json={"data": {"total_credits": 0, "total_usage": 0.0024}},
            )
        return httpx.Response(404)

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **_kw: real_async_client(transport=httpx.MockTransport(_handler)),
    )

    credits = asyncio.run(fetch_openrouter_key_usage("sk-or-test-key"))
    assert credits is not None
    assert credits.total_credits_usd == 0.0
    assert credits.account_balance_usd is None
    assert credits.free_requests_remaining == 50
    assert credits.free_requests_limit == 50


def test_matching_usage_endpoint_returns_periods_models_and_live_credits(
    tmp_path: Path,
) -> None:
    """GET /api/matching/usage returns configured model, live sync, and credits."""
    db_path = tmp_path / "usage_route.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    repo.record_token_usage(
        "google/gemini-2.5-flash", 2200, 440, 0.0, cached_tokens=1200
    )

    app = create_app(repository=repo)
    app.state.matching_settings_manager.update_settings(
        MatchingSettingsUpdate(
            selected_model="minimax/minimax-m3.1-flash",
            hybrid_mode_enabled=True,
        )
    )

    async def _fake_credits(_api_key: str) -> OpenRouterCreditUsage:
        return OpenRouterCreditUsage(
            usage_usd=1.25,
            usage_daily_usd=0.12,
            usage_weekly_usd=0.45,
            usage_monthly_usd=1.25,
            limit_usd=50.0,
            limit_remaining_usd=48.75,
            limit_reset="daily",
            account_balance_usd=8.75,
            total_credits_usd=10.0,
            free_requests_used=2,
            free_requests_limit=50,
            free_requests_remaining=48,
            is_free_tier=False,
            label="JobHunt Key",
        )

    app.state.openrouter_usage_fetcher = _fake_credits
    client = TestClient(app)

    res = client.get("/api/matching/usage")
    assert res.status_code == HTTPStatus.OK
    data = res.json()
    assert data["daily"]["input_tokens"] == 2200
    assert data["daily"]["cached_tokens"] == 1200
    assert data["daily"]["output_tokens"] == 440
    assert data["daily"]["total_tokens"] == 2640
    assert data["daily"]["cost_usd"] == 0.12
    assert len(data["daily"]["by_model"]) == 1
    assert data["daily"]["by_model"][0]["cached_tokens"] == 1200
    assert data["daily"]["by_model"][0]["is_free"] is False
    assert data["monthly"]["cost_usd"] == 1.25
    assert data["yearly"]["cost_usd"] == 1.25
    assert data["selected_model"] == "minimax/minimax-m3.1-flash"
    assert data["hybrid_mode_enabled"] is True
    assert data["last_model"] == "google/gemini-2.5-flash"
    assert data["synced_at"]
    assert data["openrouter_credits"]["limit_remaining_usd"] == 48.75
    assert data["openrouter_credits"]["limit_reset"] == "daily"
    assert data["openrouter_credits"]["account_balance_usd"] == 8.75
    assert data["openrouter_credits"]["free_requests_remaining"] == 48
    assert data["openrouter_credits"]["free_requests_limit"] == 50

    # Local recorded cost takes precedence and survives offline key lookup
    repo.record_token_usage(
        "deepseek/deepseek-chat", 1000, 200, 0.05, cached_tokens=500
    )

    async def _offline_credits(_api_key: str) -> None:
        return None

    app.state.openrouter_usage_fetcher = _offline_credits
    offline = client.get("/api/matching/usage")
    assert offline.status_code == HTTPStatus.OK
    off_json = offline.json()
    assert off_json["openrouter_credits"] is None
    assert off_json["daily"]["input_tokens"] == 3200
    assert off_json["daily"]["cached_tokens"] == 1700
    assert off_json["daily"]["cost_usd"] == 0.05
    assert len(off_json["daily"]["by_model"]) == 2


def test_free_only_period_never_inherits_key_fallback_cost(tmp_path: Path) -> None:
    """Windows with zero paid models never inject key-wide USD spend."""
    db_path = tmp_path / "free_only_usage.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    repo.record_token_usage(
        "qwen/qwen3-next-80b-a3b-instruct:free", 1800, 320, 0.0, cached_tokens=0
    )

    app = create_app(repository=repo)

    async def _fake_credits(_api_key: str) -> OpenRouterCreditUsage:
        return OpenRouterCreditUsage(
            usage_usd=4.5,
            usage_daily_usd=1.25,
            usage_weekly_usd=2.0,
            usage_monthly_usd=4.5,
            limit_usd=50.0,
            limit_remaining_usd=45.5,
            account_balance_usd=5.5,
            is_free_tier=False,
        )

    app.state.openrouter_usage_fetcher = _fake_credits
    client = TestClient(app)

    res = client.get("/api/matching/usage")
    assert res.status_code == HTTPStatus.OK
    data = res.json()
    assert data["daily"]["requests"] == 1
    assert data["daily"]["cost_usd"] == 0.0
    assert data["monthly"]["cost_usd"] == 0.0
