"""FastAPI composition root wiring modules, dependency overrides, and state."""

import contextlib
import os
from collections.abc import AsyncIterator, Sequence
from http import HTTPStatus
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from ..config import resolve_data_dir, resolve_db_path, settings
from ..modules.auth import AuthService
from ..modules.candidate import CandidateProfileService
from ..modules.collection.adapters.jobspy.indeed.collector import IndeedJobCollector
from ..modules.collection.adapters.jobspy.linkedin.collector import (
    LinkedInJobCollector,
)
from ..modules.collection.adapters.jobspy.naukri.collector import NaukriJobCollector
from ..modules.collection.job_source import JobSource
from ..modules.collection.observability import LogEvent, LogEventBroadcaster
from ..modules.collection.orchestrator import (
    MasterCollectionOrchestrator,
    OrchestratorComponents,
)
from ..modules.collection.orchestrator.validators import format_diagnostic_error
from ..modules.collection.planning import (
    CollectionStateStore,
    SqliteCollectionStateStore,
)
from ..modules.collection.profiles.service import (
    MAX_SEARCH_PROFILES,
    SearchProfileService,
)
from ..modules.collection.scheduler import SqliteSchedulerStateStore
from ..modules.collection.storage import JobHuntRepository
from ..modules.collection.storage.maintenance import run_startup_maintenance
from ..modules.matching import (
    JobMatchingBatchEngine,
    MatchingEngineConfig,
    MatchingSettingsManager,
)
from ..modules.matching.adapters.openrouter_usage import fetch_openrouter_key_usage
from ..modules.resumes import ResumeStorageManager
from .routes import auth as _auth_module
from .routes import candidate_profile as _candidate_profile_module
from .routes import code_red as _code_red_module
from .routes import collection as _collection_module
from .routes import hunt_logs as _hunt_logs_module
from .routes import logs as _logs_module
from .routes import matching as _matching_module
from .routes import notifications as _notifications_module
from .routes import orchestrator as _orchestrator_module
from .routes import resumes as _resumes_module
from .routes import search_profiles as _search_profiles_module
from .routes.auth import get_auth_service
from .routes.candidate_profile import get_candidate_service
from .routes.collection import get_collectors, get_state_store
from .routes.logs import get_broadcaster
from .routes.matching import get_matching_engine, get_settings_manager
from .routes.orchestrator import get_orchestrator, get_repository, get_resume_manager
from .routes.search_profiles import get_service


def _normalize_log_level(level: str) -> str:
    """Normalize log levels, mapping WARN aliases to WARNING."""
    upper = level.strip().upper()
    if upper == "WARN":
        return "WARNING"
    return upper if upper in ("INFO", "WARNING", "ERROR", "DEBUG") else "INFO"


def _resolve_storage_paths(
    repository: JobHuntRepository | None,
) -> tuple[Path, Path, Path]:
    """Resolve db_path, resumes_dir, and settings_path for runtime or tests."""
    default_dir = resolve_data_dir()
    if repository is None:
        return (
            resolve_db_path(default_dir),
            default_dir / "resumes",
            default_dir / "matching_settings.json",
        )
    repo_db = Path(getattr(repository, "_db_path", resolve_db_path(default_dir)))
    base_dir = default_dir if str(repo_db) == ":memory:" else repo_db.parent
    return repo_db, base_dir / "resumes", base_dir / "matching_settings.json"


def _build_default_collectors() -> tuple[JobSource, ...]:
    return (
        LinkedInJobCollector(),
        IndeedJobCollector(),
        NaukriJobCollector(),
    )


def _register_routes(app: FastAPI) -> None:
    app.include_router(_search_profiles_module.router)
    app.include_router(_orchestrator_module.router)
    app.include_router(_resumes_module.router)
    app.include_router(_collection_module.router)
    app.include_router(_notifications_module.router)
    app.include_router(_code_red_module.router)
    app.include_router(_hunt_logs_module.router)
    app.include_router(_logs_module.router)
    app.include_router(_matching_module.router)
    app.include_router(_candidate_profile_module.router)
    app.include_router(_auth_module.router)

    @app.get("/health")
    def health_check() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/")
    def root() -> dict[str, str]:
        return {"api": "jobhunt", "version": settings.api_version}


def _register_exception_handlers(
    app: FastAPI,
    repo: JobHuntRepository,
    broadcaster: LogEventBroadcaster,
) -> None:
    async def _handle_unhandled_error(request: Request, exc: Exception) -> Response:
        diag = format_diagnostic_error(exc)
        msg = f"Unhandled {request.method} {request.url.path} error: {diag}"
        with contextlib.suppress(Exception):
            broadcaster.publish(LogEvent(level="ERROR", source="API", message=msg))
        with contextlib.suppress(Exception):
            repo.save_log(level="ERROR", source="API", message=msg)
        return JSONResponse(
            status_code=HTTPStatus.INTERNAL_SERVER_ERROR,
            content={"detail": f"Internal server error: {diag}"},
        )

    app.add_exception_handler(Exception, _handle_unhandled_error)


def _make_getter(val: Any) -> Any:
    return lambda: val


def _apply_overrides(app: FastAPI, overrides: dict[Any, Any]) -> None:
    for dep, instance in overrides.items():
        if instance is not None:
            app.dependency_overrides[dep] = _make_getter(instance)


def _init_app_state(app: FastAPI, state_values: dict[str, Any]) -> None:
    for key, value in state_values.items():
        setattr(app.state, key, value)


