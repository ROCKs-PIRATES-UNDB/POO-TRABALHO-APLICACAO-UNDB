"""O que um caso de uso devolve: a operação e os recursos que ela ocupa agora.

Vaga, doca e equipamento: a alocação é a única fonte de ocupação (``Recursos.vaga_da``,
``doca_da`` e ``equipamento_da`` leem as alocações vigentes), então a visão nunca mostra um
recurso "preso" a uma operação que já terminou. Os objetos são do domínio; quem os transforma em
resposta (JSON) é a camada ``api``.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.operacao import Operacao
from app.domain.recursos import Doca, Equipamento, Recursos, Vaga


@dataclass(frozen=True)
class VisaoDaOperacao:
    operacao: Operacao
    vaga: Vaga | None
    doca: Doca | None = None
    equipamento: Equipamento | None = None


def visao_da(operacao: Operacao, recursos: Recursos) -> VisaoDaOperacao:
    return VisaoDaOperacao(
        operacao=operacao,
        vaga=recursos.vaga_da(operacao.id),
        doca=recursos.doca_da(operacao.id),
        equipamento=recursos.equipamento_da(operacao.id),
    )
