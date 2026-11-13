"""A operação: o ciclo de vida de um caminhão no terminal.

``Operacao`` guarda o estado do fluxo, o histórico e os registros, e valida o que é só dela
(transições, etapa em que cada ação é permitida, textos obrigatórios). NÃO decide recursos: a
escolha e a reserva de vaga, doca e equipamento ficam em ``alocacao.py`` e ``servico.py``, que
consultam ``Recursos``.

Toda mudança valida ANTES de alterar. Se levantar erro, a operação continua exatamente como
estava (sem evento parcial, sem estado trocado).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from app.domain.cadastro import Caminhao, Carga, Motorista
from app.domain.contexto import Contexto, instante_utc
from app.domain.erros import ErroDeDominio, ErroDeValidacao, NaoEncontrado, TransicaoInvalida
from app.domain.fluxo import (
    ESTADOS_ATIVOS,
    TRANSICOES,
    EstadoFluxo,
    estado_inicial,
)
from app.domain.registros import EventoHistorico, Inspecao, Interrupcao, Ocorrencia
from app.domain.tipos import (
    AcaoOperacao,
    DesfechoInterrupcao,
    EstadoCaminhao,
    ImpactoOcorrencia,
    SeveridadeOcorrencia,
    TipoEvento,
    TipoOcorrencia,
    TipoOperacao,
    TipoRecurso,
)

E = EstadoCaminhao


def limpar_descricao_interrupcao(descricao: str) -> str:
    if not isinstance(descricao, str) or not descricao.strip():
        raise ErroDeDominio("Informe a descrição da interrupção.")
    return descricao.strip()


def _arredondar_minutos(duracao: timedelta) -> int:
    """Minutos inteiros, meio para cima (como ``Math.round`` do Front)."""
    return int(max(0.0, duracao.total_seconds()) / 60 + 0.5)


@dataclass
class Operacao:
    id: UUID
    caminhao: Caminhao
    motorista: Motorista  # D7.1: quem conduz NESTA viagem (o caminhão não guarda motorista)
    carga: Carga
    tipo: TipoOperacao
    chegada_em: datetime
    estado: EstadoCaminhao
    documentacao_regular: bool
    exige_inspecao: bool = False
    responsavel_id: UUID | None = None
    iniciada_em: datetime | None = None
    finalizada_em: datetime | None = None
    cancelada: bool = False
    motivo_cancelamento: str | None = None
    # Tempo efetivamente operado, somado por trechos EM_OPERACAO (paradas não contam).
    tempo_operado: timedelta = timedelta(0)
    trecho_iniciado_em: datetime | None = None

    _historico: list[EventoHistorico] = field(default_factory=list, init=False, repr=False)
    _inspecoes: list[Inspecao] = field(default_factory=list, init=False, repr=False)
    _ocorrencias: list[Ocorrencia] = field(default_factory=list, init=False, repr=False)
    _interrupcoes: list[Interrupcao] = field(default_factory=list, init=False, repr=False)

    def __post_init__(self) -> None:
        self.chegada_em = instante_utc(self.chegada_em, "chegada_em")
        if self.iniciada_em is not None:
            self.iniciada_em = instante_utc(self.iniciada_em, "iniciada_em")
        if self.finalizada_em is not None:
            self.finalizada_em = instante_utc(self.finalizada_em, "finalizada_em")
        if self.trecho_iniciado_em is not None:
            self.trecho_iniciado_em = instante_utc(self.trecho_iniciado_em, "trecho_iniciado_em")

    @classmethod
    def reconstituir(
        cls,
        *,
        historico: list[EventoHistorico] | None = None,
        inspecoes: list[Inspecao] | None = None,
        ocorrencias: list[Ocorrencia] | None = None,
        interrupcoes: list[Interrupcao] | None = None,
        **campos,  # noqa: ANN003
    ) -> Operacao:
        """Monta uma operação já existente (leitura do banco) sem gerar eventos novos."""
        operacao = cls(**campos)
        operacao._historico.extend(historico or [])
        operacao._inspecoes.extend(inspecoes or [])
        operacao._ocorrencias.extend(ocorrencias or [])
        operacao._interrupcoes.extend(interrupcoes or [])
        return operacao

    # --- leitura -----------------------------------------------------------------------------
    @property
    def historico(self) -> tuple[EventoHistorico, ...]:
        return tuple(self._historico)

    @property
    def inspecoes(self) -> tuple[Inspecao, ...]:
        return tuple(self._inspecoes)

    @property
    def ocorrencias(self) -> tuple[Ocorrencia, ...]:
        return tuple(self._ocorrencias)

    @property
    def interrupcoes(self) -> tuple[Interrupcao, ...]:
        return tuple(self._interrupcoes)

    @property
    def interrupcao_atual(self) -> Interrupcao | None:
        """Interrupção ainda aberta (equivale ao campo ``interrupcao`` do Front)."""
        for interrupcao in reversed(self._interrupcoes):
            if interrupcao.aberta:
                return interrupcao
        return None

    @property
    def ativa(self) -> bool:
        """Fora dos estados terminais (D7.3). ``AGUARDANDO_LIBERACAO`` ainda é ativa."""
        return self.estado in ESTADOS_ATIVOS

    @property
    def estado_fluxo(self) -> EstadoFluxo:
        return TRANSICOES[self.estado]

    @property
    def acoes_permitidas(self) -> tuple[AcaoOperacao, ...]:
        return self.estado_fluxo.acoes

    def permite(self, acao: AcaoOperacao) -> bool:
        return acao in self.acoes_permitidas

    def ocorrencia(self, ocorrencia_id: UUID) -> Ocorrencia:
        for ocorrencia in self._ocorrencias:
            if ocorrencia.id == ocorrencia_id:
                return ocorrencia
        raise NaoEncontrado("Ocorrência não encontrada.")

    def tempo_operado_ate(self, instante: datetime) -> timedelta:
        instante = instante_utc(instante, "instante")
        total = self.tempo_operado
        if self.estado is E.EM_OPERACAO and self.trecho_iniciado_em is not None:
            total += max(timedelta(0), instante - self.trecho_iniciado_em)
        return total

    def minutos_operados(self, instante: datetime) -> int:
        return _arredondar_minutos(self.tempo_operado_ate(instante))

    # --- histórico e estado ------------------------------------------------------------------
    def registrar_evento(
        self,
        tipo: TipoEvento,
        descricao: str,
        ctx: Contexto,
        responsavel_id: UUID | None = None,
        estado_anterior: EstadoCaminhao | None = None,
        estado_novo: EstadoCaminhao | None = None,
    ) -> EventoHistorico:
        evento = EventoHistorico(
            id=ctx.novo_id(),
            tipo=tipo,
            descricao=descricao,
            ocorrido_em=ctx.instante,
            responsavel_id=responsavel_id,
            estado_anterior=estado_anterior,
            estado_novo=estado_novo,
        )
        self._historico.append(evento)
        return evento

    def verificar_transicao(self, destino: EstadoCaminhao) -> None:
        if not self.estado_fluxo.permite(destino):
            raise TransicaoInvalida(f"Transição inválida: {self.estado.value} → {destino.value}.")

    def mudar_estado(
        self, destino: EstadoCaminhao, ctx: Contexto, responsavel_id: UUID | None = None
    ) -> None:
        self.verificar_transicao(destino)
        anterior = self.estado
        if anterior is E.EM_OPERACAO and self.trecho_iniciado_em is not None:
            self.tempo_operado = self.tempo_operado_ate(ctx.instante)
            self.trecho_iniciado_em = None
        self.estado = destino
        if destino is E.EM_OPERACAO:
            self.trecho_iniciado_em = ctx.instante
        if responsavel_id is not None:
            self.responsavel_id = responsavel_id
        self.registrar_evento(
            TipoEvento.MUDANCA_ESTADO,
            f"Estado alterado para {destino.value}.",
            ctx,
            responsavel_id,
            anterior,
            destino,
        )

    # --- triagem: documentação e inspeção ----------------------------------------------------
    def validar_documentacao(
        self, regular: bool, ctx: Contexto, responsavel_id: UUID | None = None
    ) -> Ocorrencia | None:
        """Regular: vai a ``AGUARDANDO_ENTRADA``. Irregular: abre ocorrência e mantém a etapa."""
        if self.estado is not E.AGUARDANDO_DOCUMENTACAO:
            raise ErroDeDominio("Documentação só pode ser validada na triagem.")
        self.documentacao_regular = regular
        if regular:
            self.mudar_estado(E.AGUARDANDO_ENTRADA, ctx, responsavel_id)
            return None
        return self.registrar_ocorrencia(
            TipoOcorrencia.DOCUMENTACAO_IRREGULAR,
            "Documentação irregular na chegada.",
            ctx,
            responsavel_id,
        )

    def registrar_inspecao(
        self,
        resultado: str,
        aprovada: bool,
        ctx: Contexto,
        responsavel_id: UUID | None = None,
    ) -> Inspecao:
        if self.estado is not E.AGUARDANDO_INSPECAO:
            raise ErroDeDominio("Caminhão não está aguardando inspeção.")
        if not isinstance(resultado, str) or not resultado.strip():
            raise ErroDeDominio("Informe o resultado da inspeção.")
        inspecao = Inspecao(
            id=ctx.novo_id(),
            resultado=resultado.strip(),
            aprovado=aprovada,
            realizada_em=ctx.instante,
            responsavel_id=responsavel_id,
        )
        self._inspecoes.append(inspecao)
        self.registrar_evento(TipoEvento.INSPECAO, inspecao.resultado, ctx, responsavel_id)
        self.mudar_estado(
            E.AGUARDANDO_ENTRADA if aprovada else E.AGUARDANDO_DOCUMENTACAO, ctx, responsavel_id
        )
        return inspecao

    # --- entrada no pátio --------------------------------------------------------------------
    def verificar_liberada_para_entrada(self) -> None:
        if self.estado is not E.AGUARDANDO_ENTRADA:
            raise ErroDeDominio("Operação não está liberada para entrada.")

    def registrar_entrada_no_patio(self, ctx: Contexto, responsavel_id: UUID | None = None) -> None:
        self.verificar_liberada_para_entrada()
        self.registrar_evento(
            TipoEvento.ALOCACAO_RECURSO, "Vaga de pátio alocada na entrada.", ctx, responsavel_id
        )
        self.mudar_estado(E.NO_PATIO, ctx, responsavel_id)

    # --- início, espera, retomada ------------------------------------------------------------
    def verificar_pode_iniciar(self) -> None:
        if self.estado not in (E.NO_PATIO, E.AGUARDANDO_RECURSO):
            raise ErroDeDominio("Caminhão precisa estar no pátio ou aguardando recurso.")

    def registrar_espera_por_recurso(
        self, ctx: Contexto, responsavel_id: UUID | None = None
    ) -> None:
        """Sem conjunto completo de recursos. No pátio passa a ``AGUARDANDO_RECURSO``; se já
        estava aguardando, não muda nada e não gera evento."""
        self.verificar_pode_iniciar()
        if self.estado is E.NO_PATIO:
            self.mudar_estado(E.AGUARDANDO_RECURSO, ctx, responsavel_id)

    def registrar_inicio(self, ctx: Contexto, responsavel_id: UUID | None = None) -> bool:
        """Registra início ou retomada. Devolve ``True`` quando é retomada."""
        self.verificar_pode_iniciar()
        self.verificar_transicao(E.EM_OPERACAO)
        atual = self.interrupcao_atual
        retomando = atual is not None
        self.registrar_evento(
            TipoEvento.ALOCACAO_RECURSO, "Vaga, doca e equipamento alocados.", ctx, responsavel_id
        )
        self.mudar_estado(E.EM_OPERACAO, ctx, responsavel_id)
        if self.iniciada_em is None:
            self.iniciada_em = ctx.instante
        if atual is not None:
            self._substituir_interrupcao(
                atual, atual.encerrar(ctx.instante, DesfechoInterrupcao.RETOMADA)
            )
        self.registrar_evento(
            TipoEvento.OPERACAO_INICIADA,
            "Operação retomada." if retomando else "Operação iniciada.",
            ctx,
            responsavel_id,
        )
        return retomando

    # --- ocorrências -------------------------------------------------------------------------
    def registrar_ocorrencia(
        self,
        tipo: TipoOcorrencia,
        descricao: str,
        ctx: Contexto,
        responsavel_id: UUID | None = None,
        *,
        severidade: SeveridadeOcorrencia = SeveridadeOcorrencia.MEDIA,
        impacto: ImpactoOcorrencia = ImpactoOcorrencia.OPERACAO,
        recurso_tipo: TipoRecurso | None = None,
        recurso_id: UUID | None = None,
    ) -> Ocorrencia:
        ocorrencia = Ocorrencia(
            id=ctx.novo_id(),
            tipo=tipo,
            descricao=descricao,
            criada_em=ctx.instante,
            responsavel_id=responsavel_id,
            severidade=severidade,
            impacto=impacto,
            recurso_tipo=recurso_tipo,
            recurso_id=recurso_id,
            operacao_id=self.id,
        )  # valida antes de tocar na operação
        self._ocorrencias.append(ocorrencia)
        if responsavel_id is not None:
            self.responsavel_id = responsavel_id
        self.registrar_evento(TipoEvento.OCORRENCIA, ocorrencia.descricao, ctx, responsavel_id)
        return ocorrencia

    def resolver_ocorrencia(
        self, ocorrencia_id: UUID, ctx: Contexto, responsavel_id: UUID | None = None
    ) -> Ocorrencia:
        """Resolve a ocorrência. Não altera o estado da operação nem os recursos."""
        ocorrencia = self.ocorrencia(ocorrencia_id)
        ocorrencia.resolver(ctx.instante, responsavel_id)
        self.registrar_evento(
            TipoEvento.OCORRENCIA,
            f"Ocorrência resolvida: {ocorrencia.descricao}",
            ctx,
            responsavel_id,
        )
        return ocorrencia

    # --- interrupção -------------------------------------------------------------------------
    def interromper(
        self,
        descricao: str,
        ctx: Contexto,
        responsavel_id: UUID | None = None,
        *,
        equipamento_quebrado: bool = False,
        doca_id: UUID | None = None,
        severidade: SeveridadeOcorrencia | None = None,
        impacto: ImpactoOcorrencia | None = None,
        recurso_tipo: TipoRecurso | None = None,
        recurso_id: UUID | None = None,
    ) -> Ocorrencia:
        """Interrompe a operação (no pátio ou em andamento) abrindo uma ocorrência.

        Só em ``EM_OPERACAO`` o estado muda (volta a ``AGUARDANDO_RECURSO``) e uma ``Interrupcao``
        é registrada; no pátio fica só a ocorrência. Quem chama libera doca e equipamento e
        mantém a vaga.
        """
        descricao = limpar_descricao_interrupcao(descricao)
        if self.estado not in (E.NO_PATIO, E.AGUARDANDO_RECURSO, E.EM_OPERACAO):
            raise ErroDeDominio("Só é possível interromper uma operação no pátio ou em andamento.")
        estava_em_operacao = self.estado is E.EM_OPERACAO
        minutos = self.minutos_operados(ctx.instante)
        ocorrencia = self.registrar_ocorrencia(
            TipoOcorrencia.EQUIPAMENTO_QUEBRADO if equipamento_quebrado else TipoOcorrencia.ATRASO,
            descricao,
            ctx,
            responsavel_id,
            severidade=severidade or SeveridadeOcorrencia.MEDIA,
            impacto=impacto or ImpactoOcorrencia.OPERACAO,
            recurso_tipo=recurso_tipo,
            recurso_id=recurso_id,
        )
        if estava_em_operacao:
            self.mudar_estado(E.AGUARDANDO_RECURSO, ctx, responsavel_id)
            self._interrupcoes.append(
                Interrupcao(
                    ocorrencia_id=ocorrencia.id,
                    interrompida_em=ctx.instante,
                    minutos_operados=minutos,
                    doca_id=doca_id,
                )
            )
        return ocorrencia

    def _substituir_interrupcao(self, antiga: Interrupcao, nova: Interrupcao) -> None:
        indice = next(i for i, item in enumerate(self._interrupcoes) if item is antiga)
        self._interrupcoes[indice] = nova

    # --- cancelamento, conclusão e liberação -------------------------------------------------
    def verificar_pode_cancelar(self, motivo: str) -> str:
        if not isinstance(motivo, str) or not motivo.strip():
            raise ErroDeDominio("Cancelamento exige motivo.")
        if self.estado is E.EM_OPERACAO:
            raise ErroDeDominio("Operação em andamento: interrompa antes de cancelar.")
        if not self.permite(AcaoOperacao.CANCEL) or not self.estado_fluxo.permite(
            E.AGUARDANDO_LIBERACAO
        ):
            raise ErroDeDominio("Operação não pode ser cancelada neste estado.")
        return motivo.strip()

    def registrar_cancelamento(
        self, motivo: str, ctx: Contexto, responsavel_id: UUID | None = None
    ) -> Ocorrencia:
        """Cancela e vai a ``AGUARDANDO_LIBERACAO``. Quem chama libera TODOS os recursos."""
        motivo = self.verificar_pode_cancelar(motivo)
        self.cancelada = True
        self.motivo_cancelamento = motivo
        ocorrencia = self.registrar_ocorrencia(
            TipoOcorrencia.CANCELAMENTO, motivo, ctx, responsavel_id
        )
        atual = self.interrupcao_atual
        if atual is not None:
            self._substituir_interrupcao(
                atual, atual.encerrar(ctx.instante, DesfechoInterrupcao.CANCELAMENTO)
            )
        self.mudar_estado(E.AGUARDANDO_LIBERACAO, ctx, responsavel_id)
        return ocorrencia

    def registrar_finalizacao(self, ctx: Contexto, responsavel_id: UUID | None = None) -> None:
        """Conclui a operação em andamento. Quem chama libera todos os recursos."""
        if self.estado is not E.EM_OPERACAO:
            raise ErroDeDominio("Somente uma operação em andamento pode ser finalizada.")
        self.mudar_estado(E.AGUARDANDO_LIBERACAO, ctx, responsavel_id)
        self.finalizada_em = ctx.instante
        self.registrar_evento(
            TipoEvento.OPERACAO_FINALIZADA,
            "Operação concluída; aguardando liberação do caminhão.",
            ctx,
            responsavel_id,
        )

    def registrar_liberacao(self, ctx: Contexto, responsavel_id: UUID | None = None) -> None:
        if self.estado is not E.AGUARDANDO_LIBERACAO:
            raise ErroDeDominio("Caminhão não está aguardando liberação.")
        self.mudar_estado(E.FINALIZADO, ctx, responsavel_id)


def verificar_sem_operacao_ativa(caminhao: Caminhao, operacoes: Iterable[Operacao]) -> None:
    """D7.3: um caminhão não pode ter duas operações ativas ao mesmo tempo.

    ``operacoes`` são as já existentes (o caso de uso as carrega pela placa). Esta é a verificação
    da aplicação, que dá a mensagem; a garantia final é do banco (índice único parcial), que
    também vale numa corrida entre duas chegadas simultâneas.
    """
    if any(op.caminhao.id == caminhao.id and op.ativa for op in operacoes):
        raise ErroDeDominio(f"Caminhão {caminhao.placa} já possui uma operação ativa.")


class FabricaOperacao:
    """Cria a operação na chegada (padrão Factory): escolhe a etapa inicial e grava a chegada."""

    @staticmethod
    def criar(
        ctx: Contexto,
        caminhao: Caminhao,
        motorista: Motorista,
        carga: Carga,
        tipo: TipoOperacao,
        *,
        documentacao_regular: bool,
        exige_inspecao: bool = False,
        responsavel_id: UUID | None = None,
    ) -> Operacao:
        if not isinstance(tipo, TipoOperacao):
            raise ErroDeValidacao("Tipo de operação inválido.")
        operacao = Operacao(
            id=ctx.novo_id(),
            caminhao=caminhao,
            motorista=motorista,
            carga=carga,
            tipo=tipo,
            chegada_em=ctx.instante,
            estado=estado_inicial(documentacao_regular, exige_inspecao),
            documentacao_regular=documentacao_regular,
            exige_inspecao=exige_inspecao,
            responsavel_id=responsavel_id,
        )
        # A chegada não existe no back-end original; vem do Front (store). Ver relatório da B2.
        operacao.registrar_evento(TipoEvento.CHEGADA, "Chegada registrada.", ctx, responsavel_id)
        return operacao
