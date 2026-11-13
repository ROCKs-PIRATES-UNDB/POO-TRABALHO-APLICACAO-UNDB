"""Contexto de uma ação: o instante e a fonte de identificadores.

O domínio nunca lê o relógio nem sorteia UUIDs por conta própria: quem chama (caso de uso,
teste ou seed) entrega um ``Contexto``. Isso deixa toda regra determinística e testável.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from app.core.tempo import exigir_com_fuso
from app.domain.erros import ErroDeValidacao


def instante_utc(valor: datetime, campo: str = "data") -> datetime:
    """Devolve ``valor`` em UTC; recusa data sem fuso (defeito B-02 do back-end original)."""
    try:
        return exigir_com_fuso(valor, campo)
    except ValueError as erro:
        raise ErroDeValidacao(str(erro)) from erro


@dataclass(frozen=True)
class Contexto:
    """``instante`` (sempre com fuso, normalizado para UTC) e ``novo_id`` (gerador de UUIDs)."""

    instante: datetime
    novo_id: Callable[[], UUID] = uuid4

    def __post_init__(self) -> None:
        object.__setattr__(self, "instante", instante_utc(self.instante, "instante"))

    def depois(self, delta: timedelta) -> Contexto:
        """Mesmo gerador de ids, instante deslocado (útil em testes e simulações)."""
        return replace(self, instante=self.instante + delta)
