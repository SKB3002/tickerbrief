"""FastAPI application factory for the Equity Research Agent.

Responsibilities:
  1. create_app() wires together all application components in the correct order.
  2. The lifespan context manager handles startup and shutdown lifecycle events.
  3. Middleware is registered here (CORS, request logging).
  4. The central api_router is mounted under settings.api_prefix.

Usage (development)::

    uvicorn app.main:app --reload

Usage (production)::

    gunicorn app.main:app -k uvicorn.workers.UvicornWorker
"""

from contextlib import asynccontextmanager
from typing import AsyncIterator

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import settings
from app.core.logging import setup_logging
from app.middleware.request_logging_middleware import RequestLoggingMiddleware

log = structlog.stdlib.get_logger()


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Manage application startup and shutdown lifecycle.

    On startup: verify database connectivity and emit a startup log.
    On shutdown: emit a shutdown log (connection pools are closed by SQLAlchemy GC).
    """
    from app.core.database import Database

    db = Database.get_instance()
    await db.verify_connection()

    log.info("startup_complete", env=settings.env, api_prefix=settings.api_prefix)

    yield

    log.info("shutdown_complete")


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application instance.

    Returns:
        A fully configured FastAPI application ready to be served.
    """
    setup_logging(debug=settings.debug)

    application = FastAPI(
        title="Equity Research Agent",
        description="AI-powered equity research and financial analysis API.",
        version="0.1.0",
        docs_url=f"{settings.api_prefix}/docs",
        redoc_url=f"{settings.api_prefix}/redoc",
        openapi_url=f"{settings.api_prefix}/openapi.json",
        lifespan=lifespan,
    )

    # CORS — wildcard is acceptable during development.
    # Restrict allow_origins to trusted domains before production deployment.
    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.add_middleware(RequestLoggingMiddleware)

    application.include_router(api_router, prefix=settings.api_prefix)

    return application


app = create_app()
