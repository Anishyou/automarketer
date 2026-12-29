import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.exceptions import HTTPException
from starlette.middleware.cors import CORSMiddleware

from app.api import (
    analytics,
    api_keys,
    approval_links,
    assets,
    audit,
    auth,
    brand_profile,
    brands,
    calendar,
    client_links,
    health,
    jobs,
    learnings,
    links,
    members,
    metrics,
    photo_requests,
    posts,
    publishing,
    review,
    social_accounts,
    storage,
    strategy,
    video,
    voice,
    webhooks,
    whatsapp,
    workspace_data,
    workspaces,
)
from app.core.errors import (
    AppError,
    app_error_handler,
    http_error_handler,
    unhandled_error_handler,
    validation_error_handler,
)
from app.core.logging import configure_logging
from app.core.metrics import instrument
from app.core.middleware import RequestContextMiddleware
from app.core.security import secret_box
from app.core.sentry import init_sentry
from app.core.settings import Settings, get_settings
from app.core.tracing import flush, init_tracing
from app.providers.aggregator import build_aggregator
from app.providers.email import build_email
from app.providers.messenger import build_messenger
from app.providers.storage import build_storage

# Of the /v1 contract, not of the app: docs/API_CHANGELOG.md says when it rises (NFR-D4).
API_VERSION = "1.1.0"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    init_sentry(settings, "api")
    init_tracing(settings, "api")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        await app.state.engine.dispose()
        await asyncio.to_thread(flush)

    app = FastAPI(
        title="AutoMarketer API",
        version=API_VERSION,
        lifespan=lifespan,
        exception_handlers={
            AppError: app_error_handler,
            RequestValidationError: validation_error_handler,
            HTTPException: http_error_handler,
            Exception: unhandled_error_handler,
        },
    )
    # Creating the engine does not connect; /ready does.
    # hide_parameters: bind values (password hashes, tokens) stay out of error text,
    # which reaches the logs and Sentry.
    app.state.engine = create_async_engine(
        settings.database_url, pool_pre_ping=True, hide_parameters=True
    )
    app.state.storage = build_storage(settings)  # no network: the S3 client connects on first use
    app.state.metrics_token = settings.metrics_token
    app.state.email = build_email(settings)  # no network: SMTP connects per email
    app.state.messenger = build_messenger(settings)  # no network: one client per message
    app.state.aggregator = build_aggregator(settings)  # no network: one client per call
    app.state.secret_box = secret_box(settings)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["Content-Type"],
        expose_headers=["X-Request-ID", "X-Trace-Id", "Retry-After"],
    )
    # Added last so it wraps CORS: preflight responses get the request id and headers too.
    app.add_middleware(RequestContextMiddleware)
    instrument(app)
    app.include_router(health.router)
    app.include_router(metrics.router)
    app.include_router(auth.router)
    app.include_router(workspaces.router)
    app.include_router(workspace_data.router)
    app.include_router(members.workspace_router)
    app.include_router(members.member_router)
    app.include_router(members.invite_router)
    app.include_router(members.link_router)
    app.include_router(whatsapp.router)
    app.include_router(audit.router)
    app.include_router(api_keys.workspace_router)
    app.include_router(api_keys.router)
    app.include_router(webhooks.workspace_router)
    app.include_router(webhooks.router)
    app.include_router(jobs.router)
    app.include_router(brands.router)
    app.include_router(brands.brand_router)
    app.include_router(assets.brand_router)
    app.include_router(assets.router)
    app.include_router(brand_profile.router)
    app.include_router(voice.router)
    app.include_router(voice.post_router)
    app.include_router(strategy.router)
    app.include_router(calendar.router)
    app.include_router(calendar.slot_router)
    app.include_router(posts.slot_router)
    app.include_router(posts.router)
    app.include_router(posts.brand_router)
    app.include_router(review.router)
    app.include_router(review.workspace_router)
    app.include_router(video.router)
    app.include_router(video.preview_router)
    app.include_router(publishing.router)
    app.include_router(photo_requests.brand_router)
    app.include_router(photo_requests.router)
    app.include_router(approval_links.router)
    app.include_router(learnings.brand_router)
    app.include_router(learnings.router)
    app.include_router(client_links.brand_router)
    app.include_router(client_links.router)
    app.include_router(client_links.public_router)
    app.include_router(links.router)
    app.include_router(links.post_router)
    app.include_router(links.brand_router)
    app.include_router(analytics.post_router)
    app.include_router(analytics.brand_router)
    app.include_router(social_accounts.router)
    if settings.storage_backend == "local":
        app.include_router(storage.router)
    return app


app = create_app()
