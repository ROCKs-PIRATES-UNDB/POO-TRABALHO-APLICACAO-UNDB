"""Tempo: relógio injetável e utilitários de data com fuso.

Todo instante do sistema é um ``datetime`` *com* fuso, guardado em UTC. O relógio é
injetado (em vez de chamar ``datetime.now()`` nas regras) para que testes e seeds sejam
determinísticos.

Este módulo só oferece as peças. Qual política aplicar a datas sem fuso vindas da API
(rejeitar com 422, por exemplo) será decidida e ligada na etapa B5.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Protocol


class Relogio(Protocol):
    def agora(self) -> datetime:
        """Instante atual, com fuso (UTC)."""
        ...


class RelogioSistema:
    def agora(self) -> datetime:
        return datetime.now(timezone.utc)


class RelogioFixo:
    """Relógio controlável, para testes e seeds."""

    def __init__(self, instante: datetime) -> None:
        self._instante = exigir_com_fuso(instante, "instante")

    def agora(self) -> datetime:
        return self._instante

    def avancar(self, delta: timedelta) -> None:
        self._instante = self._instante + delta


def tem_fuso(valor: datetime) -> bool:
    return valor.tzinfo is not None and valor.tzinfo.utcoffset(valor) is not None


def exigir_com_fuso(valor: datetime, campo: str = "data") -> datetime:
    """Devolve ``valor`` em UTC; recusa datas ingênuas (sem fuso)."""
    if not tem_fuso(valor):
        raise ValueError(
            f"{campo}: informe a data com fuso horário (ex.: 2026-11-06T13:00:00-03:00)"
        )
    return valor.astimezone(timezone.utc)
