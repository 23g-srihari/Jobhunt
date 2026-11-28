"""Edge-case tests for Hybrid Free/Paid routing, 20-RPM pacing, and KV caching."""

import asyncio
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from pydantic import HttpUrl

from jobhunt_api.modules.collection.contracts import (
    DiscoveredJobPosting,
    JobSourceName,
    build_job_identifier,
)
from jobhunt_api.modules.collection.storage import JobHuntRepository, init_database
from jobhunt_api.modules.matching import (
    HYBRID_DEFAULT_CONCURRENCY,
    FreeTierRateLimiter,
    HybridModelRouter,
    JobMatchEvaluationResult,
    JobMatchEvaluator,
    JobMatchingBatchEngine,
    JobMatchTarget,
    MatchingEngineConfig,
    MatchingSettingsManager,
    MatchingSettingsUpdate,
    OpenRouterAuthenticationError,
    OpenRouterCreditExhaustedError,
    OpenRouterEvaluator,
    OpenRouterModelUnavailableError,
    ResumeEvaluation,
    build_free_model_pool,
    rank_free_model_ids,
)
from jobhunt_api.modules.matching.contracts import ExperienceVerdict
from jobhunt_api.modules.resumes import ResumeDetail, ResumeStorageManager


def _tier(router: HybridModelRouter) -> str:
    return router.active_tier


def _sample_target(job_id: str = "job:1", description: str = "") -> JobMatchTarget:
    desc = description or (
        "Looking for a Senior Python Backend Engineer with FastAPI, SQLite, "
        "distributed task queues, and cloud observability skills."
    )
    return JobMatchTarget(
        job_id=job_id,
        role="Senior Python Engineer",
        company="Acme Systems",
        location="Bengaluru",
        description=desc,
    )


def _sample_resume() -> ResumeDetail:
    return ResumeDetail(
        slot=1,
        custom_name="Backend Python",
        years_of_experience=4.0,
        file_name="backend.md",
        raw_markdown="# Experience\n4 years Python, FastAPI, SQLite, Docker.",
        char_count=55,
        created_at="2026-11-20T00:00:00Z",
        updated_at="2026-11-20T00:00:00Z",
    )


def _valid_eval_json(score: int = 86) -> str:
    return JobMatchEvaluationResult(
        evaluations=(
            ResumeEvaluation(
                slot=1,
                custom_name="Backend Python",
                years_of_experience=4.0,
                score=score,
                experience_verdict=ExperienceVerdict.MEETS,
                matching_skills=["Python", "FastAPI"],
                gap_skills=[],
                reasoning="Direct backend overlap across core services.",
            ),
        ),
        best_slot=1,
        best_resume_name="Backend Python",
        highest_score=score,
        experience_required_range="3 - 5 Years",
        key_match_summary="Strong backend match.",
        top_matching_skills=["Python", "FastAPI"],
        critical_gaps=[],
        salary_estimate="₹ 25 - 35 LPA",
        interview_prep_topics=["FastAPI async internals"],
        interview_rounds=[],
        referral_message="Hi team, reaching out regarding the backend role.",
    ).model_dump_json()


def _seed_jobs(repo: JobHuntRepository, count: int) -> list[str]:
    jobs = []
    for i in range(count):
        url = f"https://www.linkedin.com/jobs/view/hybrid-test-{i}"
        jid = build_job_identifier(JobSourceName.LINKEDIN, url)
        jobs.append(
            DiscoveredJobPosting(
                job_id=jid,
                source=JobSourceName.LINKEDIN,
                role=f"Backend Engineer #{i}",
                company="Test Corp",
                location="Bengaluru",
                job_link=HttpUrl(url),
                description=(
                    f"Full job description #{i} with Python, FastAPI, SQLite, "
                    "and REST architecture experience requirements."
                ),
                collected_at=datetime.now(UTC),
            )
        )
    repo.save_jobs(jobs)
    return [j.job_id for j in jobs]


