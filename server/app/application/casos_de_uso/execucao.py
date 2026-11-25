"""Execução da operação (B6): iniciar/retomar, interromper, cancelar, finalizar e liberar.

Todas seguem o mesmo roteiro (o mesmo da B5):

1. a função do responsável é conferida ANTES de qualquer trava (quem não pode não enfileira);
2. a operação é travada primeiro e os recursos depois (ordem de bloqueio da B4);
3. a decisão é do domínio, pela porta única (``ServicoDominioTerminal`` atrás do proxy de funções);
4. a operação e os recursos são gravados na MESMA transação, que só termina em
   ``confirmar_se_consistente`` (invariantes conferidas antes do ``COMMIT``).

Ocupação de recurso vem só da alocação: ao terminar a execução (finalizar), cancelar ou liberar,
``liberar_da_operacao`` devolve vaga, doca e equipamento na mesma transação em que a etapa muda.
``AGUARDANDO_LIBERACAO`` continua sendo operação ATIVA (o caminhão ainda está no terminal até a
liberação efetiva), mas já não segura recurso nenhum.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from app.application.casos_de_uso.visao import VisaoDaOperacao, visao_da
from app.application.invariantes import confirmar_se_consistente
from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho, UnidadeDeTrabalho
from app.core.tempo import Relogio
from app.domain.alocacao import ResultadoInicio, SelecaoDeRecursos
from app.domain.cadastro import Funcionario
from app.domain.contexto import Contexto
from app.domain.operacao import Operacao
from app.domain.permissoes import (
    CANCELAR,
    FINALIZAR_OPERACAO,
    INICIAR_OPERACAO,
    INTERROMPER,
    LIBERAR_CAMINHAO,
    POLITICA_VIGENTE,
    PoliticaDeFuncoes,
    ServicoComControleDeFuncao,
)
from app.domain.recursos import Recursos
from app.domain.servico import ServicoDominioTerminal
from app.domain.tipos import ImpactoOcorrencia, SeveridadeOcorrencia


@dataclass(frozen=True)
class ComandoDaOperacao:
    operacao_id: UUID
    responsavel_id: UUID


@dataclass(frozen=True)
class ComandoInterromper:
    operacao_id: UUID
    responsavel_id: UUID
    descricao: str
    equipamento_quebrado: bool = False
    severidade: SeveridadeOcorrencia | None = None
    impacto: ImpactoOcorrencia | None = None


@dataclass(frozen=True)
class ComandoCancelar:
    operacao_id: UUID
    responsavel_id: UUID
    motivo: str


@dataclass(frozen=True)
class ResultadoDoInicio:
    """``iniciada=False`` não é erro: ficou AGUARDANDO_RECURSO e ``faltando`` diz o que falta."""

    visao: VisaoDaOperacao
    iniciada: bool
    retomada: bool
    faltando: tuple[str, ...]


class _CasoDeExecucao:
    ACAO: str

    def __init__(
        self,
        fabrica: FabricaDeUnidadeDeTrabalho,
        relogio: Relogio,
        politica: PoliticaDeFuncoes = POLITICA_VIGENTE,
    ) -> None:
        self._fabrica = fabrica
        self._relogio = relogio
        self._politica = politica

    def _abrir(
        self, uow: UnidadeDeTrabalho, operacao_id: UUID, responsavel_id: UUID
    ) -> tuple[Funcionario, Operacao, Recursos, ServicoComControleDeFuncao]:
        responsavel = uow.funcionarios.obter(responsavel_id)
        self._politica.verificar(self.ACAO, responsavel)  # antes de travar nada
        operacao = uow.operacoes.obter(operacao_id, bloquear=True)
        recursos = uow.recursos.carregar(bloquear=True)
        servico = ServicoComControleDeFuncao(ServicoDominioTerminal(recursos), self._politica)
        return responsavel, operacao, recursos, servico

    def _gravar(
        self, uow: UnidadeDeTrabalho, operacao: Operacao, recursos: Recursos, ctx: Contexto
    ):
        uow.operacoes.salvar(operacao)
        uow.recursos.salvar(recursos, ctx.instante)
        confirmar_se_consistente(uow, [operacao], recursos)


class IniciarOperacao(_CasoDeExecucao):
    """Inicia (ou retoma) a execução, reservando vaga, doca e equipamento de uma vez.

    Sem conjunto completo, nada é reservado: a operação vai a ``AGUARDANDO_RECURSO`` (gravado) e
    o resultado diz o que faltou. O operador precisa ser habilitado para o tipo da operação (RF03).
    """

    ACAO = INICIAR_OPERACAO

    def executar(self, comando: ComandoDaOperacao) -> ResultadoDoInicio:
        ctx = Contexto(instante=self._relogio.agora())
        with self._fabrica() as uow:
            operador, operacao, recursos, servico = self._abrir(
                uow, comando.operacao_id, comando.responsavel_id
            )
            resultado: ResultadoInicio = servico.iniciar_operacao(operacao, operador, ctx)
            self._gravar(uow, operacao, recursos, ctx)
        return ResultadoDoInicio(
            visao=visao_da(operacao, recursos),
            iniciada=resultado.iniciada,
            retomada=resultado.retomada,
            faltando=resultado.selecao.faltando,
        )


class PrevisaoDeAlocacao(_CasoDeExecucao):
    """O conjunto que seria reservado agora, sem reservar nem gravar (consulta)."""

    ACAO = INICIAR_OPERACAO

    def executar(self, comando: ComandoDaOperacao) -> SelecaoDeRecursos:
        with self._fabrica() as uow:
            responsavel = uow.funcionarios.obter(comando.responsavel_id)
            self._politica.verificar(self.ACAO, responsavel)
            operacao = uow.operacoes.obter(comando.operacao_id)
            recursos = uow.recursos.carregar()
            return ServicoDominioTerminal(recursos).previa_alocacao(operacao)


class InterromperOperacao(_CasoDeExecucao):
    """Interrompe: abre a ocorrência, libera doca e equipamento e MANTÉM a vaga."""

    ACAO = INTERROMPER

    def executar(self, comando: ComandoInterromper) -> VisaoDaOperacao:
        ctx = Contexto(instante=self._relogio.agora())
        with self._fabrica() as uow:
            responsavel, operacao, recursos, servico = self._abrir(
                uow, comando.operacao_id, comando.responsavel_id
            )
            servico.interromper(
                operacao,
                comando.descricao,
                responsavel,
                ctx,
                equipamento_quebrado=comando.equipamento_quebrado,
                severidade=comando.severidade,
                impacto=comando.impacto,
            )
            self._gravar(uow, operacao, recursos, ctx)
        return visao_da(operacao, recursos)


class CancelarOperacao(_CasoDeExecucao):
    """Cancela com motivo (em andamento, interrompa antes) e libera TODOS os recursos."""

    ACAO = CANCELAR

    def executar(self, comando: ComandoCancelar) -> VisaoDaOperacao:
        ctx = Contexto(instante=self._relogio.agora())
        with self._fabrica() as uow:
            responsavel, operacao, recursos, servico = self._abrir(
                uow, comando.operacao_id, comando.responsavel_id
            )
            servico.cancelar(operacao, comando.motivo, responsavel, ctx)
            self._gravar(uow, operacao, recursos, ctx)
        return visao_da(operacao, recursos)


class FinalizarOperacao(_CasoDeExecucao):
    """Conclui a execução: vai a AGUARDANDO_LIBERACAO e devolve vaga, doca e equipamento."""

    ACAO = FINALIZAR_OPERACAO

    def executar(self, comando: ComandoDaOperacao) -> VisaoDaOperacao:
        ctx = Contexto(instante=self._relogio.agora())
        with self._fabrica() as uow:
            responsavel, operacao, recursos, servico = self._abrir(
                uow, comando.operacao_id, comando.responsavel_id
            )
            servico.finalizar_operacao(operacao, responsavel, ctx)
            self._gravar(uow, operacao, recursos, ctx)
        return visao_da(operacao, recursos)


class LiberarCaminhao(_CasoDeExecucao):
    """Liberação efetiva: AGUARDANDO_LIBERACAO -> FINALIZADO (a operação deixa de estar ativa)."""

    ACAO = LIBERAR_CAMINHAO

    def executar(self, comando: ComandoDaOperacao) -> VisaoDaOperacao:
        ctx = Contexto(instante=self._relogio.agora())
        with self._fabrica() as uow:
            responsavel, operacao, recursos, servico = self._abrir(
                uow, comando.operacao_id, comando.responsavel_id
            )
            servico.liberar_caminhao(operacao, responsavel, ctx)
            self._gravar(uow, operacao, recursos, ctx)
        return visao_da(operacao, recursos)
