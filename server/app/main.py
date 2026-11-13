"""Ponto de entrada da API.

Execução local (a partir de ``server/``)::

    uvicorn app.main:create_app --factory --reload
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.v1.router import router as router_v1
from app.core.config import Settings, obter_settings
from app.core.logging import configurar_logging
from app.core.tempo import Relogio, RelogioSistema

PREFIXO_API = "/api/v1"


def create_app(settings: Settings | None = None, relogio: Relogio | None = None) -> FastAPI:
    settings = settings or obter_settings()
    configurar_logging(settings.log_level)

    app = FastAPI(
        title="Terminal Portuário — API",
        version=__version__,
        docs_url=f"{PREFIXO_API}/docs",
        redoc_url=None,
        openapi_url=f"{PREFIXO_API}/openapi.json",
    )
    app.state.settings = settings
    app.state.relogio = relogio or RelogioSistema()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "Accept"],
    )
    app.include_router(router_v1, prefix=PREFIXO_API)
    return app
