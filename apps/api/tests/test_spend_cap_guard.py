"""Tests for hard paid spend cap, custom budgets, and free-only jitter/retry."""

import asyncio
import json
from datetime import UTC, datetime
from http import HTTPStatus
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import HttpUrl

from jobhunt_api.api.app import create_app
from jobhunt_api.modules.collection.contracts import (
    DiscoveredJobPosting,
    JobSourceName,
    build_job_identifier,
)
from jobhunt_api.modules.collection.storage import JobHuntRepository, init_database
from jobhunt_api.modules.matching import (
    PAID_SPEND_CAP_USD,
    FreeTierRateLimiter,
    HybridModelRouter,
    JobMatchEvaluationResult,
    JobMatchingBatchEngine,
    JobMatchTarget,
    MatchingEngineConfig,
    MatchingSettingsManager,
    MatchingSettingsUpdate,
    OpenRouterDailyLimitError,
    OpenRouterEvaluator,
    PaidSpendGuard,
    ResumeEvaluation,
)
from jobhunt_api.modules.matching.adapters.openrouter_usage import (
    OpenRouterCreditUsage,
)
from jobhunt_api.modules.matching.contracts import ExperienceVerdict
from jobhunt_api.modules.resumes import ResumeDetail, ResumeStorageManager


def _sample_target(job_id: str = "job:cap:1") -> JobMatchTarget:
    return JobMatchTarget(
        job_id=job_id,
        role="Senior Python Backend Engineer",
        company="Acme Corp",
        location="Remote",
        description=(
            "Seeking Senior Python Engineer with FastAPI, SQLite, and async APIs."
        ),
    )


def _sample_resume() -> ResumeDetail:
    return ResumeDetail(
        slot=1,
        custom_name="Backend Python",
        years_of_experience=5.0,
        file_name="backend.md",
        raw_markdown="# Experience\n5 years Python, FastAPI, SQLite.",
        char_count=46,
        created_at="2026-11-20T00:00:00Z",
        updated_at="2026-11-20T00:00:00Z",
    )


def _valid_eval_json(score: int = 85) -> str:
    return JobMatchEvaluationResult(
        evaluations=(
            ResumeEvaluation(
                slot=1,
                custom_name="Backend Python",
                years_of_experience=5.0,
                score=score,
                experience_verdict=ExperienceVerdict.MEETS,
                matching_skills=["Python", "FastAPI"],
                gap_skills=[],
                reasoning="Strong backend match.",
            ),
        ),
        best_slot=1,
        best_resume_name="Backend Python",
        highest_score=score,
        experience_required_range="3 - 5 Years",
        key_match_summary="Strong backend match.",
        top_matching_skills=["Python", "FastAPI"],
        critical_gaps=[],
        salary_estimate="$120k - $150k",
        interview_prep_topics=["FastAPI internals"],
        interview_rounds=[],
        referral_message="Hi team, interested in this role.",
    ).model_dump_json()


def _seed_jobs(repo: JobHuntRepository, count: int) -> list[str]:
    jobs = []
    for i in range(count):
        url = f"https://www.linkedin.com/jobs/view/cap-test-{i}"
        jid = build_job_identifier(JobSourceName.LINKEDIN, url)
        jobs.append(
            DiscoveredJobPosting(
                job_id=jid,
                source=JobSourceName.LINKEDIN,
                role=f"Backend Engineer #{i}",
                company="Cap Test Co",
                location="Remote",
                job_link=HttpUrl(url),
                description=(
                    f"Job #{i} description with Python, FastAPI, SQLite, "
                    "and REST architecture."
                ),
                collected_at=datetime.now(UTC),
            )
        )
    repo.save_jobs(jobs)
    return [j.job_id for j in jobs]


