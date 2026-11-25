"""Ponto de entrada da API.

Execução local (a partir de ``server/``)::

    uvicorn app.main:create_app --factory --reload

Banco de dados: se ``DATABASE_URL`` estiver definida, o engine é criado ao subir (``lifespan``) e
descartado ao parar; cada requisição usa uma unidade de trabalho própria. Sem ``DATABASE_URL``, a
API sobe e responde ``/health``, e as rotas que usam o banco respondem 503. Os testes injetam a
fábrica de unidades de trabalho (``fabrica_de_uow``) e o relógio.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.v1.erros import registrar_tratadores
from app.api.v1.router import router as router_v1
from app.application.autenticacao import EmissorDeToken, ServicoDeSenha
from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho
from app.core.config import Settings, obter_settings
from app.core.logging import configurar_logging
from app.core.tempo import Relogio, RelogioSistema
from app.infrastructure.db.engine import criar_engine
from app.infrastructure.db.uow import criar_fabrica_de_uow
from app.infrastructure.seguranca.senha import ServicoDeSenhaArgon2
from app.infrastructure.seguranca.token import EmissorDeTokenJwt

PREFIXO_API = "/api/v1"


@asynccontextmanager
async def _ciclo_de_vida(app: FastAPI) -> AsyncIterator[None]:
    """Abre o engine ao subir (se não veio uma fábrica pronta) e o descarta ao parar."""
    settings: Settings = app.state.settings
    engine = None
    if app.state.fabrica_de_uow is None and settings.database_url:
        engine = criar_engine(settings.database_url)
        app.state.fabrica_de_uow = criar_fabrica_de_uow(engine)
    try:
        yield
    finally:
        if engine is not None:
            app.state.fabrica_de_uow = None
            engine.dispose()


def create_app(
    settings: Settings | None = None,
    relogio: Relogio | None = None,
    fabrica_de_uow: FabricaDeUnidadeDeTrabalho | None = None,
    servico_de_senha: ServicoDeSenha | None = None,
    emissor_de_token: EmissorDeToken | None = None,
) -> FastAPI:
    settings = settings or obter_settings()
    configurar_logging(settings.log_level)

    app = FastAPI(
        title="Terminal Portuário — API",
        version=__version__,
        docs_url=f"{PREFIXO_API}/docs",
        redoc_url=None,
        openapi_url=f"{PREFIXO_API}/openapi.json",
        lifespan=_ciclo_de_vida,
    )
    app.state.settings = settings
    app.state.relogio = relogio or RelogioSistema()
    app.state.fabrica_de_uow = fabrica_de_uow
    # Autenticação (D5-R). Sem ``AUTH_SECRET_KEY`` não há emissor: login e rotas protegidas
    # respondem 503, nunca "abertas". Os testes injetam um hasher barato e um emissor próprio.
    app.state.servico_de_senha = servico_de_senha or ServicoDeSenhaArgon2()
    if emissor_de_token is None and settings.auth_secret_key is not None:
        emissor_de_token = EmissorDeTokenJwt(
            settings.auth_secret_key.get_secret_value(),
            timedelta(minutes=settings.auth_token_ttl_minutes),
        )
    app.state.emissor_de_token = emissor_de_token

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "Accept", "Authorization"],
    )
    registrar_tratadores(app)
    app.include_router(router_v1, prefix=PREFIXO_API)
    return app