@pytest.mark.anyio
async def test_free_rate_limiter_enforces_spacing_and_rolling_20_rpm() -> None:
    """Rate limiter enforces sequential min-spacing and rolling 60s window ceiling."""
    clock_state = {"now": 100.0}
    sleeps: list[float] = []

    async def _fake_sleep(sec: float) -> None:
        sleeps.append(round(sec, 3))
        clock_state["now"] += sec

    limiter = FreeTierRateLimiter(
        max_rpm=20,
        min_spacing_seconds=3.1,
        clock=lambda: clock_state["now"],
        sleeper=_fake_sleep,
    )
    for _ in range(4):
        await limiter.acquire()
    assert sleeps == [3.1, 3.1, 3.1]

    # Rolling 20-RPM window ceiling test with 0 spacing
    burst_clock = {"now": 0.0}
    burst_sleeps: list[float] = []

    async def _burst_sleep(sec: float) -> None:
        burst_sleeps.append(round(sec, 3))
        burst_clock["now"] += sec

    burst_limiter = FreeTierRateLimiter(
        max_rpm=20,
        min_spacing_seconds=0.0,
        clock=lambda: burst_clock["now"],
        sleeper=_burst_sleep,
    )
    for _ in range(20):
        await burst_limiter.acquire()
    assert burst_sleeps == []

    # Move clock slightly forward to t=10s; 21st call must wait until t=60s (50.0s)
    burst_clock["now"] = 10.0
    await burst_limiter.acquire()
    assert burst_sleeps == [50.0]
    assert burst_clock["now"] == 60.0


@pytest.mark.anyio
async def test_free_rate_limiter_handles_non_advancing_mock_sleeper() -> None:
    """Non-advancing sleeper never causes infinite re-check loops."""
    sleeps: list[float] = []

    async def _noop_sleep(sec: float) -> None:
        sleeps.append(sec)

    limiter = FreeTierRateLimiter(
        max_rpm=2,
        min_spacing_seconds=2.5,
        clock=lambda: 10.0,
        sleeper=_noop_sleep,
    )
    await limiter.acquire()
    await limiter.acquire()
    assert sleeps == [2.5]


def test_build_free_model_pool_filters_live_catalog_and_deduplicates() -> None:
    """Preferred :free leads live models; cold pool falls back to openrouter/free."""
    pool = build_free_model_pool(
        preferred_free_model="google/gemma-3-27b-it:free",
        live_free_models=[
            "google/gemma-3-27b-it:free",
            "meta-llama/llama-3.3-70b-instruct:free",
            "paid/should-ignore",
            "mistralai/mistral-small:free",
        ],
    )
    assert pool[0] == "google/gemma-3-27b-it:free"
    assert "meta-llama/llama-3.3-70b-instruct:free" in pool
    assert "mistralai/mistral-small:free" in pool
    assert "qwen/qwen3-next-80b-a3b-instruct:free" not in pool
    assert "paid/should-ignore" not in pool
    assert pool[-1] == "openrouter/free"
    assert len(pool) == len(set(pool))

    # Cold/offline pool has zero hardcoded versioned slugs
    cold_pool = build_free_model_pool(preferred_free_model="openrouter/free")
    assert cold_pool == ("openrouter/free",)


def test_rank_free_model_ids_orders_dynamically_without_hardcoded_slugs() -> None:
    """Live free models rank by evaluator capability and context window."""
    ranked = rank_free_model_ids(
        [
            ("meta-llama/llama-guard-4-12b:free", 131072),
            ("vendor/small-experimental:free", 32768),
            ("qwen/qwen-future-next:free", 262144),
            ("deepseek/deepseek-v4:free", 131072),
            ("paid/non-free-model", 1000000),
            ("openrouter/free", 200000),
        ]
    )
    assert ranked[0] == "qwen/qwen-future-next:free"
    assert ranked[1] == "deepseek/deepseek-v4:free"
    assert ranked[2] == "vendor/small-experimental:free"
    assert ranked[-2] == "meta-llama/llama-guard-4-12b:free"
    assert ranked[-1] == "openrouter/free"
    assert "paid/non-free-model" not in ranked


