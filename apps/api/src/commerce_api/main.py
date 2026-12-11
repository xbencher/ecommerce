from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

import httpx2
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from commerce_api import health
from commerce_api.auth import routes_admin, routes_customer
from commerce_api.catalog import routes_admin as catalog_admin
from commerce_api.catalog import routes_public as catalog_public
from commerce_api.customization import routes_admin as customization_admin
from commerce_api.customization import routes_public as customization_public
from commerce_api.errors import register_error_handlers
from commerce_api.logging import configure_logging
from commerce_api.media.scanner import MalwareScanner
from commerce_api.media.storage import ObjectStorage, PrivateStorage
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
    app.include_router(routes_customer.router)
    app.include_router(routes_admin.router)
    app.include_router(catalog_public.router)
    app.include_router(catalog_admin.router)
    app.include_router(customization_public.router)
    app.include_router(customization_admin.router)
    register_error_handlers(app)
    return app


def create_app(
    settings: Settings,
    *,
    http_transport: httpx2.AsyncBaseTransport | None = None,
    storage: ObjectStorage | None = None,
    uploads: PrivateStorage | None = None,
    scanner: MalwareScanner | None = None,
) -> FastAPI:
    """`http_transport`, `storage`, `uploads` and `scanner` replace the network, the buckets and
    clamd (tests only)."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        resources = open_resources(
            settings,
            http_transport=http_transport,
            storage=storage,
            uploads=uploads,
            scanner=scanner,
        )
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
