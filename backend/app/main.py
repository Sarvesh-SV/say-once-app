from __future__ import annotations

from contextlib import asynccontextmanager
import logging
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.deps import build_container
from app.api.routes import router
from app.config import Settings, get_settings
from app.db.repository import RepositoryError


def _configure_logging() -> None:
    app_logger = logging.getLogger("app")
    if not logging.getLogger().handlers and not app_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("%(levelname)s:     %(name)s - %(message)s")
        )
        app_logger.addHandler(handler)
        app_logger.setLevel(logging.INFO)


def create_app(settings: Settings | None = None) -> FastAPI:
    _configure_logging()
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        container = build_container(cfg)
        app.state.container = container
        try:
            yield
        finally:
            container.close()

    app = FastAPI(
        title="SayOnceKirana Billing Agent",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(RepositoryError)
    async def repo_error_handler(_request: Request, exc: RepositoryError):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

    app.include_router(router)
    return app


app = create_app()
