"""Fila de atendimento com prioridade (padrão Strategy).

``PoliticaFila`` é a estratégia de pontuação: soma o peso de cada característica da carga e
acrescenta um bônus por minuto de espera, para que ninguém espere para sempre. ``FilaAtendimento``
ordena com ela. Trocar a política não exige mexer na ordenação.

Pesos padrão e bônus são os do back-end original e do Front. Na ordenação, o desempate é a
chegada mais antiga e, por fim, o id (para o resultado ser sempre o mesmo).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from types import MappingProxyType

from app.domain.contexto import instante_utc
from app.domain.erros import ErroDeValidacao
from app.domain.fluxo import ESTADOS_NA_FILA
from app.domain.operacao import Operacao
from app.domain.tipos import CaracteristicaCarga

PESOS_PADRAO: Mapping[CaracteristicaCarga, int] = MappingProxyType(
    {
        CaracteristicaCarga.PRIORITARIA: 100,
        CaracteristicaCarga.PERIGOSA: 50,
        CaracteristicaCarga.REFRIGERADA: 30,
        CaracteristicaCarga.FRAGIL: 20,
        CaracteristicaCarga.COMUM: 0,
    }
)
BONUS_POR_MINUTO_PADRAO = 0.5

FATOR_ESPERA = "espera"


@dataclass(frozen=True)
class FatorPontuacao:
    """Uma parcela da pontuação: uma característica da carga ou a espera."""

    origem: str
    pontos: float


@dataclass(frozen=True)
class PoliticaFila:
    pesos: Mapping[CaracteristicaCarga, int] = field(default_factory=lambda: PESOS_PADRAO)
    bonus_por_minuto: float = BONUS_POR_MINUTO_PADRAO

    def __post_init__(self) -> None:
        if not self.bonus_por_minuto > 0:
            raise ErroDeValidacao("O bônus por minuto de espera deve ser positivo.")
        object.__setattr__(self, "pesos", MappingProxyType(dict(self.pesos)))

    @staticmethod
    def espera_em_minutos(chegada_em: datetime, agora: datetime) -> float:
        """Minutos de espera, nunca negativos (relógio atrasado não gera pontuação negativa)."""
        decorrido = instante_utc(agora, "agora") - instante_utc(chegada_em, "chegada_em")
        return max(0.0, decorrido.total_seconds() / 60)

    def fatores(
        self,
        caracteristicas: Iterable[CaracteristicaCarga],
        chegada_em: datetime,
        agora: datetime,
    ) -> tuple[FatorPontuacao, ...]:
        itens = [
            FatorPontuacao(c.value, float(self.pesos.get(c, 0)))
            for c in sorted(set(caracteristicas), key=lambda c: c.value)
        ]
        espera = self.espera_em_minutos(chegada_em, agora)
        itens.append(FatorPontuacao(FATOR_ESPERA, espera * self.bonus_por_minuto))
        return tuple(itens)

    def pontuacao(
        self,
        caracteristicas: Iterable[CaracteristicaCarga],
        chegada_em: datetime,
        agora: datetime,
    ) -> float:
        return sum(f.pontos for f in self.fatores(caracteristicas, chegada_em, agora))


@dataclass(frozen=True)
class ItemFila:
    operacao: Operacao
    posicao: int
    espera_minutos: float
    pontuacao: float
    fatores: tuple[FatorPontuacao, ...]


class FilaAtendimento:
    def __init__(self, politica: PoliticaFila | None = None) -> None:
        self.politica = politica or PoliticaFila()

    def ordenar(self, operacoes: Iterable[Operacao], agora: datetime) -> list[ItemFila]:
        """Só entram ``AGUARDANDO_ENTRADA``, ``NO_PATIO`` e ``AGUARDANDO_RECURSO``."""
        calculados = []
        for operacao in operacoes:
            if operacao.estado not in ESTADOS_NA_FILA:
                continue
            fatores = self.politica.fatores(
                operacao.carga.caracteristicas, operacao.chegada_em, agora
            )
            calculados.append((operacao, fatores, sum(f.pontos for f in fatores)))
        calculados.sort(key=lambda c: (-c[2], c[0].chegada_em, str(c[0].id)))
        return [
            ItemFila(
                operacao=operacao,
                posicao=posicao,
                espera_minutos=self.politica.espera_em_minutos(operacao.chegada_em, agora),
                pontuacao=pontos,
                fatores=fatores,
            )
            for posicao, (operacao, fatores, pontos) in enumerate(calculados, start=1)
        ]
