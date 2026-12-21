"""FastAPI application entrypoint."""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.routes import assistant_tracker, auth, cards, documents, forex, hidden_fees
from app.core.cache import get_cache
from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.core.middleware import RateLimitMiddleware, SecurityHeadersMiddleware
from app.database import session as dbsession
from app.database.seed import seed_all

log = logging.getLogger("forexlens")
logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    if dbsession.engine.dialect.name == "sqlite" or os.environ.get("VERCEL"):
        # Dev/test and Vercel serverless convenience (idempotent checkfirst=True); Docker uses Alembic migrations.
        import app.models  # noqa: F401

        dbsession.Base.metadata.create_all(dbsession.engine)
    if settings.seed_on_startup:
        from sqlalchemy.exc import IntegrityError

        with dbsession.SessionLocal() as db:
            try:
                seed_all(db)
            except IntegrityError:
                db.rollback()
                log.info("Concurrent startup seed detected; skipping duplicate seed.")
    log.info("ForexLens API ready (cache=%s, rates=%s)", get_cache().backend, settings.rate_provider)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="ForexLens API",
        version="1.0.0",
        description=(
            "Forex cost transparency for Indian consumers. **Rates are reference rates, not guaranteed transaction "
            "rates; all costs are estimates.** Fee records carry a verification status (verified, unverified, demo)."
        ),
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )
    register_error_handlers(app)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {"field": ".".join(str(p) for p in e["loc"] if p != "body"), "message": e["msg"]}
            for e in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={"error": {"code": "validation_error", "message": "Invalid input", "details": {"errors": errors}}},
        )

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        log.exception("Unhandled error", exc_info=exc)
        return JSONResponse(
            status_code=500,
            content={"error": {"code": "internal_error", "message": "Something went wrong", "details": {}}},
        )

    api = APIRouter(prefix=settings.api_prefix)
    for r in (
        auth.router,
        forex.router,
        cards.router,
        hidden_fees.router,
        documents.router,
        assistant_tracker.assistant,
        assistant_tracker.tracker,
    ):
        api.include_router(r)

    @api.get("/health", tags=["system"], summary="Liveness and dependency status")
    def health():
        from app.services.ai_service import _llm
        from app.services.forex_service import get_rate_provider

        try:
            with dbsession.SessionLocal() as db:
                db.execute(text("select 1"))
            db_ok = True
        except Exception:  # noqa: BLE001
            db_ok = False
        return {
            "status": "ok" if db_ok else "degraded",
            "database": "up" if db_ok else "down",
            "database_dialect": dbsession.engine.dialect.name,
            "cache": get_cache().backend,
            "rate_provider": get_rate_provider().name,
            "assistant_mode": "llm:" + _llm().name if _llm() else "retrieval-only",
            "environment": settings.environment,
        }

    @app.get("/", include_in_schema=False)
    def root():
        return {
            "app": "ForexLens API",
            "tagline": "See Beyond Exchange Rates.",
            "frontend_url": "http://localhost:5173",
            "docs": "/docs",
            "health": "/api/v1/health",
        }

    app.include_router(api)
    return app


app = create_app()
