"""A operação: o ciclo de vida de um caminhão no terminal.

``Operacao`` guarda o estado do fluxo, o histórico e os registros, e valida o que é só dela
(transições, etapa em que cada ação é permitida, textos obrigatórios). NÃO decide recursos: a
escolha e a reserva de vaga, doca e equipamento ficam em ``alocacao.py`` e ``servico.py``, que
consultam ``Recursos``.

Quem está fora do domínio NÃO chama os ``registrar_*`` daqui: usa ``ServicoDominioTerminal``, que
muda a operação e os recursos juntos (ver ``servico.py``).

Toda mudança valida ANTES de alterar. Se levantar erro, a operação continua exatamente como
estava (sem evento parcial, sem estado trocado).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from app.domain.cadastro import Caminhao, Carga, Motorista, Transportadora
from app.domain.contexto import Contexto, instante_utc
from app.domain.erros import ErroDeDominio, ErroDeValidacao, NaoEncontrado, TransicaoInvalida
from app.domain.fluxo import (
    ESTADOS_ATIVOS,
    TRANSICOES,
    EstadoFluxo,
    estado_apos_documentacao_regular,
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


def _limpar_observacao(observacao: str | None) -> str | None:
    if observacao is None:
        return None
    if not isinstance(observacao, str):
        raise ErroDeValidacao("Observação inválida.")
    return observacao.strip() or None


def _texto(base: str, detalhe: str | None) -> str:
    return base if detalhe is None else f"{base[:-1]}: {detalhe}"


def limpar_descricao_interrupcao(descricao: str) -> str:
    if not isinstance(descricao, str) or not descricao.strip():
        raise ErroDeDominio("Informe a descrição da interrupção.")
    return descricao.strip()


def _arredondar_minutos(duracao: timedelta) -> int:
    """Minutos inteiros, meio para cima (como ``Math.round`` do Front)."""
    return int(max(0.0, duracao.total_seconds()) / 60 + 0.5)


def _exigir_ciclo_de_vida_coerente(
    estado: EstadoCaminhao,
    iniciada_em: datetime | None,
    finalizada_em: datetime | None,
    cancelada: bool,
    motivo_cancelamento: str | None,
    tempo_operado: timedelta,
    trecho_iniciado_em: datetime | None,
) -> None:
    if tempo_operado < timedelta(0):
        raise ErroDeValidacao("Tempo operado não pode ser negativo.")
    if estado is E.EM_OPERACAO and (iniciada_em is None or trecho_iniciado_em is None):
        raise ErroDeValidacao("Operação em andamento precisa de início e de trecho aberto.")
    if estado is not E.EM_OPERACAO and trecho_iniciado_em is not None:
        raise ErroDeValidacao("Só uma operação em andamento pode ter trecho aberto.")
    encerrada = estado in (E.AGUARDANDO_LIBERACAO, E.FINALIZADO)
    if finalizada_em is not None and not encerrada:
        raise ErroDeValidacao(
            "Operação com fim registrado precisa estar em liberação ou finalizada."
        )
    if cancelada and not encerrada:
        raise ErroDeValidacao("Operação cancelada precisa estar em liberação ou finalizada.")
    if cancelada and not (motivo_cancelamento or "").strip():
        raise ErroDeValidacao("Operação cancelada precisa de motivo.")
    if not cancelada and motivo_cancelamento is not None:
        raise ErroDeValidacao("Motivo de cancelamento sem operação cancelada.")


@dataclass(init=False)
class Operacao:
    """Aggregate root do ciclo de vida de um caminhão no terminal.

    Identidade e dados da chegada (``caminhao``, ``motorista``, ``carga``, ``tipo``, ...) são
    informados na criação. O ESTADO (etapa, documentação, responsável, início, fim, cancelamento,
    tempo operado) é somente leitura: só muda pelos métodos ``registrar_*``/``validar_*``/
    ``registrar_interrupcao``, cada um validando antes de alterar. Uma operação nova sempre nasce
    na etapa que o fluxo define para a chegada; para reconstruir uma já existente (leitura do
    banco), use ``reconstituir``, que recusa combinações que o ciclo de vida nunca produz.
    """

    id: UUID
    caminhao: Caminhao
    motorista: Motorista  # D7.1: quem conduz NESTA viagem (o caminhão não guarda motorista)
    # D3-T: a transportadora responsável NESTA viagem. A do cadastro do caminhão (a da primeira
    # chegada) não é alterada por ela, e uma operação passada nunca muda.
    transportadora: Transportadora
    carga: Carga
    tipo: TipoOperacao
    chegada_em: datetime
    exige_inspecao: bool
    _estado: EstadoCaminhao
    _documentacao_regular: bool
    _responsavel_id: UUID | None
    _iniciada_em: datetime | None
    _finalizada_em: datetime | None
    _cancelada: bool
    _motivo_cancelamento: str | None
    # Tempo efetivamente operado, somado por trechos EM_OPERACAO (paradas não contam).
    _tempo_operado: timedelta
    _trecho_iniciado_em: datetime | None

    _historico: list[EventoHistorico] = field(repr=False)
    _inspecoes: list[Inspecao] = field(repr=False)
    _ocorrencias: list[Ocorrencia] = field(repr=False)
    _interrupcoes: list[Interrupcao] = field(repr=False)

    def __init__(
        self,
        id: UUID,  # noqa: A002
        caminhao: Caminhao,
        motorista: Motorista,
        carga: Carga,
        tipo: TipoOperacao,
        chegada_em: datetime,
        documentacao_regular: bool,
        exige_inspecao: bool = False,
        responsavel_id: UUID | None = None,
        transportadora: Transportadora | None = None,
    ) -> None:
        if not isinstance(tipo, TipoOperacao):
            raise ErroDeValidacao("Tipo de operação inválido.")
        self.id = id
        self.caminhao = caminhao
        self.motorista = motorista
        self.transportadora = (
            transportadora if transportadora is not None else (caminhao.transportadora)
        )
        self.carga = carga
        self.tipo = tipo
        self.chegada_em = instante_utc(chegada_em, "chegada_em")
        self.exige_inspecao = exige_inspecao
        self._estado = estado_inicial(documentacao_regular, exige_inspecao)
        self._documentacao_regular = documentacao_regular
        self._responsavel_id = responsavel_id
        self._iniciada_em = None
        self._finalizada_em = None
        self._cancelada = False
        self._motivo_cancelamento = None
        self._tempo_operado = timedelta(0)
        self._trecho_iniciado_em = None
        self._historico = []
        self._inspecoes = []
        self._ocorrencias = []
        self._interrupcoes = []

    @classmethod
    def reconstituir(
        cls,
        *,
        id: UUID,  # noqa: A002
        caminhao: Caminhao,
        motorista: Motorista,
        carga: Carga,
        tipo: TipoOperacao,
        chegada_em: datetime,
        estado: EstadoCaminhao,
        documentacao_regular: bool,
        exige_inspecao: bool = False,
        responsavel_id: UUID | None = None,
        iniciada_em: datetime | None = None,
        finalizada_em: datetime | None = None,
        cancelada: bool = False,
        motivo_cancelamento: str | None = None,
        tempo_operado: timedelta = timedelta(0),
        trecho_iniciado_em: datetime | None = None,
        historico: list[EventoHistorico] | None = None,
        inspecoes: list[Inspecao] | None = None,
        ocorrencias: list[Ocorrencia] | None = None,
        interrupcoes: list[Interrupcao] | None = None,
        transportadora: Transportadora | None = None,
    ) -> Operacao:
        """Monta uma operação já existente (leitura do banco) sem gerar eventos novos.

        Não refaz o fluxo, mas recusa (``ErroDeValidacao``) o que o ciclo de vida nunca produz:
        em operação sem início ou sem trecho aberto, trecho aberto fora de ``EM_OPERACAO``, fim
        antes de ``AGUARDANDO_LIBERACAO``, cancelamento sem motivo (ou motivo sem cancelamento),
        cancelamento fora de ``AGUARDANDO_LIBERACAO``/``FINALIZADO`` e tempo operado negativo.
        """
        if not isinstance(estado, EstadoCaminhao):
            raise ErroDeValidacao("Estado da operação inválido.")
        operacao = cls(
            id=id,
            caminhao=caminhao,
            motorista=motorista,
            carga=carga,
            tipo=tipo,
            chegada_em=chegada_em,
            documentacao_regular=documentacao_regular,
            exige_inspecao=exige_inspecao,
            responsavel_id=responsavel_id,
            transportadora=transportadora,
        )
        iniciada_em = None if iniciada_em is None else instante_utc(iniciada_em, "iniciada_em")
        finalizada_em = (
            None if finalizada_em is None else instante_utc(finalizada_em, "finalizada_em")
        )
        trecho_iniciado_em = (
            None
            if trecho_iniciado_em is None
            else instante_utc(trecho_iniciado_em, "trecho_iniciado_em")
        )
        _exigir_ciclo_de_vida_coerente(
            estado, iniciada_em, finalizada_em, cancelada, motivo_cancelamento,
            tempo_operado, trecho_iniciado_em,
        )  # fmt: skip
        operacao._estado = estado
        operacao._iniciada_em = iniciada_em
        operacao._finalizada_em = finalizada_em
        operacao._cancelada = cancelada
        operacao._motivo_cancelamento = motivo_cancelamento
        operacao._tempo_operado = tempo_operado
        operacao._trecho_iniciado_em = trecho_iniciado_em
        operacao._historico.extend(historico or [])
        operacao._inspecoes.extend(inspecoes or [])
        operacao._ocorrencias.extend(ocorrencias or [])
        operacao._interrupcoes.extend(interrupcoes or [])
        return operacao

    # --- estado (somente leitura) ------------------------------------------------------------
    @property
    def estado(self) -> EstadoCaminhao:
        return self._estado

    @property
    def documentacao_regular(self) -> bool:
        return self._documentacao_regular

    @property
    def responsavel_id(self) -> UUID | None:
        return self._responsavel_id

    @property
    def iniciada_em(self) -> datetime | None:
        return self._iniciada_em

    @property
    def finalizada_em(self) -> datetime | None:
        return self._finalizada_em

    @property
    def cancelada(self) -> bool:
        return self._cancelada

    @property
    def motivo_cancelamento(self) -> str | None:
        return self._motivo_cancelamento

    @property
    def tempo_operado(self) -> timedelta:
        return self._tempo_operado

    @property
    def trecho_iniciado_em(self) -> datetime | None:
        return self._trecho_iniciado_em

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

    def _mudar_estado(
        self, destino: EstadoCaminhao, ctx: Contexto, responsavel_id: UUID | None = None
    ) -> None:
        self.verificar_transicao(destino)
        anterior = self.estado
        if anterior is E.EM_OPERACAO and self.trecho_iniciado_em is not None:
            self._tempo_operado = self.tempo_operado_ate(ctx.instante)
            self._trecho_iniciado_em = None
        self._estado = destino
        if destino is E.EM_OPERACAO:
            self._trecho_iniciado_em = ctx.instante
        if responsavel_id is not None:
            self._responsavel_id = responsavel_id
        self.registrar_evento(
            TipoEvento.MUDANCA_ESTADO,
            f"Estado alterado para {destino.value}.",
            ctx,
            responsavel_id,
            anterior,
            destino,
        )

    # --- triagem: documentação e inspeção ----------------------------------------------------
    @property
    def inspecao_aprovada(self) -> bool:
        """A inspeção mais recente foi aprovada (uma reprovação posterior anula a anterior)."""
        return bool(self._inspecoes) and self._inspecoes[-1].aprovado

    @property
    def inspecao_pendente(self) -> bool:
        """A inspeção é obrigatória (``exige_inspecao``) e ainda não há uma aprovada (D1)."""
        return self.exige_inspecao and not self.inspecao_aprovada

    @property
    def ocorrencia_documentacao_aberta(self) -> Ocorrencia | None:
        for ocorrencia in self._ocorrencias:
            if ocorrencia.tipo is TipoOcorrencia.DOCUMENTACAO_IRREGULAR and ocorrencia.aberta:
                return ocorrencia
        return None

    def validar_documentacao(
        self,
        regular: bool,
        ctx: Contexto,
        responsavel_id: UUID | None = None,
        observacao: str | None = None,
    ) -> Ocorrencia | None:
        """Cada verificação fica no histórico (evento ``DOCUMENTACAO``).

        - **Regular:** vai a ``AGUARDANDO_INSPECAO`` se a inspeção é obrigatória e ainda não foi
          aprovada (D1); senão, a ``AGUARDANDO_ENTRADA``. Não há atalho em torno da inspeção.
        - **Irregular:** mantém a etapa e garante UMA ocorrência ``DOCUMENTACAO_IRREGULAR`` aberta
          (D2). Se já existe uma aberta, devolve a mesma, sem criar outra: o problema ainda não
          resolvido é o mesmo, e a nova verificação fica só como evento. Resolvida a anterior, uma
          nova irregularidade abre outra ocorrência.

        A ocorrência aberta NÃO é resolvida aqui: resolver é ação de supervisão (D4-P).
        """
        if self.estado is not E.AGUARDANDO_DOCUMENTACAO:
            raise ErroDeDominio("Documentação só pode ser validada na triagem.")
        detalhe = _limpar_observacao(observacao)
        if regular:
            destino = estado_apos_documentacao_regular(self.exige_inspecao, self.inspecao_aprovada)
            self.verificar_transicao(destino)
            self._documentacao_regular = True
            self.registrar_evento(
                TipoEvento.DOCUMENTACAO,
                _texto("Documentação verificada: regular.", detalhe),
                ctx,
                responsavel_id,
            )
            self._mudar_estado(destino, ctx, responsavel_id)
            return None
        existente = self.ocorrencia_documentacao_aberta
        descricao = _texto("Documentação irregular na chegada.", detalhe)
        ocorrencia = existente or Ocorrencia(
            id=ctx.novo_id(),
            tipo=TipoOcorrencia.DOCUMENTACAO_IRREGULAR,
            descricao=descricao,
            criada_em=ctx.instante,
            responsavel_id=responsavel_id,
            operacao_id=self.id,
        )  # valida antes de tocar na operação
        self._documentacao_regular = False
        self.registrar_evento(
            TipoEvento.DOCUMENTACAO,
            _texto("Documentação verificada: irregular.", detalhe),
            ctx,
            responsavel_id,
        )
        if existente is None:
            self._ocorrencias.append(ocorrencia)
            if responsavel_id is not None:
                self._responsavel_id = responsavel_id
            self.registrar_evento(TipoEvento.OCORRENCIA, ocorrencia.descricao, ctx, responsavel_id)
        return ocorrencia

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
        if aprovada:
            self.verificar_transicao(E.AGUARDANDO_ENTRADA)
        inspecao = Inspecao(
            id=ctx.novo_id(),
            resultado=resultado.strip(),
            aprovado=aprovada,
            realizada_em=ctx.instante,
            responsavel_id=responsavel_id,
        )
        self._inspecoes.append(inspecao)
        self.registrar_evento(
            TipoEvento.INSPECAO,
            f"Inspeção {'aprovada' if aprovada else 'reprovada'}: {inspecao.resultado}",
            ctx,
            responsavel_id,
        )
        if aprovada:
            self._mudar_estado(E.AGUARDANDO_ENTRADA, ctx, responsavel_id)
        elif responsavel_id is not None:
            # Reprovada: a operação permanece em AGUARDANDO_INSPECAO (D1). Não é irregularidade
            # documental e não há estado novo: a inspeção e o evento acima são o registro.
            self._responsavel_id = responsavel_id
        return inspecao

    # --- entrada no pátio --------------------------------------------------------------------
    def verificar_liberada_para_entrada(self) -> None:
        """Só entra no pátio quem está em ``AGUARDANDO_ENTRADA`` E, se a inspeção é obrigatória,
        tem a inspeção mais recente aprovada (D1). Segunda barreira, independente do caminho que
        levou à etapa."""
        if self.estado is not E.AGUARDANDO_ENTRADA:
            raise ErroDeDominio("Operação não está liberada para entrada.")
        if self.inspecao_pendente:
            raise ErroDeDominio("Inspeção obrigatória sem aprovação: a entrada não é liberada.")

    def registrar_entrada_no_patio(self, ctx: Contexto, responsavel_id: UUID | None = None) -> None:
        self.verificar_liberada_para_entrada()
        self.registrar_evento(
            TipoEvento.ALOCACAO_RECURSO, "Vaga de pátio alocada na entrada.", ctx, responsavel_id
        )
        self._mudar_estado(E.NO_PATIO, ctx, responsavel_id)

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
            self._mudar_estado(E.AGUARDANDO_RECURSO, ctx, responsavel_id)

    def registrar_inicio(self, ctx: Contexto, responsavel_id: UUID | None = None) -> bool:
        """Registra início ou retomada. Devolve ``True`` quando é retomada."""
        self.verificar_pode_iniciar()
        self.verificar_transicao(E.EM_OPERACAO)
        atual = self.interrupcao_atual
        retomando = atual is not None
        self.registrar_evento(
            TipoEvento.ALOCACAO_RECURSO, "Vaga, doca e equipamento alocados.", ctx, responsavel_id
        )
        self._mudar_estado(E.EM_OPERACAO, ctx, responsavel_id)
        if self.iniciada_em is None:
            self._iniciada_em = ctx.instante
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
            self._responsavel_id = responsavel_id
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
    def registrar_interrupcao(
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
            self._mudar_estado(E.AGUARDANDO_RECURSO, ctx, responsavel_id)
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
        self._cancelada = True
        self._motivo_cancelamento = motivo
        ocorrencia = self.registrar_ocorrencia(
            TipoOcorrencia.CANCELAMENTO, motivo, ctx, responsavel_id
        )
        atual = self.interrupcao_atual
        if atual is not None:
            self._substituir_interrupcao(
                atual, atual.encerrar(ctx.instante, DesfechoInterrupcao.CANCELAMENTO)
            )
        self._mudar_estado(E.AGUARDANDO_LIBERACAO, ctx, responsavel_id)
        return ocorrencia

    def registrar_finalizacao(self, ctx: Contexto, responsavel_id: UUID | None = None) -> None:
        """Conclui a operação em andamento. Quem chama libera todos os recursos."""
        if self.estado is not E.EM_OPERACAO:
            raise ErroDeDominio("Somente uma operação em andamento pode ser finalizada.")
        self._mudar_estado(E.AGUARDANDO_LIBERACAO, ctx, responsavel_id)
        self._finalizada_em = ctx.instante
        self.registrar_evento(
            TipoEvento.OPERACAO_FINALIZADA,
            "Operação concluída; aguardando liberação do caminhão.",
            ctx,
            responsavel_id,
        )

    def registrar_liberacao(self, ctx: Contexto, responsavel_id: UUID | None = None) -> None:
        if self.estado is not E.AGUARDANDO_LIBERACAO:
            raise ErroDeDominio("Caminhão não está aguardando liberação.")
        self._mudar_estado(E.FINALIZADO, ctx, responsavel_id)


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
        transportadora: Transportadora | None = None,
    ) -> Operacao:
        operacao = Operacao(
            id=ctx.novo_id(),
            caminhao=caminhao,
            motorista=motorista,
            transportadora=transportadora,
            carga=carga,
            tipo=tipo,
            chegada_em=ctx.instante,
            documentacao_regular=documentacao_regular,
            exige_inspecao=exige_inspecao,
            responsavel_id=responsavel_id,
        )
        # A chegada não existe no back-end original; vem do Front (store). Ver relatório da B2.
        descricao = "Chegada registrada."
        if operacao.transportadora != caminhao.transportadora:
            descricao += (
                f" Transportadora desta viagem: {operacao.transportadora.nome} "
                f"(cadastro do caminhão: {caminhao.transportadora.nome})."
            )
        operacao.registrar_evento(TipoEvento.CHEGADA, descricao, ctx, responsavel_id)
        return operacao