def test_hybrid_router_backoff_single_probe_lock_and_utc_midnight_reset() -> None:
    """Router locks one probe at a time, steps backoff, and resets at 00:00 UTC."""
    now = {"t": 0.0}
    utc_day = {"d": "2026-11-27"}
    router = HybridModelRouter(
        paid_model="deepseek/deepseek-chat",
        free_models=["m1:free", "m2:free", "m3:free", "m4:free"],
        clock=lambda: now["t"],
        utc_date_fn=lambda: utc_day["d"],
    )

    mode, candidates, is_probe = router.plan_attempts()
    assert mode == "FREE"
    assert candidates == ("m1:free", "m2:free", "m3:free")
    assert is_probe is False

    # Cooldown pushes m1 behind m4
    router.mark_free_model_failed("m1:free")
    mode2, candidates2, _ = router.plan_attempts()
    assert mode2 == "FREE"
    assert candidates2 == ("m2:free", "m3:free", "m4:free")

    # Initial pool congestion -> Paid for 600s
    assert router.mark_free_pool_congested(is_probe=False) == 600.0
    assert router.plan_attempts() == ("PAID", ("deepseek/deepseek-chat",), False)

    # Probe unlocks at t=600s; concurrent caller stays on PAID (single-probe lock)
    now["t"] = 600.0
    probe_plan = router.plan_attempts()
    concurrent_plan = router.plan_attempts()
    assert probe_plan[0] == "FREE_PROBE" and probe_plan[2] is True
    assert concurrent_plan == ("PAID", ("deepseek/deepseek-chat",), False)

    # Failed probe steps backoff 600 -> 1200 -> 1800
    assert router.mark_free_pool_congested(is_probe=True) == 1200.0
    now["t"] = 1800.0
    assert router.plan_attempts()[0] == "FREE_PROBE"
    assert router.mark_free_pool_congested(is_probe=True) == 1800.0

    # Successful probe recovers back to FREE and resets backoff
    now["t"] = 3600.0
    assert router.plan_attempts()[0] == "FREE_PROBE"
    assert router.mark_free_success("m3:free", was_probe=True) is True
    assert _tier(router) == "FREE"

    # Daily limit locks until UTC day changes
    locked_day = router.mark_daily_limit_exhausted()
    assert locked_day == "2026-11-27"
    assert _tier(router) == "PAID"
    now["t"] = 99999.0
    assert router.plan_attempts() == ("PAID", ("deepseek/deepseek-chat",), False)

    # Midnight 00:00 UTC rolls date over -> automatically restores FREE tier
    utc_day["d"] = "2026-11-28"
    assert _tier(router) == "FREE"
    assert router.plan_attempts()[0] == "FREE"


