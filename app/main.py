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


CLEANUP_EVERY_SECONDS = 24 * 60 * 60


def _outbox_sweeper(stop: threading.Event, every: int, recover_every: int, stale_seconds: int) -> None:
    """Background loop in the API.

    Every `every` seconds it re-sends outbox entries that couldn't reach the queue. Every
    `recover_every` seconds it re-queues jobs whose message was lost. Once a day it queues the
    expired-upload cleanup (self-hosted servers have no external scheduler).
    """
    import time

    from app.db.session import get_sessionmaker
    from app.services.jobs import enqueue, publish_pending, recover_stuck
    from app.services.queues import get_queue_client

    last_recovery = time.monotonic()
    last_cleanup = time.monotonic() - CLEANUP_EVERY_SECONDS + 600  # first cleanup 10 minutes after start
    while not stop.wait(every):
        try:
            now = time.monotonic()
            if now - last_cleanup >= CLEANUP_EVERY_SECONDS:
                last_cleanup = now
                with get_sessionmaker()() as db:
                    enqueue(db, "cleanup_uploads")
                    db.commit()
            if now - last_recovery >= recover_every:
                last_recovery = now
                recover_stuck(get_sessionmaker(), get_queue_client(), stale_seconds=stale_seconds)
            publish_pending(get_sessionmaker(), get_queue_client())
        except Exception as exc:  # noqa: BLE001 - keep sweeping; the entries stay in the outbox
            log.warning("outbox sweep failed: %s", type(exc).__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    stop = threading.Event()
    if settings.environment != "test":
        threading.Thread(
            target=_outbox_sweeper,
            args=(stop, settings.outbox_sweep_seconds, settings.job_recovery_seconds, settings.job_stale_seconds),
            daemon=True,
        ).start()
    yield
    stop.set()


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=logging.INFO)
    app = FastAPI(
        lifespan=lifespan,
        title="PictoHarbor API",
        version="0.8.0",
        docs_url=None if settings.environment == "production" else "/docs",
        redoc_url=None,
    )
    app.add_middleware(SecurityHeaders, hsts=settings.is_deployed)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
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
