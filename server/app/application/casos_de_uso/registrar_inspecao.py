"""Registrar o resultado da inspeção de uma operação (B5, fluxo 5.3).

O critério de aprovação (D9) não é decidido pelo sistema: o inspetor informa o ``resultado`` (texto
obrigatório) e se foi ``aprovada``. A regra do domínio (``Operacao.registrar_inspecao``): só na
etapa ``AGUARDANDO_INSPECAO``; aprovada leva a ``AGUARDANDO_ENTRADA``; **reprovada mantém a
operação em ``AGUARDANDO_INSPECAO``** (D1): reprovação não é irregularidade documental, o caminhão
não entra no pátio e uma nova inspeção (reinspeção) é o caminho. A reprovação fica registrada
(inspeção imutável com responsável, resultado e instante, mais o evento ``INSPECAO``). Resultado
vazio é recusado sem nenhuma mudança.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from app.application.casos_de_uso.visao import VisaoDaOperacao, visao_da
from app.application.invariantes import confirmar_se_consistente
from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho
from app.core.tempo import Relogio
from app.domain.contexto import Contexto
from app.domain.permissoes import (
    POLITICA_VIGENTE,
    REGISTRAR_INSPECAO,
    PoliticaDeFuncoes,
    ServicoDeTriagemComControleDeFuncao,
)
from app.domain.triagem import ServicoDeTriagem


@dataclass(frozen=True)
class ComandoRegistrarInspecao:
    operacao_id: UUID
    resultado: str
    aprovada: bool
    responsavel_id: UUID


class RegistrarInspecao:
    def __init__(
        self,
        fabrica: FabricaDeUnidadeDeTrabalho,
        relogio: Relogio,
        triagem: ServicoDeTriagem | ServicoDeTriagemComControleDeFuncao | None = None,
        politica: PoliticaDeFuncoes = POLITICA_VIGENTE,
    ) -> None:
        self._fabrica = fabrica
        self._relogio = relogio
        self._politica = politica
        self._triagem = triagem or ServicoDeTriagemComControleDeFuncao(politica=politica)

    def executar(self, comando: ComandoRegistrarInspecao) -> VisaoDaOperacao:
        ctx = Contexto(instante=self._relogio.agora())
        with self._fabrica() as uow:
            responsavel = uow.funcionarios.obter(comando.responsavel_id)
            self._politica.verificar(REGISTRAR_INSPECAO, responsavel)  # antes de travar nada
            operacao = uow.operacoes.obter(comando.operacao_id, bloquear=True)
            recursos = uow.recursos.carregar()
            self._triagem.registrar_inspecao(
                operacao, comando.resultado, comando.aprovada, responsavel, ctx
            )
            uow.operacoes.salvar(operacao)
            confirmar_se_consistente(uow, [operacao], recursos)
        return visao_da(operacao, recursos)