@contextlib.asynccontextmanager
async def _lifespan(app_instance: FastAPI) -> AsyncIterator[None]:
    """Close open SSE subscriber streams cleanly during shutdown or reload."""
    try:
        yield
    finally:
        active_broadcaster = getattr(app_instance.state, "log_broadcaster", None)
        if isinstance(active_broadcaster, LogEventBroadcaster):
            active_broadcaster.close_subscribers()


def create_app(
    service: SearchProfileService | None = None,
    collection_state_store: CollectionStateStore | None = None,
    collectors: Sequence[JobSource] | None = None,
    log_broadcaster: LogEventBroadcaster | None = None,
    repository: JobHuntRepository | None = None,
    orchestrator: MasterCollectionOrchestrator | None = None,
    resume_manager: ResumeStorageManager | None = None,
    matching_settings_manager: MatchingSettingsManager | None = None,
    matching_batch_engine: JobMatchingBatchEngine | None = None,
    candidate_service: CandidateProfileService | None = None,
    auth_service: AuthService | None = None,
) -> FastAPI:
    app = FastAPI(
        title=settings.api_title,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=_lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:1420",
            "http://127.0.0.1:1420",
            "tauri://localhost",
            "http://tauri.localhost",
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    db_path, resumes_dir, settings_path = _resolve_storage_paths(repository)
    repo = repository or JobHuntRepository(db_path)
    if repository is None:
        run_startup_maintenance(repo.db_path, retention_days=20)
    profile_service = service or SearchProfileService(
        db_path=db_path, max_profiles=MAX_SEARCH_PROFILES
    )
    state_store = collection_state_store or SqliteCollectionStateStore(db_path=db_path)
    scheduler_state_store = SqliteSchedulerStateStore(db_path=db_path)
    broadcaster = log_broadcaster or LogEventBroadcaster()
    cand_service = candidate_service or CandidateProfileService(db_path=db_path)
    auth_svc = auth_service or AuthService(db_path=db_path)

    def _resume_log(level: str, message: str) -> None:
        lvl = _normalize_log_level(level)
        broadcaster.publish(
            LogEvent(level=lvl, source="RESUME_MANAGER", message=message)
        )
        repo.save_log(level=lvl, source="RESUME_MANAGER", message=message)

    resumes_mgr = resume_manager or ResumeStorageManager(
        db_path=db_path, storage_dir=resumes_dir, log_emitter=_resume_log
    )
    active_collectors = (
        tuple(collectors) if collectors is not None else _build_default_collectors()
    )
    settings_mgr = matching_settings_manager or MatchingSettingsManager(
        settings_path=settings_path,
        spend_reader=lambda: float(repo.get_token_usage().all_time.cost_usd),
    )

    def _matching_log(level: str, message: str) -> None:
        lvl = _normalize_log_level(level)
        broadcaster.publish(LogEvent(level=lvl, source="AI_MATCHER", message=message))
        repo.save_log(level=lvl, source="AI_MATCHER", message=message)

    engine_cfg = MatchingEngineConfig(settings_manager=settings_mgr)
    matching_engine = matching_batch_engine or JobMatchingBatchEngine(
        repository=repo,
        resume_manager=resumes_mgr,
        config=engine_cfg,
        log_emitter=_matching_log,
    )

    async def _sync_remote_spend(api_key: str) -> float | None:
        fetcher = getattr(app.state, "openrouter_usage_fetcher", None)
        if callable(fetcher):
            usage_info = await fetcher(api_key)
        elif not os.environ.get("PYTEST_CURRENT_TEST"):
            usage_info = await fetch_openrouter_key_usage(api_key, timeout=2.0)
        else:
            return None
        return float(usage_info.usage_usd) if usage_info is not None else None

    if matching_batch_engine is None:
        matching_engine.set_live_free_models_provider(
            _matching_module.get_live_free_model_ids
        )
        matching_engine.set_remote_spend_provider(_sync_remote_spend)
    active_orchestrator = orchestrator or MasterCollectionOrchestrator(
        OrchestratorComponents(
            repository=repo,
            state_store=state_store,
            profile_service=profile_service,
            collectors=active_collectors,
            broadcaster=broadcaster,
            scheduler_state_store=scheduler_state_store,
            matching_engine=matching_engine,
            resume_manager=resumes_mgr,
        )
    )

    _init_app_state(
        app,
        {
            "search_profile_service": profile_service,
            "collection_state_store": state_store,
            "scheduler_state_store": scheduler_state_store,
            "log_broadcaster": broadcaster,
            "repository": repo,
            "collectors": active_collectors,
            "orchestrator": active_orchestrator,
            "resume_manager": resumes_mgr,
            "matching_settings_manager": settings_mgr,
            "matching_batch_engine": matching_engine,
            "candidate_profile_service": cand_service,
            "auth_service": auth_svc,
        },
    )

    _apply_overrides(
        app,
        {
            get_service: profile_service if service is not None else None,
            get_state_store: (
                state_store if collection_state_store is not None else None
            ),
            get_collectors: active_collectors if collectors is not None else None,
            get_broadcaster: broadcaster if log_broadcaster is not None else None,
            get_repository: repo if repository is not None else None,
            get_orchestrator: active_orchestrator if orchestrator is not None else None,
            get_resume_manager: resumes_mgr if resume_manager is not None else None,
            get_settings_manager: (
                settings_mgr if matching_settings_manager is not None else None
            ),
            get_matching_engine: (
                matching_engine if matching_batch_engine is not None else None
            ),
            get_candidate_service: (
                cand_service if candidate_service is not None else None
            ),
            get_auth_service: (auth_svc if auth_service is not None else None),
        },
    )

    _register_exception_handlers(app, repo, broadcaster)
    _register_routes(app)
    return app


app = create_app()