@pytest.mark.anyio
async def test_explicit_kv_cache_preserves_full_jd_and_falls_back_on_400() -> None:
    """Paid model sends ephemeral cache_control + full JD and caches 400 fallback."""
    sent_payloads: list[dict[str, Any]] = []
    call_idx = {"n": 0}
    unique_tail = "END_MARKER_MUST_NOT_TRUNCATE_XYZ"
    full_jd = ("Detailed microservice requirements line. " * 260) + unique_tail

    def _handler(request: httpx.Request) -> httpx.Response:
        call_idx["n"] += 1
        body = json.loads(request.content.decode("utf-8"))
        sent_payloads.append(body)
        if call_idx["n"] == 1:
            return httpx.Response(
                400,
                json={
                    "error": {
                        "message": "cache_control is not supported for this model"
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": _valid_eval_json()}}],
                "usage": {
                    "prompt_tokens": 2500,
                    "completion_tokens": 220,
                    "prompt_tokens_details": {"cached_tokens": 1800},
                    "cost": 0.0011,
                },
            },
        )

    usage_events: list[tuple[Any, ...]] = []
    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
        evaluator = OpenRouterEvaluator(
            api_key="sk-or-test-key",
            selected_model="paid/no-cache-model",
            client=client,
        )
        evaluator.attach_usage_recorder(lambda *args: usage_events.append(args))

        # Job 1: multipart cache_control -> 400 -> auto-falls back to plain string
        res1 = await evaluator.evaluate_job(
            _sample_target("job:1", description=full_jd), [_sample_resume()]
        )
        # Job 2: memoized model goes straight to plain string without 400 retry
        res2 = await evaluator.evaluate_job(
            _sample_target("job:2", description=full_jd), [_sample_resume()]
        )

    assert res1.highest_score == 86
    assert res2.highest_score == 86
    assert len(sent_payloads) == 3

    first_msgs = sent_payloads[0]["messages"]
    assert isinstance(first_msgs[0]["content"], list)
    assert first_msgs[0]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert first_msgs[1]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert unique_tail in first_msgs[1]["content"][1]["text"]
    assert sent_payloads[0]["max_tokens"] == 1200

    # Fallback and Job #2 both use plain string messages directly
    assert isinstance(sent_payloads[1]["messages"][0]["content"], str)
    assert unique_tail in sent_payloads[1]["messages"][1]["content"]
    assert isinstance(sent_payloads[2]["messages"][0]["content"], str)
    assert usage_events[0] == ("paid/no-cache-model", 2500, 220, 0.0011, 1800)


@pytest.mark.anyio
async def test_bad_request_invalid_model_raises_model_unavailable() -> None:
    """HTTP 400 with invalid/unknown model message raises ModelUnavailableError."""

    def _handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400, json={"error": {"message": "nonexistent/model is not a valid model"}}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
        evaluator = OpenRouterEvaluator(
            api_key="sk-or-test",
            selected_model="nonexistent/model",
            client=client,
        )
        with pytest.raises(OpenRouterModelUnavailableError):
            await evaluator.evaluate_job(_sample_target(), [_sample_resume()])


@pytest.mark.anyio
async def test_hybrid_rotates_free_models_spills_to_paid_and_recovers() -> None:
    """Hybrid rotates past 429/bad free models, falls back to Paid, then probes."""
    clock = {"now": 0.0}
    logs: list[tuple[str, str]] = []
    called_models: list[str] = []
    cache_flags: list[bool] = []
    scenario = {"mode": "FAIL_M1_WIN_M2"}

    def _handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        model = body["model"]
        called_models.append(model)
        cache_flags.append(isinstance(body["messages"][0]["content"], list))

        if scenario["mode"] == "FAIL_M1_WIN_M2":
            if model == "f1:free":
                return httpx.Response(429, json={"error": {"message": "RPM hit"}})
            if model == "f2:free":
                return httpx.Response(
                    200, json={"choices": [{"message": {"content": "NOT JSON {"}}]}
                )
            return httpx.Response(
                200, json={"choices": [{"message": {"content": _valid_eval_json(91)}}]}
            )

        if scenario["mode"] == "ALL_FREE_CONGESTED":
            if model.endswith(":free"):
                return httpx.Response(503, json={"error": {"message": "Upstream busy"}})
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": _valid_eval_json(84)}}],
                    "usage": {"prompt_tokens": 1200, "completion_tokens": 150},
                },
            )

        # RECOVER_FREE
        return httpx.Response(
            200, json={"choices": [{"message": {"content": _valid_eval_json(90)}}]}
        )

    async def _fast_sleep(sec: float) -> None:
        clock["now"] += sec

    router = HybridModelRouter(
        paid_model="deepseek/deepseek-chat",
        free_models=["f1:free", "f2:free", "f3:free"],
        clock=lambda: clock["now"],
    )
    limiter = FreeTierRateLimiter(
        max_rpm=20,
        min_spacing_seconds=0.0,
        clock=lambda: clock["now"],
        sleeper=_fast_sleep,
    )

    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
        evaluator = OpenRouterEvaluator(
            api_key="sk-or-test",
            selected_model="deepseek/deepseek-chat",
            client=client,
            log_emitter=lambda lvl, msg: logs.append((lvl, msg)),
        )
        evaluator.attach_hybrid_router(router, rate_limiter=limiter)

        # Job 1: f1 (429) -> f2 (bad JSON) -> f3 succeeds without cache_control
        r1 = await evaluator.evaluate_job(_sample_target("j1"), [_sample_resume()])
        assert r1.highest_score == 91
        assert called_models == ["f1:free", "f2:free", "f3:free"]
        assert cache_flags == [False, False, False]

        # Job 2: all 3 free fail -> spills cleanly to Paid model with cache_control
        called_models.clear()
        cache_flags.clear()
        scenario["mode"] = "ALL_FREE_CONGESTED"
        r2 = await evaluator.evaluate_job(_sample_target("j2"), [_sample_resume()])
        assert r2.highest_score == 84
        assert _tier(router) == "PAID"
        assert called_models[-1] == "deepseek/deepseek-chat"
        assert cache_flags[-1] is True

        # Job 3 during 10m cooldown -> goes straight to Paid
        called_models.clear()
        r3 = await evaluator.evaluate_job(_sample_target("j3"), [_sample_resume()])
        assert r3.highest_score == 84
        assert called_models == ["deepseek/deepseek-chat"]

        # Job 4 after 600s -> single probe recovers back to Free
        called_models.clear()
        clock["now"] += 605.0
        scenario["mode"] = "RECOVER_FREE"
        r4 = await evaluator.evaluate_job(_sample_target("j4"), [_sample_resume()])
        assert r4.highest_score == 90
        assert _tier(router) == "FREE"
        assert any("recovered; routing back to Free pool" in msg for _, msg in logs)


