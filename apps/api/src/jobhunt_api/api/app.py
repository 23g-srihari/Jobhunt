"""Composition root of the JobHunt API."""

from collections.abc import Sequence

from fastapi import FastAPI

from ..config import settings
from ..modules.collection.adapters.jobspy.indeed.collector import IndeedJobCollector
from ..modules.collection.adapters.jobspy.linkedin.collector import LinkedInJobCollector
from ..modules.collection.adapters.jobspy.naukri.collector import NaukriJobCollector
from ..modules.collection.job_source import JobSource
from ..modules.collection.observability import LogEventBroadcaster
from ..modules.collection.planning import (
    CollectionStateStore,
    InMemoryCollectionStateStore,
)
from ..modules.collection.profiles.service import SearchProfileService


def create_app(
    service: SearchProfileService | None = None,
    collection_state_store: CollectionStateStore | None = None,
    collectors: Sequence[JobSource] | None = None,
    log_broadcaster: LogEventBroadcaster | None = None,
) -> FastAPI:
    from .routes import collection as _collection_module
    from .routes import logs as _logs_module
    from .routes import search_profiles as _search_profiles_module
    from .routes.collection import get_collectors, get_state_store
    from .routes.logs import get_broadcaster
    from .routes.search_profiles import get_service

    app = FastAPI(
        title=settings.api_title,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    app.state.search_profile_service = service or SearchProfileService()
    app.state.collection_state_store = (
        collection_state_store or InMemoryCollectionStateStore()
    )
    app.state.log_broadcaster = log_broadcaster or LogEventBroadcaster()
    app.state.collectors = (
        tuple(collectors)
        if collectors is not None
        else (
            LinkedInJobCollector(),
            IndeedJobCollector(),
            NaukriJobCollector(),
        )
    )

    if service is not None:
        app.dependency_overrides[get_service] = lambda: service
    if collection_state_store is not None:
        app.dependency_overrides[get_state_store] = lambda: collection_state_store
    if collectors is not None:
        app.dependency_overrides[get_collectors] = lambda: tuple(collectors)
    if log_broadcaster is not None:
        app.dependency_overrides[get_broadcaster] = lambda: log_broadcaster

    app.include_router(_search_profiles_module.router)
    app.include_router(_collection_module.router)
    app.include_router(_logs_module.router)

    @app.get("/health")
    def health_check() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/")
    def root() -> dict[str, str]:
        return {"api": "jobhunt", "version": settings.api_version}

    return app


app = create_app()
