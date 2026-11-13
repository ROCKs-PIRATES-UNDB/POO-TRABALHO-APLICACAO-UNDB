"""Dependências compartilhadas das rotas.

Settings e relógio ficam em ``app.state`` (definidos em ``create_app``), o que permite
trocá-los nos testes sem variáveis globais.
"""

from __future__ import annotations

from fastapi import Request

from app.core.config import Settings
from app.core.tempo import Relogio


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_relogio(request: Request) -> Relogio:
    return request.app.state.relogio
