"""Consultar uma operação (somente leitura): o que ficou gravado, com a vaga que ocupa."""

from __future__ import annotations

from uuid import UUID

from app.application.casos_de_uso.visao import VisaoDaOperacao, visao_da
from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho


class ConsultarOperacao:
    def __init__(self, fabrica: FabricaDeUnidadeDeTrabalho) -> None:
        self._fabrica = fabrica

    def executar(self, operacao_id: UUID) -> VisaoDaOperacao:
        with self._fabrica() as uow:  # sem commit: nada é gravado e a transação é desfeita
            operacao = uow.operacoes.obter(operacao_id)
            recursos = uow.recursos.carregar()
            return visao_da(operacao, recursos)
