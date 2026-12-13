"""PictoHarbor API."""

import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response
from starlette.types import ASGIApp

from app.api.routes import admin, assets, libraries, me, uploads
from app.core.config import get_settings

log = logging.getLogger("pictoharbor")


class SecurityHeaders(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp, hsts: bool) -> None:
        super().__init__(app)
        self.hsts = hsts

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        headers = response.headers
        headers.setdefault("X-Content-Type-Options", "nosniff")
        headers.setdefault("X-Frame-Options", "DENY")
        headers.setdefault("Referrer-Policy", "no-referrer")
        headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        headers.setdefault("Cross-Origin-Resource-Policy", "same-site")
        if not request.url.path.startswith(("/docs", "/redoc", "/openapi.json")):
            headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        headers.setdefault("Cache-Control", "no-store")
        if self.hsts:
            headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response


def _outbox_sweeper(stop: threading.Event, every: int) -> None:
    """Re-sends any outbox entries that couldn't reach SQS (for example during an outage)."""
    from app.db.session import get_sessionmaker
    from app.services.jobs import publish_pending
    from app.services.queues import get_queue_client

    while not stop.wait(every):
        try:
            publish_pending(get_sessionmaker(), get_queue_client())
        except Exception as exc:  # noqa: BLE001 - keep sweeping; the entries stay in the outbox
            log.warning("outbox sweep failed: %s", type(exc).__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    stop = threading.Event()
    if settings.environment != "test":
        threading.Thread(target=_outbox_sweeper, args=(stop, settings.outbox_sweep_seconds), daemon=True).start()
    yield
    stop.set()


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=logging.INFO)
    app = FastAPI(
        lifespan=lifespan,
        title="PictoHarbor API",
        version="0.4.0",
        docs_url=None if settings.environment == "production" else "/docs",
        redoc_url=None,
    )
    app.add_middleware(SecurityHeaders, hsts=settings.is_deployed)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-PictoHarbor-ID-Token"],
        max_age=600,
    )

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:
        # Log the type only; details can contain user data.
        log.error("Unhandled %s on %s %s", type(exc).__name__, request.method, request.url.path)
        return JSONResponse({"detail": "Something went wrong."}, status_code=500)

    @app.get("/api/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok", "ai_provider": settings.ai_provider}

    app.include_router(me.router)
    app.include_router(libraries.router)
    app.include_router(assets.router)
    app.include_router(uploads.router)
    app.include_router(admin.router)
    return app


app = create_app()