@pytest.mark.anyio
async def test_hybrid_evicts_404_retired_free_model_for_session() -> None:
    """404 on a retired :free model permanently removes it from session rotation."""
    called: list[str] = []
    utc_day = {"d": "2026-11-27"}

    def _handler(request: httpx.Request) -> httpx.Response:
        model = json.loads(request.content.decode("utf-8"))["model"]
        called.append(model)
        if model == "dead-old:free" and utc_day["d"] == "2026-11-27":
            return httpx.Response(
                404, json={"error": {"message": "No endpoints found for model"}}
            )
        return httpx.Response(
            200, json={"choices": [{"message": {"content": _valid_eval_json(87)}}]}
        )

    router = HybridModelRouter(
        paid_model="deepseek/deepseek-chat",
        free_models=["dead-old:free", "live-new:free", "openrouter/free"],
        utc_date_fn=lambda: utc_day["d"],
    )
    limiter = FreeTierRateLimiter(min_spacing_seconds=0.0)
    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
        evaluator = OpenRouterEvaluator(
            api_key="sk-or-test",
            selected_model="deepseek/deepseek-chat",
            client=client,
        )
        evaluator.attach_hybrid_router(router, rate_limiter=limiter)

        r1 = await evaluator.evaluate_job(_sample_target("j1"), [_sample_resume()])
        assert r1.highest_score == 87
        assert called == ["dead-old:free", "live-new:free"]

        # Next job skips dead-old:free completely (sticks to live-new:free)
        called.clear()
        r2 = await evaluator.evaluate_job(_sample_target("j2"), [_sample_resume()])
        assert r2.highest_score == 87
        assert called == ["live-new:free"]

        # UTC rollover clears retired models cleanly
        utc_day["d"] = "2026-11-28"
        _, candidates_after_reset, _ = router.plan_attempts()
        assert "dead-old:free" in candidates_after_reset


@pytest.mark.anyio
async def test_hybrid_daily_limit_429_switches_immediately_to_paid() -> None:
    """Account-wide daily limit 429 skips extra free tries and jumps to Paid."""
    called: list[str] = []
    utc_day = {"d": "2026-11-27"}

    def _handler(request: httpx.Request) -> httpx.Response:
        model = json.loads(request.content.decode("utf-8"))["model"]
        called.append(model)
        if model.endswith(":free") and utc_day["d"] == "2026-11-27":
            return httpx.Response(
                429,
                json={"error": {"message": "Daily limit exceeded for :free models"}},
            )
        return httpx.Response(
            200, json={"choices": [{"message": {"content": _valid_eval_json(82)}}]}
        )

    router = HybridModelRouter(
        paid_model="deepseek/deepseek-chat",
        free_models=["f1:free", "f2:free", "f3:free"],
        utc_date_fn=lambda: utc_day["d"],
    )
    limiter = FreeTierRateLimiter(min_spacing_seconds=0.0)

    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
        evaluator = OpenRouterEvaluator(
            api_key="sk-or-test",
            selected_model="deepseek/deepseek-chat",
            client=client,
        )
        evaluator.attach_hybrid_router(router, rate_limiter=limiter)

        res1 = await evaluator.evaluate_job(_sample_target("j1"), [_sample_resume()])
        assert res1.highest_score == 82
        # Only tried f1:free once before jumping straight to deepseek-chat
        assert called == ["f1:free", "deepseek/deepseek-chat"]
        assert router.free_blocked_until_utc_date == "2026-11-27"

        called.clear()
        res2 = await evaluator.evaluate_job(_sample_target("j2"), [_sample_resume()])
        assert res2.highest_score == 82
        assert called == ["deepseek/deepseek-chat"]

        # Next UTC day restores free pool
        called.clear()
        utc_day["d"] = "2026-11-28"
        res3 = await evaluator.evaluate_job(_sample_target("j3"), [_sample_resume()])
        assert res3.highest_score == 82
        assert called == ["f1:free"]


