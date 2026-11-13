"""Saúde do serviço (liveness): responde sem tocar no banco de dados.

A verificação de prontidão (``/health/ready``, que consulta o PostgreSQL) entra com o
banco, na etapa B3.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app import __version__
from app.api.v1.deps import get_relogio, get_settings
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
