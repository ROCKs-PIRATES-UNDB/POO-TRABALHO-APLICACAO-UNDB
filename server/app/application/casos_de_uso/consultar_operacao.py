"""Consultar uma operação (somente leitura): o que ficou gravado, com a vaga que ocupa."""

from __future__ import annotations

from uuid import UUID

from app.application.casos_de_uso.consultas import ESTADOS_ATIVOS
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


class ListarDetalhesDasOperacoesAtivas:
    """O detalhe (mesma visão de ``ConsultarOperacao``) de todas as operações ativas, de uma vez.

    Existe para o Terminal não precisar de um ``GET /operations/{id}`` por operação: a lista de
    operações ativas e os recursos são lidos UMA vez, na mesma unidade de trabalho, e cada visão
    é montada na memória. A regra de "ativa" é a de ``ListarOperacoes`` (``ESTADOS_ATIVOS``) e a
    ordem também (chegada mais antiga primeiro). Só leitura: nada é gravado.
    """

    def __init__(self, fabrica: FabricaDeUnidadeDeTrabalho) -> None:
        self._fabrica = fabrica

    def executar(self) -> list[VisaoDaOperacao]:
        with self._fabrica() as uow:  # sem commit: nada é gravado e a transação é desfeita
            operacoes = uow.operacoes.listar_por_estados(ESTADOS_ATIVOS)
            recursos = uow.recursos.carregar()
            return [visao_da(operacao, recursos) for operacao in operacoes]
