"""O plano da carga: todos os passos (histórico e cenários ativos) e o que se espera deles."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from app.application.demonstracao_completa.ativas import construir_ativas
from app.application.demonstracao_completa.historico import construir_historico
from app.application.demonstracao_completa.linha_do_tempo import ErroDaDemonstracao, Roteiro
from app.application.demonstracao_completa.viagens import Viagem


@dataclass
class PlanoDaDemonstracao:
    agora: datetime
    roteiro: Roteiro
    historicas: list[Viagem]
    ativas: list[Viagem]

    @property
    def viagens(self) -> list[Viagem]:
        return [*self.historicas, *self.ativas]

    @property
    def operacoes_por_placa(self) -> Counter[str]:
        """Quantas operações cada placa deve ter ao fim da carga (a identidade da carga)."""
        return Counter(v.placa for v in self.viagens)

    @property
    def cenarios_por_placa(self) -> dict[str, list[str]]:
        """Cenários ativos de cada placa (o histórico é de todas)."""
        mapa: dict[str, list[str]] = {}
        for v in self.ativas:
            mapa.setdefault(v.placa, []).append(v.cenario)
        return mapa

    @property
    def transportadoras(self) -> set[str]:
        return {v.transportadora for v in self.viagens}

    @property
    def documentos(self) -> set[str]:
        return {v.motorista_documento for v in self.viagens}


def construir_plano(agora: datetime, fuso_do_terminal: str) -> PlanoDaDemonstracao:
    roteiro = Roteiro()
    historicas = construir_historico(roteiro, agora, fuso_do_terminal)
    ativas = construir_ativas(roteiro, agora)
    if roteiro.ultimo > agora:
        raise ErroDaDemonstracao("O plano da carga tem passos no futuro.")
    return PlanoDaDemonstracao(agora, roteiro, historicas, ativas)
