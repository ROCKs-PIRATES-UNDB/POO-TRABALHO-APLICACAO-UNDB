"""A linha do tempo da carga: um relógio que só anda para frente e os passos que o fazem andar.

Os casos de uso recebem um relógio injetado. A carga entrega a eles um ``RelogioFixo`` (o mesmo
usado nos testes) e, antes de cada passo, o leva ao instante do passo. Os passos de todos os
cenários são ordenados por instante, então o histórico gravado é coerente: nenhum evento de uma
operação fica "no futuro" de outra e a ocupação dos recursos acompanha o tempo, como na vida real.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from itertools import count
from typing import Any

from app.core.tempo import RelogioFixo, exigir_com_fuso

# A ``Maquina`` (módulo ``maquina``) depende desta linha do tempo; para não fechar um ciclo de
# importação, o roteiro a trata como um objeto opaco: quem monta os passos sabe qual é.
Maquina = Any


class ErroDaDemonstracao(Exception):
    """A carga não pôde (ou não deve) continuar. A mensagem é para quem executa o comando."""


@dataclass(frozen=True)
class Passo:
    quando: datetime
    sequencia: int
    cenario: str
    descricao: str
    acao: Callable[[Maquina], None]


class Roteiro:
    """Reúne os passos de todos os cenários; a ordem de execução é (instante, ordem de criação)."""

    def __init__(self) -> None:
        self._passos: list[Passo] = []
        self._sequencia = count()

    def adicionar(
        self, quando: datetime, cenario: str, descricao: str, acao: Callable[[Maquina], None]
    ) -> None:
        self._passos.append(
            Passo(
                exigir_com_fuso(quando, "quando"), next(self._sequencia), cenario, descricao, acao
            )
        )

    def ordenados(self) -> list[Passo]:
        return sorted(self._passos, key=lambda p: (p.quando, p.sequencia))

    def __len__(self) -> int:
        return len(self._passos)

    @property
    def primeiro(self) -> datetime:
        return min(p.quando for p in self._passos)

    @property
    def ultimo(self) -> datetime:
        return max(p.quando for p in self._passos)


class LinhaDoTempo:
    """Relógio simulado que só avança, sobre ``RelogioFixo.avancar`` (sem relógio novo)."""

    def __init__(self, inicio: datetime) -> None:
        self.relogio = RelogioFixo(inicio)

    def ir_para(self, instante: datetime) -> None:
        delta = exigir_com_fuso(instante, "instante") - self.relogio.agora()
        if delta.total_seconds() < 0:
            raise ErroDaDemonstracao(
                "Passo fora de ordem na linha do tempo da carga (o relógio não volta)."
            )
        self.relogio.avancar(delta)