@pytest.mark.anyio
async def test_hybrid_propagates_auth_and_credit_fatal_errors() -> None:
    """401 and 402 inside Hybrid free pool trip circuit breaker without Paid retry."""
    for status_code, exc_cls in (
        (401, OpenRouterAuthenticationError),
        (402, OpenRouterCreditExhaustedError),
    ):
        called: list[str] = []

        def _handler(
            request: httpx.Request,
            code: int = status_code,
            seen: list[str] = called,
        ) -> httpx.Response:
            seen.append(json.loads(request.content.decode("utf-8"))["model"])
            return httpx.Response(code, json={"error": {"message": "Fatal error"}})

        router = HybridModelRouter(
            paid_model="deepseek/deepseek-chat",
            free_models=["f1:free", "f2:free"],
        )
        limiter = FreeTierRateLimiter(min_spacing_seconds=0.0)
        async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
            evaluator = OpenRouterEvaluator(api_key="sk-or-test", client=client)
            evaluator.attach_hybrid_router(router, rate_limiter=limiter)
            with pytest.raises(exc_cls):
                await evaluator.evaluate_job(_sample_target(), [_sample_resume()])
        assert called == ["f1:free"]


@pytest.mark.anyio
async def test_single_model_429_honors_retry_after_header() -> None:
    """Single-model retry sleeps for exact Retry-After header seconds."""
    attempts = {"n": 0}

    def _handler(_request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        if attempts["n"] == 1:
            return httpx.Response(
                429,
                headers={"Retry-After": "42.0"},
                json={"error": {"message": "Slow down"}},
            )
        return httpx.Response(
            200, json={"choices": [{"message": {"content": _valid_eval_json(89)}}]}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
        evaluator = OpenRouterEvaluator(api_key="sk-or-test", client=client)
        with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
            res = await evaluator.evaluate_job(_sample_target(), [_sample_resume()])

    assert res.highest_score == 89
    mock_sleep.assert_awaited_once_with(30.0)


@pytest.mark.anyio
async def test_batch_engine_warms_first_job_before_parallel_workers(
    tmp_path: Path,
) -> None:
    """Job #1 finishes before parallel tail jobs start, warming KV prefix cache."""
    db_file = tmp_path / "warmup.db"
    init_database(db_file)
    repo = JobHuntRepository(db_file)
    resume_mgr = ResumeStorageManager(db_file, tmp_path / "resumes")
    resume_mgr.save_resume(1, "Backend", "# Python FastAPI", 4.0)
    _seed_jobs(repo, count=5)

    events: list[str] = []
    tail_active = {"count": 0, "max": 0}

    class WarmupProbeEvaluator(JobMatchEvaluator):
        async def evaluate_job(
            self,
            target: JobMatchTarget,
            resumes: Sequence[ResumeDetail],
        ) -> JobMatchEvaluationResult:
            idx = len([e for e in events if e.startswith("start:")])
            tag = "first" if idx == 0 else "tail"
            events.append(f"start:{tag}")
            if tag == "tail":
                tail_active["count"] += 1
                tail_active["max"] = max(tail_active["max"], tail_active["count"])
            await asyncio.sleep(0.03)
            if tag == "tail":
                tail_active["count"] -= 1
            events.append(f"end:{tag}")
            return JobMatchEvaluationResult(
                evaluations=(
                    ResumeEvaluation(
                        slot=1,
                        custom_name=resumes[0].custom_name,
                        years_of_experience=4.0,
                        score=80,
                        reasoning="Good fit.",
                    ),
                ),
                best_slot=1,
                best_resume_name=resumes[0].custom_name,
                highest_score=80,
                key_match_summary="Good fit.",
            )

    engine = JobMatchingBatchEngine(
        repo,
        resume_mgr,
        WarmupProbeEvaluator(),
        config=MatchingEngineConfig(concurrency=4),
    )
    report = await engine.run_batch()
    assert report.approved_count == 5
    # First job completed strictly before any tail worker began
    assert events[0] == "start:first"
    assert events[1] == "end:first"
    assert events[2] == "start:tail"
    assert tail_active["max"] >= 2


@pytest.mark.anyio
async def test_batch_engine_refreshes_async_live_free_models_on_run_batch(
    tmp_path: Path,
) -> None:
    """run_batch awaits async live-model provider before building Hybrid router."""
    db_file = tmp_path / "async_live.db"
    init_database(db_file)
    repo = JobHuntRepository(db_file)
    resume_mgr = ResumeStorageManager(db_file, tmp_path / "resumes")
    resume_mgr.save_resume(1, "Backend", "# Python FastAPI", 4.0)
    _seed_jobs(repo, count=1)

    settings_mgr = MatchingSettingsManager(tmp_path / "settings.json")
    settings_mgr.update_settings(
        MatchingSettingsUpdate(
            openrouter_api_key="sk-or-test-key",
            selected_model="deepseek/deepseek-chat",
            hybrid_mode_enabled=True,
        )
    )

    dummy_eval = AsyncMock(spec=JobMatchEvaluator)
    dummy_eval.evaluate_job.return_value = JobMatchEvaluationResult.model_validate_json(
        _valid_eval_json(88)
    )
    engine = JobMatchingBatchEngine(
        repo,
        resume_mgr,
        dummy_eval,
        config=MatchingEngineConfig(settings_manager=settings_mgr),
    )

    async def _async_live_provider() -> list[str]:
        return ["brand-new/async-model:free", "openrouter/free"]

    engine.set_live_free_models_provider(_async_live_provider)
    report = await engine.run_batch(limit=1)
    assert report.approved_count == 1
    assert engine.hybrid_router is not None
    _, candidates, _ = engine.hybrid_router.plan_attempts()
    assert candidates == ("brand-new/async-model:free", "openrouter/free")


@pytest.mark.anyio
async def test_batch_engine_persists_hybrid_router_across_batches(
    tmp_path: Path,
) -> None:
    """Batch engine keeps hybrid cooldown/daily state until settings change."""
    db_file = tmp_path / "persist_router.db"
    init_database(db_file)
    repo = JobHuntRepository(db_file)
    resume_mgr = ResumeStorageManager(db_file, tmp_path / "resumes")
    resume_mgr.save_resume(1, "Backend", "# Python FastAPI", 4.0)
    settings_mgr = MatchingSettingsManager(tmp_path / "settings.json")
    settings_mgr.update_settings(
        MatchingSettingsUpdate(
            openrouter_api_key="sk-or-test-key",
            selected_model="deepseek/deepseek-chat",
            hybrid_mode_enabled=True,
        )
    )
    assert settings_mgr.get_settings().concurrency == HYBRID_DEFAULT_CONCURRENCY

    engine = JobMatchingBatchEngine(
        repo,
        resume_mgr,
        config=MatchingEngineConfig(settings_manager=settings_mgr),
    )
    engine.set_live_free_models_provider(
        lambda: ["qwen/qwen3-next-80b-a3b-instruct:free"]
    )

    ev1, conc1, _, label1, _ = engine._resolve_runtime_evaluator()
    router1 = engine.hybrid_router
    assert router1 is not None
    assert conc1 == HYBRID_DEFAULT_CONCURRENCY
    assert "hybrid(" in label1

    # Daily exhaustion persists across subsequent batch resolutions
    router1.mark_daily_limit_exhausted()
    ev2, _, _, _, _ = engine._resolve_runtime_evaluator()
    assert engine.hybrid_router is router1
    assert engine.hybrid_router.free_blocked_until_utc_date is not None
    assert isinstance(ev1, OpenRouterEvaluator) and isinstance(ev2, OpenRouterEvaluator)
    await ev1.close()
    await ev2.close()

    # Changing selected paid model creates fresh router cleanly
    settings_mgr.update_settings(
        MatchingSettingsUpdate(selected_model="openai/gpt-4o-mini")
    )
    ev3, _, _, _, _ = engine._resolve_runtime_evaluator()
    assert engine.hybrid_router is not router1
    assert engine.hybrid_router is not None
    assert engine.hybrid_router.paid_model == "openai/gpt-4o-mini"
    assert isinstance(ev3, OpenRouterEvaluator)
    await ev3.close()


@pytest.mark.anyio
async def test_openrouter_free_resolves_underlying_model_and_logs() -> None:
    """openrouter/free records resolved response model and emits active model log."""
    recorded: list[tuple[str, int, int, float, int]] = []
    logs: list[tuple[str, str]] = []

    def _handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "qwen/qwen3-next-80b-a3b-instruct",
                "choices": [{"message": {"content": _valid_eval_json(91)}}],
                "usage": {
                    "prompt_tokens": 400,
                    "completion_tokens": 80,
                    "cost": 0.0,
                },
            },
        )

    router = HybridModelRouter(
        paid_model="deepseek/deepseek-chat",
        free_models=["openrouter/free"],
    )
    limiter = FreeTierRateLimiter(min_spacing_seconds=0.0)
    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
        evaluator = OpenRouterEvaluator(
            api_key="sk-or-test",
            selected_model="deepseek/deepseek-chat",
            client=client,
            log_emitter=lambda lvl, msg: logs.append((lvl, msg)),
        )
        evaluator.attach_hybrid_router(router, rate_limiter=limiter)
        evaluator.attach_usage_recorder(
            lambda m, i, o, c, k=0: recorded.append((m, i, o, c, k))
        )
        res = await evaluator.evaluate_job(_sample_target("j1"), [_sample_resume()])

    assert res.model_used == "qwen/qwen3-next-80b-a3b-instruct:free"
    assert recorded == [("qwen/qwen3-next-80b-a3b-instruct:free", 400, 80, 0.0, 0)]
    assert any("qwen/qwen3-next-80b-a3b-instruct:free" in msg for _, msg in logs)


