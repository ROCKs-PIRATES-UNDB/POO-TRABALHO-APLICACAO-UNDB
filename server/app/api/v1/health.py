"""Saúde do serviço.

- ``/health`` (liveness): o processo está de pé. Responde sem tocar no banco de dados.
- ``/health/ready`` (readiness): a API está apta a atender, isto é, o PostgreSQL responde a uma
  consulta trivial. Devolve 200 quando sim e 503 quando não, sem expor URL, usuário ou o erro do
  driver. Fica fora do esquema OpenAPI: é rota operacional (orquestrador/monitoramento) e não
  parte do contrato de negócio consumido pelo Front-End.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel

from app import __version__
from app.api.v1.deps import get_relogio, get_settings
from app.application.prontidao import SondaDoBanco
from app.core.config import Settings
from app.core.tempo import Relogio

router = APIRouter(tags=["Saúde"])

SERVICO = "terminal-portuario-server"


class SaudeResposta(BaseModel):
    status: Literal["ok"]
    servico: str
    versao: str
    ambiente: str
    agora: datetime


@router.get("/health", response_model=SaudeResposta, summary="Liveness do serviço")
def saude(
    settings: Annotated[Settings, Depends(get_settings)],
    relogio: Annotated[Relogio, Depends(get_relogio)],
) -> SaudeResposta:
    return SaudeResposta(
        status="ok",
        servico=SERVICO,
        versao=__version__,
        ambiente=settings.env,
        agora=relogio.agora(),
    )


_log = logging.getLogger(__name__)


class VerificacoesDaProntidao(BaseModel):
    banco: Literal["ok", "indisponivel", "nao_configurado"]


class ProntidaoResposta(BaseModel):
    status: Literal["ready", "unavailable"]
    servico: str
    versao: str
    agora: datetime
    verificacoes: VerificacoesDaProntidao


@router.get(
    "/health/ready",
    response_model=ProntidaoResposta,
    include_in_schema=False,
    summary="Readiness do serviço (verifica o banco)",
)
def prontidao(
    request: Request,
    response: Response,
    relogio: Annotated[Relogio, Depends(get_relogio)],
) -> ProntidaoResposta:
    sonda: SondaDoBanco | None = request.app.state.sonda_do_banco
    if sonda is None:
        banco: Literal["ok", "indisponivel", "nao_configurado"] = "nao_configurado"
    else:
        try:
            sonda.verificar()
            banco = "ok"
        except Exception as erro:  # qualquer falha de conexão/consulta = indisponível
            # Só o tipo do erro vai ao log: a mensagem do driver pode conter host e usuário.
            _log.warning("Readiness: banco indisponível (%s)", type(erro).__name__)
            banco = "indisponivel"
    pronta = banco == "ok"
    if not pronta:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ProntidaoResposta(
        status="ready" if pronta else "unavailable",
        servico=SERVICO,
        versao=__version__,
        agora=relogio.agora(),
        verificacoes=VerificacoesDaProntidao(banco=banco),
    )