@pytest.mark.anyio
async def test_spend_cap_blocks_paid_fallback_when_free_pool_exhausted() -> None:
    """At >= $10 spend, Hybrid retries never fall back to Paid on 429 exhaustion."""
    called_models: list[str] = []
    spend = {"usd": PAID_SPEND_CAP_USD}

    def _handler(request: httpx.Request) -> httpx.Response:
        model = json.loads(request.content.decode("utf-8"))["model"]
        called_models.append(model)
        if model.endswith(":free") or model == "openrouter/free":
            return httpx.Response(
                429, json={"error": {"message": "Daily limit reached"}}
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": _valid_eval_json(90)}}],
                "usage": {"prompt_tokens": 500, "completion_tokens": 100, "cost": 0.05},
            },
        )

    guard = PaidSpendGuard(lambda: spend["usd"])
    router = HybridModelRouter(
        paid_model="minimax/minimax-m3.1-flash",
        free_models=["m1:free", "m2:free", "openrouter/free"],
    )
    limiter = FreeTierRateLimiter(min_spacing_seconds=0.0)

    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
        evaluator = OpenRouterEvaluator(
            api_key="sk-or-test",
            selected_model="minimax/minimax-m3.1-flash",
            client=client,
        )
        evaluator.attach_hybrid_router(router, rate_limiter=limiter)
        evaluator.attach_spend_guard(
            guard, free_models=["m1:free", "m2:free", "openrouter/free"]
        )
        with pytest.raises(OpenRouterDailyLimitError, match=r"\$10\.00"):
            await evaluator.evaluate_job(_sample_target(), [_sample_resume()])

    assert "minimax/minimax-m3.1-flash" not in called_models
    assert called_models == ["m1:free"]


