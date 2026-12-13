from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.types import Scope

from commerce_api import health, ops
from commerce_api.account import routes as account_routes
from commerce_api.audit_log import routes as audit_log_routes
from commerce_api.auth import routes_admin, routes_customer
from commerce_api.catalog import routes_admin as catalog_admin
from commerce_api.catalog import routes_public as catalog_public
from commerce_api.checkout import routes as checkout_routes
from commerce_api.content import routes as content_routes
from commerce_api.customers import routes as customer_routes
from commerce_api.customization import routes_admin as customization_admin
from commerce_api.customization import routes_public as customization_public
from commerce_api.dashboard import routes as dashboard_routes
from commerce_api.errors import document_errors, register_error_handlers
from commerce_api.giftcards import routes as giftcard_routes
from commerce_api.inventory import routes as inventory_routes
from commerce_api.logging import configure_logging
from commerce_api.marketing import routes as marketing_routes
from commerce_api.middleware import RequestContextMiddleware
from commerce_api.orders import routes_admin as orders_admin
from commerce_api.orders import routes_customer as orders_customer
from commerce_api.resources import Overrides, Resources, close_resources, open_resources
from commerce_api.settings import Settings, get_settings
from commerce_api.staff import routes as staff_routes
from commerce_api.store_settings import routes as settings_routes
from commerce_api.text_guard import NulGuardMiddleware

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
    app.include_router(checkout_routes.router)
    app.include_router(orders_customer.router)
    app.include_router(orders_admin.router)
    app.include_router(inventory_routes.router)
    app.include_router(staff_routes.router)
    app.include_router(audit_log_routes.router)
    app.include_router(settings_routes.router)
    app.include_router(customer_routes.router)
    app.include_router(dashboard_routes.router)
    app.include_router(marketing_routes.admin)
    app.include_router(marketing_routes.storefront)
    app.include_router(marketing_routes.newsletter_router)
    app.include_router(content_routes.admin)
    app.include_router(content_routes.storefront)
    app.include_router(account_routes.account)
    app.include_router(account_routes.public)
    app.include_router(account_routes.admin)
    app.include_router(giftcard_routes.router)
    register_error_handlers(app)
    if expose_docs:
        # FastAPI caches the generated document: write the one error contract into it once.
        document_errors(app.openapi())
    return app


def create_app(settings: Settings, overrides: Overrides | None = None) -> FastAPI:
    """`overrides` replace the network, buckets, clamd and payment provider (tests only)."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        resources = open_resources(settings, overrides)
        app.state.resources = resources
        try:
            yield
        finally:
            await close_resources(resources)

    app = build_app(expose_docs=settings.expose_api_docs, lifespan=lifespan)
    # Innermost: refusals still carry CORS, request id and security headers.
    app.add_middleware(NulGuardMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Token", "X-Request-ID"],
        max_age=600,
    )
    app.add_middleware(
        RequestContextMiddleware,
        enable_hsts=settings.ENVIRONMENT in {"staging", "production"},
        on_server_error=_count_server_error,
    )
    return app


async def _count_server_error(scope: Scope) -> None:
    app = scope.get("app")
    resources = getattr(getattr(app, "state", None), "resources", None)
    if isinstance(resources, Resources):
        await ops.count(resources.redis, ops.Signal.SERVER_ERROR, datetime.now(UTC))


def create_app_from_env() -> FastAPI:
    """Uvicorn factory: settings are validated here, so bad config stops the boot."""
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    return create_app(settings)
