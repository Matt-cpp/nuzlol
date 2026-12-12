"""Application FastAPI. Lancement : `uvicorn nuzlol.api.app:app`."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from nuzlol.api.container import Container, build_container
from nuzlol.api.errors import install_error_handlers
from nuzlol.api.routes import auth, invites, me, meta, rulesets, runs
from nuzlol.api.security import OriginCheckMiddleware
from nuzlol.settings import Settings, get_settings


def create_app(container: Container | None = None, settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        if container is not None:
            yield
            return
        built = await build_container(settings or get_settings())
        app.state.container = built
        try:
            yield
        finally:
            await built.close()

    app = FastAPI(
        title="Nuzlocke LoL",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    if container is not None:
        app.state.container = container
    install_error_handlers(app)
    app.add_middleware(OriginCheckMiddleware)
    for module in (auth, me, runs, invites, rulesets, meta):
        app.include_router(module.router)
    return app


def __getattr__(name: str) -> FastAPI:
    # `uvicorn nuzlol.api.app:app` : l'application n'est construite qu'à la demande.
    if name == "app":
        return create_app()
    raise AttributeError(name)
