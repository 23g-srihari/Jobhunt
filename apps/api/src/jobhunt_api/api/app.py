"""Main API application."""

from fastapi import FastAPI

from ..modules.collection.search_profile.service import SearchProfileService


def create_app(service: SearchProfileService | None = None) -> FastAPI:
    """Create and configure the FastAPI application.

    Pass a SearchProfileService to override the default (useful in tests).
    """
    from .routes import collection as _collection_module
    from .routes import search_profiles as _search_profiles_module
    from .routes.search_profiles import get_service

    app = FastAPI(
        title="JobHunt API",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    if service is not None:
        app.dependency_overrides[get_service] = lambda: service

    app.include_router(_search_profiles_module.router)
    app.include_router(_collection_module.router)

    @app.get("/health")
    def health_check() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/")
    def root() -> dict[str, str]:
        return {"api": "jobhunt", "version": "0.1.0"}

    return app


app = create_app()
