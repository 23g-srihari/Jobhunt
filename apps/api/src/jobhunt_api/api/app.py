"""Composition root of the JobHunt API."""

from collections.abc import Sequence
from pathlib import Path

from fastapi import FastAPI

from ..config import settings
from ..modules.collection.adapters.jobspy.indeed.collector import IndeedJobCollector
from ..modules.collection.adapters.jobspy.linkedin.collector import LinkedInJobCollector
from ..modules.collection.adapters.jobspy.naukri.collector import NaukriJobCollector
from ..modules.collection.job_source import JobSource
from ..modules.collection.observability import LogEventBroadcaster
from ..modules.collection.orchestrator import (
    MasterCollectionOrchestrator,
    OrchestratorComponents,
)
from ..modules.collection.planning import (
    CollectionStateStore,
    InMemoryCollectionStateStore,
)
from ..modules.collection.profiles.service import SearchProfileService
from ..modules.collection.storage import JobHuntRepository
from ..modules.resumes import ResumeStorageManager
from .routes import collection as _collection_module
from .routes import logs as _logs_module
from .routes import orchestrator as _orchestrator_module
from .routes import resumes as _resumes_module
from .routes import search_profiles as _search_profiles_module
from .routes.collection import get_collectors, get_state_store
from .routes.logs import get_broadcaster
from .routes.orchestrator import get_orchestrator, get_repository
from .routes.resumes import get_resume_manager
from .routes.search_profiles import get_service


def _build_default_collectors() -> tuple[JobSource, ...]:
    return (
        LinkedInJobCollector(),
        IndeedJobCollector(),
        NaukriJobCollector(),
    )


def _register_routes(app: FastAPI) -> None:
    # Mount orchestrator routes first to prioritize /api/collect/run
    # over /{profile_id} in collection router.
    app.include_router(_search_profiles_module.router)
    app.include_router(_orchestrator_module.router)
    app.include_router(_resumes_module.router)
    app.include_router(_collection_module.router)
    app.include_router(_logs_module.router)

    @app.get("/health")
    def health_check() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/")
    def root() -> dict[str, str]:
        return {"api": "jobhunt", "version": settings.api_version}


def create_app(
    service: SearchProfileService | None = None,
    collection_state_store: CollectionStateStore | None = None,
    collectors: Sequence[JobSource] | None = None,
    log_broadcaster: LogEventBroadcaster | None = None,
    repository: JobHuntRepository | None = None,
    orchestrator: MasterCollectionOrchestrator | None = None,
    resume_manager: ResumeStorageManager | None = None,
) -> FastAPI:
    app = FastAPI(
        title=settings.api_title,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    profile_service = service or SearchProfileService()
    state_store = collection_state_store or InMemoryCollectionStateStore()
    broadcaster = log_broadcaster or LogEventBroadcaster()
    repo = repository or JobHuntRepository(Path("data/jobhunt.db"))
    resumes_mgr = resume_manager or ResumeStorageManager(
        db_path=Path("data/jobhunt.db"),
        storage_dir=Path("data/resumes"),
    )
    active_collectors = (
        tuple(collectors) if collectors is not None else _build_default_collectors()
    )
    active_orchestrator = orchestrator or MasterCollectionOrchestrator(
        OrchestratorComponents(
            repository=repo,
            state_store=state_store,
            profile_service=profile_service,
            collectors=active_collectors,
            broadcaster=broadcaster,
        )
    )

    app.state.search_profile_service = profile_service
    app.state.collection_state_store = state_store
    app.state.log_broadcaster = broadcaster
    app.state.repository = repo
    app.state.collectors = active_collectors
    app.state.orchestrator = active_orchestrator
    app.state.resume_manager = resumes_mgr

    if service is not None:
        app.dependency_overrides[get_service] = lambda: profile_service
    if collection_state_store is not None:
        app.dependency_overrides[get_state_store] = lambda: state_store
    if collectors is not None:
        app.dependency_overrides[get_collectors] = lambda: active_collectors
    if log_broadcaster is not None:
        app.dependency_overrides[get_broadcaster] = lambda: broadcaster
    if repository is not None:
        app.dependency_overrides[get_repository] = lambda: repo
    if orchestrator is not None:
        app.dependency_overrides[get_orchestrator] = lambda: active_orchestrator
    if resume_manager is not None:
        app.dependency_overrides[get_resume_manager] = lambda: resumes_mgr

    _register_routes(app)
    return app


app = create_app()
