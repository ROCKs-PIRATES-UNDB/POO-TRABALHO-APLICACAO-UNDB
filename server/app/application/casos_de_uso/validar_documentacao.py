"""Validar a documentação de uma operação na triagem (B5, fluxo 5.2; B5.1: D1, D2).

A documentação é, no modelo atual, uma condição regular ou irregular da operação (D8 não a promove a
entidade): não há tipos de documento nem campos além de ``regular`` e uma observação opcional. A
regra é do domínio (``Operacao.validar_documentacao``):

- só na etapa ``AGUARDANDO_DOCUMENTACAO``;
- **regular**: vai a ``AGUARDANDO_INSPECAO`` se a inspeção é obrigatória e ainda não foi aprovada
  (D1), senão a ``AGUARDANDO_ENTRADA``;
- **irregular**: mantém a etapa e mantém UMA ocorrência ``DOCUMENTACAO_IRREGULAR`` aberta (D2):
  validar de novo uma documentação ainda irregular não abre outra, e a nova verificação fica no
  histórico (evento ``DOCUMENTACAO``) com a observação informada.

A operação é lida com bloqueio: duas pessoas validando a mesma operação se enfileiram, e a segunda
enxerga o resultado da primeira. O índice único parcial do banco é a segunda defesa.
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
    VALIDAR_DOCUMENTACAO,
    PoliticaDeFuncoes,
    ServicoDeTriagemComControleDeFuncao,
)
from app.domain.triagem import ServicoDeTriagem


@dataclass(frozen=True)
class ComandoValidarDocumentacao:
    operacao_id: UUID
    regular: bool
    responsavel_id: UUID
    observacao: str | None = None


class ValidarDocumentacao:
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

    def executar(self, comando: ComandoValidarDocumentacao) -> VisaoDaOperacao:
        ctx = Contexto(instante=self._relogio.agora())
        with self._fabrica() as uow:
            responsavel = uow.funcionarios.obter(comando.responsavel_id)
            self._politica.verificar(VALIDAR_DOCUMENTACAO, responsavel)  # antes de travar nada
            operacao = uow.operacoes.obter(comando.operacao_id, bloquear=True)
            recursos = uow.recursos.carregar()
            self._triagem.validar_documentacao(
                operacao, comando.regular, responsavel, ctx, comando.observacao
            )
            uow.operacoes.salvar(operacao)
            confirmar_se_consistente(uow, [operacao], recursos)
        return visao_da(operacao, recursos)