@pytest.mark.anyio
async def test_spend_cap_mid_batch_transitions_direct_paid_to_free_only(
    tmp_path: Path,
) -> None:
    """Crossing $10 mid-batch switches subsequent jobs strictly to :free models."""
    db_file = tmp_path / "mid_batch_cap.db"
    init_database(db_file)
    repo = JobHuntRepository(db_file)
    repo.record_token_usage("deepseek/deepseek-chat", 1000, 200, 9.995, cached_tokens=0)

    resume_mgr = ResumeStorageManager(db_file, tmp_path / "resumes")
    resume_mgr.save_resume(1, "Backend", "# Python FastAPI", 5.0)
    _seed_jobs(repo, count=2)

    settings_mgr = MatchingSettingsManager(tmp_path / "settings.json")
    settings_mgr.update_settings(
        MatchingSettingsUpdate(
            openrouter_api_key="sk-or-test-key",
            selected_model="deepseek/deepseek-chat",
            hybrid_mode_enabled=False,
            concurrency=1,
        )
    )

    called_models: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        model = json.loads(request.content.decode("utf-8"))["model"]
        called_models.append(model)
        cost = 0.0 if model.endswith(":free") or model == "openrouter/free" else 0.008
        return httpx.Response(
            200,
            json={
                "model": model,
                "choices": [{"message": {"content": _valid_eval_json(88)}}],
                "usage": {
                    "prompt_tokens": 900,
                    "completion_tokens": 150,
                    "cost": cost,
                },
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
        evaluator = OpenRouterEvaluator(
            api_key="sk-or-test-key",
            selected_model="deepseek/deepseek-chat",
            client=client,
        )
        evaluator._free_limiter = FreeTierRateLimiter(min_spacing_seconds=0.0)
        engine = JobMatchingBatchEngine(
            repo,
            resume_mgr,
            evaluator=evaluator,
            config=MatchingEngineConfig(settings_manager=settings_mgr, concurrency=1),
        )
        engine.set_live_free_models_provider(
            lambda: ["qwen/qwen3-next:free", "openrouter/free"]
        )
        report = await engine.run_batch(limit=2)

    assert report.approved_count == 2
    assert called_models == ["deepseek/deepseek-chat", "qwen/qwen3-next:free"]
    assert engine.spend_guard.is_free_only_locked() is True
    assert repo.get_token_usage().all_time.cost_usd == pytest.approx(10.003)


@pytest.mark.anyio
async def test_spend_cap_forces_free_only_from_start_even_when_direct_mode(
    tmp_path: Path,
) -> None:
    """When SQLite spend is already >= $10, Direct Paid config never fires paid HTTP."""
    db_file = tmp_path / "pre_capped.db"
    init_database(db_file)
    repo = JobHuntRepository(db_file)
    repo.record_token_usage("minimax/minimax-m3.1-flash", 5000, 800, 10.25)

    called_models: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        model = json.loads(request.content.decode("utf-8"))["model"]
        called_models.append(model)
        return httpx.Response(
            200,
            json={
                "model": "qwen/qwen-live:free",
                "choices": [{"message": {"content": _valid_eval_json(82)}}],
                "usage": {"prompt_tokens": 700, "completion_tokens": 120, "cost": 0.0},
            },
        )

    guard = PaidSpendGuard(lambda: repo.get_token_usage().all_time.cost_usd)
    limiter = FreeTierRateLimiter(min_spacing_seconds=0.0)
    logs: list[tuple[str, str]] = []

    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
        evaluator = OpenRouterEvaluator(
            api_key="sk-or-test-key",
            selected_model="minimax/minimax-m3.1-flash",
            client=client,
            log_emitter=lambda lvl, msg: logs.append((lvl, msg)),
        )
        evaluator._free_limiter = limiter
        evaluator._transport.set_rate_limiter(limiter)
        evaluator.attach_spend_guard(
            guard, free_models=["qwen/qwen-live:free", "openrouter/free"]
        )
        res = await evaluator.evaluate_job(_sample_target(), [_sample_resume()])

    assert res.model_used == "qwen/qwen-live:free"
    assert called_models == ["qwen/qwen-live:free"]
    assert any("Paid spend cap ($10.00) reached" in msg for _, msg in logs)


def test_matching_usage_endpoint_exposes_spend_cap_lock_and_syncs_engine(
    tmp_path: Path,
) -> None:
    """GET /api/matching/usage reports $10 lock state and syncs engine spend_guard."""
    db_path = tmp_path / "usage_cap.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    repo.record_token_usage("deepseek/deepseek-chat", 1000, 200, 2.0)

    app = create_app(repository=repo)

    async def _remote_over_cap(_api_key: str) -> OpenRouterCreditUsage:
        return OpenRouterCreditUsage(
            usage_usd=10.5,
            usage_daily_usd=1.0,
            usage_weekly_usd=3.0,
            usage_monthly_usd=10.5,
            limit_usd=50.0,
            limit_remaining_usd=39.5,
            limit_reset="daily",
            is_free_tier=False,
        )

    app.state.openrouter_usage_fetcher = _remote_over_cap
    client = TestClient(app)

    res = client.get("/api/matching/usage")
    assert res.status_code == HTTPStatus.OK
    data = res.json()
    assert data["paid_spend_cap_usd"] == 10.0
    assert data["lifetime_spend_usd"] == 10.5
    assert data["free_only_locked"] is True
    assert data["spend_cap_locked"] is True
    assert data["manual_free_only"] is False
    assert app.state.matching_batch_engine.spend_guard.is_free_only_locked() is True


def test_manual_unlock_persists_baselines_does_not_auto_unlock_and_relocks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Manual unlock resets cycle spend across restarts; top-ups never auto-unlock."""
    monkeypatch.setenv("JOBHUNT_DATA_DIR", str(tmp_path / "app_data"))
    db_path = tmp_path / "unlock_cycle.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    repo.record_token_usage("deepseek/deepseek-chat", 2000, 400, 10.2)

    remote_state = {"usage": 10.4, "balance": 0.10, "credits": 10.5}

    async def _remote_fetcher(_api_key: str) -> OpenRouterCreditUsage:
        return OpenRouterCreditUsage(
            usage_usd=remote_state["usage"],
            usage_daily_usd=1.0,
            usage_weekly_usd=4.0,
            usage_monthly_usd=remote_state["usage"],
            account_balance_usd=remote_state["balance"],
            total_credits_usd=remote_state["credits"],
            is_free_tier=False,
        )

    app = create_app(repository=repo)
    app.state.openrouter_usage_fetcher = _remote_fetcher
    app.state.matching_settings_manager.update_settings(
        MatchingSettingsUpdate(openrouter_api_key="sk-or-v1-test-key-1234")
    )
    client = TestClient(app)

    # Top up credits BEFORE unlocking: must NOT auto-unlock
    remote_state["balance"] = 10.0
    remote_state["credits"] = 20.5
    locked_res = client.get("/api/matching/usage").json()
    assert locked_res["free_only_locked"] is True
    assert locked_res["cycle_spend_usd"] == pytest.approx(10.4)

    # 409 Conflict if matching batch is running
    app.state.matching_batch_engine._is_running = True
    conflict_res = client.post("/api/matching/usage/unlock-budget")
    assert conflict_res.status_code == HTTPStatus.CONFLICT
    app.state.matching_batch_engine._is_running = False

    # Manual unlock resets cycle spend and unlocks
    unlocked = client.post("/api/matching/usage/unlock-budget")
    assert unlocked.status_code == HTTPStatus.OK
    u_data = unlocked.json()
    assert u_data["free_only_locked"] is False
    assert u_data["cycle_spend_usd"] == 0.0
    assert u_data["cycle_remaining_usd"] == 10.0
    assert u_data["spend_baseline_usd"] == pytest.approx(10.2)
    assert u_data["lifetime_spend_usd"] == pytest.approx(10.4)
    assert u_data["budget_unlocked_at"] is not None

    # Persists across fresh app reload
    reloaded_app = create_app(repository=repo)
    reloaded_app.state.openrouter_usage_fetcher = _remote_fetcher
    reloaded_client = TestClient(reloaded_app)
    after_reload = reloaded_client.get("/api/matching/usage").json()
    assert after_reload["free_only_locked"] is False
    assert after_reload["cycle_spend_usd"] == 0.0

    # Spending another $10.00 in the new cycle re-locks
    repo.record_token_usage("deepseek/deepseek-chat", 5000, 1000, 10.0)
    relocked = reloaded_client.get("/api/matching/usage").json()
    assert relocked["free_only_locked"] is True
    assert relocked["cycle_spend_usd"] == pytest.approx(10.0)
    assert relocked["cycle_remaining_usd"] == 0.0


def test_switching_api_key_resets_spend_baselines_and_floor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Replacing OpenRouter API key resets cycle baseline and clears remote floor."""
    monkeypatch.setenv("JOBHUNT_DATA_DIR", str(tmp_path / "key_switch_data"))
    db_path = tmp_path / "key_switch.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    repo.record_token_usage("deepseek/deepseek-chat", 3000, 500, 11.5)

    app = create_app(repository=repo)
    app.state.matching_settings_manager.update_settings(
        MatchingSettingsUpdate(openrouter_api_key="sk-or-v1-old-key-111111")
    )
    engine = app.state.matching_batch_engine
    engine.spend_guard.set_external_floor(12.0)
    assert engine.spend_guard.is_free_only_locked() is True

    client = TestClient(app)
    # Sending masked key does NOT reset baselines
    client.post(
        "/api/matching/settings",
        json={"openrouter_api_key": "sk-or-v1-****************1111", "concurrency": 8},
    )
    assert engine.spend_guard.is_free_only_locked() is True

    # Clearing and re-entering the exact same key does NOT bypass cap
    client.post("/api/matching/settings", json={"clear_api_key": True})
    same_res = client.post(
        "/api/matching/settings",
        json={"openrouter_api_key": "sk-or-v1-old-key-111111"},
    )
    assert same_res.status_code == HTTPStatus.OK
    assert same_res.json()["spend_baseline_usd"] == 0.0
    assert engine.spend_guard.is_free_only_locked() is True

    # Switching to a genuinely different key resets cycle baseline and remote floor
    res = client.post(
        "/api/matching/settings",
        json={"openrouter_api_key": "sk-or-v1-brand-new-key-9999"},
    )
    assert res.status_code == HTTPStatus.OK
    body = res.json()
    assert body["spend_baseline_usd"] == pytest.approx(11.5)
    assert body["remote_spend_baseline_usd"] == 0.0
    assert engine.spend_guard.external_floor_usd == 0.0
    assert engine.spend_guard.current_spend_usd() == 0.0
    assert engine.spend_guard.is_free_only_locked() is False


def test_startup_concurrency_clamps_on_lock_and_near_cap_preserving_saved_target(
    tmp_path: Path,
) -> None:
    """Locked clamps concurrency 10->3 and near-cap clamps 10->1."""
    db_file = tmp_path / "conc_clamp.db"
    init_database(db_file)
    repo = JobHuntRepository(db_file)
    resume_mgr = ResumeStorageManager(db_file, tmp_path / "resumes")
    settings_mgr = MatchingSettingsManager(
        tmp_path / "settings.json",
        spend_reader=lambda: float(repo.get_token_usage().all_time.cost_usd),
    )
    settings_mgr.update_settings(
        MatchingSettingsUpdate(
            openrouter_api_key="sk-or-v1-conc-test-1234",
            selected_model="deepseek/deepseek-chat",
            hybrid_mode_enabled=False,
            concurrency=10,
        )
    )
    engine = JobMatchingBatchEngine(
        repo,
        resume_mgr,
        config=MatchingEngineConfig(settings_manager=settings_mgr),
    )

    # Near cap ($9.98 spent, < $0.05 remaining) clamps Direct concurrency 10 -> 1
    repo.record_token_usage("deepseek/deepseek-chat", 1000, 100, 9.98)
    _, conc_near, _, _, note_near = engine._resolve_runtime_evaluator()
    assert conc_near == 1
    assert "throttled from 10" in note_near

    # Locked (>= $10.00 spent) clamps runtime concurrency 10 -> 3, preserving saved 10
    repo.record_token_usage("deepseek/deepseek-chat", 1000, 100, 0.05)
    _, conc_locked, _, _, note_locked = engine._resolve_runtime_evaluator()
    assert conc_locked == 3
    assert "capped from 10" in note_locked
    assert settings_mgr.get_settings().concurrency == 10


@pytest.mark.anyio
async def test_mid_batch_near_cap_serializes_paid_and_caps_free_semaphore(
    tmp_path: Path,
) -> None:
    """Near-cap serializes paid HTTP (<=1) and mid-batch :free semaphore caps <=3."""
    db_file = tmp_path / "near_cap_parallel.db"
    init_database(db_file)
    repo = JobHuntRepository(db_file)
    repo.record_token_usage("deepseek/deepseek-chat", 1000, 200, 9.96)

    resume_mgr = ResumeStorageManager(db_file, tmp_path / "resumes")
    resume_mgr.save_resume(1, "Backend", "# Python FastAPI SQLite", 5.0)
    _seed_jobs(repo, count=7)

    settings_mgr = MatchingSettingsManager(
        tmp_path / "settings.json",
        spend_reader=lambda: float(repo.get_token_usage().all_time.cost_usd),
    )
    settings_mgr.update_settings(
        MatchingSettingsUpdate(
            openrouter_api_key="sk-or-test-key-parallel",
            selected_model="deepseek/deepseek-chat",
            hybrid_mode_enabled=False,
            concurrency=6,
        )
    )

    active_paid = 0
    max_active_paid = 0
    active_free = 0
    max_active_free = 0
    paid_calls = 0
    free_calls = 0

    async def _async_handler(request: httpx.Request) -> httpx.Response:
        nonlocal active_paid, max_active_paid, active_free, max_active_free
        nonlocal paid_calls, free_calls
        model = json.loads(request.content.decode("utf-8"))["model"]
        is_free = model.endswith(":free") or model == "openrouter/free"
        if is_free:
            free_calls += 1
            active_free += 1
            max_active_free = max(max_active_free, active_free)
            try:
                await asyncio.sleep(0.03)
                return httpx.Response(
                    200,
                    json={
                        "model": model,
                        "choices": [{"message": {"content": _valid_eval_json(86)}}],
                        "usage": {
                            "prompt_tokens": 400,
                            "completion_tokens": 80,
                            "cost": 0.0,
                        },
                    },
                )
            finally:
                active_free -= 1

        paid_calls += 1
        active_paid += 1
        max_active_paid = max(max_active_paid, active_paid)
        try:
            await asyncio.sleep(0.02)
            return httpx.Response(
                200,
                json={
                    "model": model,
                    "choices": [{"message": {"content": _valid_eval_json(86)}}],
                    "usage": {
                        "prompt_tokens": 400,
                        "completion_tokens": 80,
                        "cost": 0.015,
                    },
                },
            )
        finally:
            active_paid -= 1

    async with httpx.AsyncClient(transport=httpx.MockTransport(_async_handler)) as cli:
        evaluator = OpenRouterEvaluator(
            api_key="sk-or-test-key-parallel",
            selected_model="deepseek/deepseek-chat",
            client=cli,
        )
        evaluator._free_limiter = FreeTierRateLimiter(min_spacing_seconds=0.0)
        evaluator._transport.set_rate_limiter(evaluator._free_limiter)

        engine = JobMatchingBatchEngine(
            repo,
            resume_mgr,
            evaluator=evaluator,
            config=MatchingEngineConfig(settings_manager=settings_mgr, concurrency=6),
        )
        guard = engine.spend_guard
        evaluator.attach_usage_recorder(engine._record_token_usage)
        evaluator.attach_spend_guard(
            guard, free_models=["qwen/qwen3-next:free", "openrouter/free"]
        )
        outcomes = await engine._execute_jobs_with_warmup(
            repo.get_pending_ai_jobs(),
            resume_mgr.get_all_resumes(),
            evaluator,
            concurrency=6,
            threshold=70,
        )

    assert outcomes == ["APPROVED"] * 7
    assert paid_calls == 3
    assert free_calls == 4
    assert max_active_paid == 1
    assert max_active_free <= 3
    assert guard.is_free_only_locked() is True


@pytest.mark.anyio
async def test_hybrid_mid_batch_cap_transition_switches_paid_fallback_to_free(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "hybrid_mid_cap.db"
    init_database(db_file)
    repo = JobHuntRepository(db_file)
    repo.record_token_usage("deepseek/deepseek-chat", 1000, 200, 9.99)

    resume_mgr = ResumeStorageManager(db_file, tmp_path / "resumes")
    resume_mgr.save_resume(1, "Backend", "# Python FastAPI", 5.0)
    _seed_jobs(repo, count=2)

    settings_mgr = MatchingSettingsManager(
        tmp_path / "settings.json",
        spend_reader=lambda: float(repo.get_token_usage().all_time.cost_usd),
    )
    settings_mgr.update_settings(
        MatchingSettingsUpdate(
            openrouter_api_key="sk-or-hybrid-cap",
            selected_model="deepseek/deepseek-chat",
            hybrid_mode_enabled=True,
        )
    )

    called: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        model = json.loads(request.content.decode("utf-8"))["model"]
        called.append(model)
        cost = 0.0 if model.endswith(":free") or model == "openrouter/free" else 0.02
        return httpx.Response(
            200,
            json={
                "model": model,
                "choices": [{"message": {"content": _valid_eval_json(84)}}],
                "usage": {"prompt_tokens": 300, "completion_tokens": 60, "cost": cost},
            },
        )

    router = HybridModelRouter(
        paid_model="deepseek/deepseek-chat",
        free_models=["qwen/qwen-hybrid:free", "openrouter/free"],
    )
    router.mark_daily_limit_exhausted()
    limiter = FreeTierRateLimiter(min_spacing_seconds=0.0)

    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as cli:
        evaluator = OpenRouterEvaluator(
            api_key="sk-or-hybrid-cap",
            selected_model="deepseek/deepseek-chat",
            client=cli,
        )
        evaluator.attach_hybrid_router(router, rate_limiter=limiter)
        engine = JobMatchingBatchEngine(
            repo,
            resume_mgr,
            evaluator=evaluator,
            config=MatchingEngineConfig(settings_manager=settings_mgr),
        )
        engine._hybrid_router = router
        engine._router_signature = (
            "deepseek/deepseek-chat",
            "openrouter/free",
            ("qwen/qwen-hybrid:free", "openrouter/free"),
        )
        engine.set_live_free_models_provider(
            lambda: ["qwen/qwen-hybrid:free", "openrouter/free"]
        )
        report = await engine.run_batch(limit=2)

    assert report.approved_count == 2
    assert called == ["deepseek/deepseek-chat", "qwen/qwen-hybrid:free"]
    assert engine.spend_guard.is_spend_cap_locked() is True


def test_manual_free_only_stops_paid_models_via_settings_and_toggle_endpoint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JOBHUNT_DATA_DIR", str(tmp_path / "manual_free_data"))
    db_path = tmp_path / "manual_free.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    app = create_app(repository=repo)
    client = TestClient(app)

    client.post(
        "/api/matching/settings",
        json={
            "openrouter_api_key": "sk-or-v1-manual-test-1234",
            "selected_model": "deepseek/deepseek-chat",
            "hybrid_mode_enabled": False,
            "concurrency": 8,
        },
    )

    # Toggle manual Free-Only ON even while batch is running
    app.state.matching_batch_engine._is_running = True
    on_res = client.post(
        "/api/matching/usage/free-only", json={"manual_free_only": True}
    )
    assert on_res.status_code == HTTPStatus.OK
    on_data = on_res.json()
    assert on_data["manual_free_only"] is True
    assert on_data["spend_cap_locked"] is False
    assert on_data["free_only_locked"] is True

    # Cannot re-enable paid models while batch is running
    conflict = client.post(
        "/api/matching/usage/free-only", json={"manual_free_only": False}
    )
    assert conflict.status_code == HTTPStatus.CONFLICT
    app.state.matching_batch_engine._is_running = False

    engine = app.state.matching_batch_engine
    assert engine.spend_guard.is_manual_free_only() is True
    assert engine.spend_guard.is_free_only_locked() is True
    _, eff_conc, _, label, note = engine._resolve_runtime_evaluator()
    assert eff_conc == 3
    assert label == "free-only(manual)"
    assert "manual free-only mode" in note

    # Saved model & concurrency are preserved after disabling manual lock
    off_res = client.post(
        "/api/matching/usage/free-only", json={"manual_free_only": False}
    )
    assert off_res.status_code == HTTPStatus.OK
    assert off_res.json()["manual_free_only"] is False
    assert off_res.json()["free_only_locked"] is False
    pub_settings = client.get("/api/matching/settings").json()
    assert pub_settings["selected_model"] == "deepseek/deepseek-chat"
    assert pub_settings["concurrency"] == 8
    assert pub_settings["manual_free_only"] is False


def test_persisted_remote_floor_survives_restart_before_usage_endpoint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JOBHUNT_DATA_DIR", str(tmp_path / "persist_floor_data"))
    db_path = tmp_path / "persist_floor.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    repo.record_token_usage("deepseek/deepseek-chat", 1000, 100, 1.0)

    async def _remote_high(_api_key: str) -> OpenRouterCreditUsage:
        return OpenRouterCreditUsage(
            usage_usd=10.75,
            usage_daily_usd=10.75,
            usage_weekly_usd=10.75,
            usage_monthly_usd=10.75,
            is_free_tier=False,
        )

    app1 = create_app(repository=repo)
    app1.state.openrouter_usage_fetcher = _remote_high
    TestClient(app1).get("/api/matching/usage")

    # Restart app: without calling /usage, guard already knows remote spend >= $10
    app2 = create_app(repository=repo)
    guard2 = app2.state.matching_batch_engine.spend_guard
    assert guard2.external_floor_usd == pytest.approx(10.75)
    assert guard2.is_free_only_locked() is True


def test_custom_paid_budget_cap_persists_locks_and_unlocks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """User-chosen paid spend cap enforces lock at custom threshold and unlocks."""
    monkeypatch.setenv("JOBHUNT_DATA_DIR", str(tmp_path / "custom_cap_data"))
    db_path = tmp_path / "custom_cap.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    app = create_app(repository=repo)
    client = TestClient(app)

    # Set custom $2.00 paid spend budget
    saved = client.post(
        "/api/matching/settings",
        json={
            "openrouter_api_key": "sk-or-v1-custom-cap-1234",
            "paid_spend_cap_usd": 2.0,
        },
    )
    assert saved.status_code == HTTPStatus.OK
    assert saved.json()["paid_spend_cap_usd"] == 2.0

    # Spending $1.50 stays unlocked ($0.50 left); crossing $2.00 locks to :free
    repo.record_token_usage("deepseek/deepseek-chat", 1000, 200, 1.5)
    under = client.get("/api/matching/usage").json()
    assert under["spend_cap_locked"] is False
    assert under["cycle_remaining_usd"] == pytest.approx(0.5)

    repo.record_token_usage("deepseek/deepseek-chat", 1000, 200, 0.55)
    locked = client.get("/api/matching/usage").json()
    assert locked["paid_spend_cap_usd"] == 2.0
    assert locked["spend_cap_locked"] is True
    assert locked["free_only_locked"] is True
    assert app.state.matching_batch_engine.spend_guard.is_free_only_locked() is True

    # Manual unlock starts another $2.00 cycle
    unlocked = client.post("/api/matching/usage/unlock-budget").json()
    assert unlocked["spend_cap_locked"] is False
    assert unlocked["cycle_remaining_usd"] == 2.0


@pytest.mark.anyio
async def test_free_only_rate_limit_retries_with_jitter_and_succeeds() -> None:
    """In Free-Only mode, transient 429s trigger jittered backoff and retry."""
    calls: list[str] = []
    sleeps: list[float] = []

    async def _fast_sleep(sec: float) -> None:
        sleeps.append(sec)

    def _handler(request: httpx.Request) -> httpx.Response:
        model = json.loads(request.content.decode("utf-8"))["model"]
        calls.append(model)
        if len(calls) <= 3:
            return httpx.Response(
                429,
                headers={"Retry-After": "4.0"},
                json={"error": {"message": "Rate limit exceeded (RPM)"}},
            )
        return httpx.Response(
            200,
            json={
                "model": model,
                "choices": [{"message": {"content": _valid_eval_json(91)}}],
                "usage": {"prompt_tokens": 300, "completion_tokens": 50, "cost": 0.0},
            },
        )

    guard = PaidSpendGuard(lambda: 0.0, manual_lock_fn=lambda: True)
    limiter = FreeTierRateLimiter(
        min_spacing_seconds=1.0,
        jitter_seconds=0.5,
        clock=lambda: 10.0,
        sleeper=_fast_sleep,
    )

    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as cli:
        evaluator = OpenRouterEvaluator(
            api_key="sk-or-test-free-retry",
            selected_model="deepseek/deepseek-chat",
            client=cli,
        )
        evaluator._free_limiter = limiter
        evaluator._transport.set_rate_limiter(limiter)
        evaluator.attach_spend_guard(
            guard, free_models=["f1:free", "f2:free", "openrouter/free"]
        )
        with patch("asyncio.sleep", new_callable=AsyncMock) as pool_sleep:
            res = await evaluator.evaluate_job(_sample_target(), [_sample_resume()])

    assert res.highest_score == 91
    assert len(calls) == 4
    assert pool_sleep.await_count == 1
    assert pool_sleep.await_args is not None
    wait_arg = pool_sleep.await_args.args[0]
    assert 4.5 <= wait_arg <= 6.5
