"""FastAPI application."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, demo, evals, events, health, kb, labels, metrics, policy, stream, tickets
from app.api.auth import check_auth_config
from app.core.db import dispose_engine
from app.core.logging import configure_logging
from app.core.settings import get_settings


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
    configure_logging()
    check_auth_config()
    yield
    await dispose_engine()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(
        title="Calora support-triage API",
        version="0.1.0",
        description="AI support-ticket triage: the model proposes, code decides.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health.router)
    app.include_router(events.router)
    app.include_router(tickets.router)
    for module in (kb, metrics, policy, evals, labels, demo, stream, auth):
        app.include_router(module.router)
    return app


app = create_app()