@pytest.mark.anyio
async def test_batch_engine_logs_hybrid_pool_approved_model_and_summary(
    tmp_path: Path,
) -> None:
    """Batch Hunt Logs show pool selection, model/KV tag, and per-model summary."""
    db_file = tmp_path / "batch_logs.db"
    init_database(db_file)
    repo = JobHuntRepository(db_file)
    resume_mgr = ResumeStorageManager(db_file, tmp_path / "resumes")
    resume_mgr.save_resume(1, "Backend", "# Python FastAPI", 4.0)
    _seed_jobs(repo, count=1)

    settings_mgr = MatchingSettingsManager(tmp_path / "settings.json")
    settings_mgr.update_settings(
        MatchingSettingsUpdate(
            openrouter_api_key="sk-or-test-key",
            selected_model="deepseek/deepseek-chat",
            hybrid_mode_enabled=True,
        )
    )
    logs: list[tuple[str, str]] = []
    engine = JobMatchingBatchEngine(
        repo,
        resume_mgr,
        config=MatchingEngineConfig(settings_manager=settings_mgr),
        log_emitter=lambda lvl, msg: logs.append((lvl, msg)),
    )
    engine.set_live_free_models_provider(
        lambda: ["qwen/live-top:free", "openrouter/free"]
    )

    def _handler(request: httpx.Request) -> httpx.Response:
        model = json.loads(request.content.decode("utf-8"))["model"]
        return httpx.Response(
            200,
            json={
                "model": model,
                "choices": [{"message": {"content": _valid_eval_json(90)}}],
                "usage": {
                    "prompt_tokens": 1800,
                    "completion_tokens": 150,
                    "prompt_tokens_details": {"cached_tokens": 1200},
                    "cost": 0.0,
                },
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
        ev = OpenRouterEvaluator(
            api_key="sk-or-test-key",
            selected_model="deepseek/deepseek-chat",
            client=client,
            log_emitter=lambda lvl, msg: logs.append((lvl, msg)),
        )
        engine._evaluator = ev
        ev.attach_hybrid_router(
            engine._resolve_hybrid_router(settings_mgr.get_settings()),
            rate_limiter=FreeTierRateLimiter(min_spacing_seconds=0.0),
        )
        report = await engine.run_batch(limit=1)

    assert report.approved_count == 1
    joined = "\n".join(msg for _, msg in logs)
    assert "Hybrid free pool" in joined
    assert "qwen/live-top:free" in joined
    assert "[model=qwen/live-top:free, cache=1,200 tok]" in joined
    assert "Models used: qwen/live-top:free x1 (KV cached 1,200 tok)." in joined
