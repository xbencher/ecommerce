from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from commerce_api import health
from commerce_api.errors import register_error_handlers
from commerce_api.logging import configure_logging
from commerce_api.middleware import RequestContextMiddleware
from commerce_api.resources import close_resources, open_resources
from commerce_api.settings import Settings, get_settings

API_TITLE = "Commerce API"
API_VERSION = "0.1.0"

Lifespan = Callable[[FastAPI], AbstractAsyncContextManager[None]]


def build_app(*, expose_docs: bool, lifespan: Lifespan | None = None) -> FastAPI:
    """Route/handler wiring shared by the running service and the OpenAPI exporter."""
    app = FastAPI(
        title=API_TITLE,
        version=API_VERSION,
        lifespan=lifespan,
        docs_url="/docs" if expose_docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if expose_docs else None,
    )
    app.include_router(health.router)
    register_error_handlers(app)
    return app


def create_app(settings: Settings) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        resources = open_resources(settings)
        app.state.resources = resources
        try:
            yield
        finally:
            await close_resources(resources)

    app = build_app(expose_docs=settings.expose_api_docs, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Token", "X-Request-ID"],
        max_age=600,
    )
    app.add_middleware(
        RequestContextMiddleware, enable_hsts=settings.ENVIRONMENT in {"staging", "production"}
    )
    return app


def create_app_from_env() -> FastAPI:
    """Uvicorn factory: settings are validated here, so bad config stops the boot."""
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    return create_app(settings)
