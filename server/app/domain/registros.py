"""Registros que ficam na operação: eventos do histórico, inspeções, ocorrências e interrupções.

O histórico é append-only. As interrupções também: cada parada fica guardada com seus dados,
mesmo depois da retomada ou do cancelamento (decisão D2).

Fora do domínio, de propósito: ``titulo`` e ``metrica_rotulo`` de ocorrência. São texto de
apresentação que o Front monta; guardá-los aqui seria duplicar decisão de tela.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID

from app.domain.contexto import instante_utc
from app.domain.erros import ErroDeDominio, ErroDeValidacao
from app.domain.tipos import (
    DesfechoInterrupcao,
    EstadoCaminhao,
    EstadoOcorrencia,
    ImpactoOcorrencia,
    SeveridadeOcorrencia,
    TipoEvento,
    TipoOcorrencia,
    TipoRecurso,
)


@dataclass(frozen=True)
class EventoHistorico:
    id: UUID
    tipo: TipoEvento
    descricao: str
    ocorrido_em: datetime
    responsavel_id: UUID | None = None
    estado_anterior: EstadoCaminhao | None = None
    estado_novo: EstadoCaminhao | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "ocorrido_em", instante_utc(self.ocorrido_em, "ocorrido_em"))


@dataclass(frozen=True)
class Inspecao:
    """Inspeção: ``resultado`` é o texto do inspetor e ``aprovado`` decide o fluxo."""

    id: UUID
    resultado: str
    aprovado: bool
    realizada_em: datetime
    responsavel_id: UUID | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "realizada_em", instante_utc(self.realizada_em, "realizada_em"))


@dataclass
class Ocorrencia:
    id: UUID
    tipo: TipoOcorrencia
    descricao: str
    criada_em: datetime
    responsavel_id: UUID | None = None
    severidade: SeveridadeOcorrencia = SeveridadeOcorrencia.MEDIA
    impacto: ImpactoOcorrencia = ImpactoOcorrencia.OPERACAO
    recurso_tipo: TipoRecurso | None = None
    recurso_id: UUID | None = None
    operacao_id: UUID | None = None
    estado: EstadoOcorrencia = EstadoOcorrencia.ABERTA
    resolvida_em: datetime | None = None
    resolvida_por: UUID | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.descricao, str) or not self.descricao.strip():
            raise ErroDeValidacao("Informe a descrição da ocorrência.")
        self.descricao = self.descricao.strip()
        if (self.recurso_tipo is None) != (self.recurso_id is None):
            raise ErroDeValidacao("Informe o tipo e o identificador do recurso juntos.")
        self.criada_em = instante_utc(self.criada_em, "criada_em")
        if self.resolvida_em is not None:
            self.resolvida_em = instante_utc(self.resolvida_em, "resolvida_em")

    @property
    def aberta(self) -> bool:
        return self.estado is EstadoOcorrencia.ABERTA

    def resolver(self, instante: datetime, resolvida_por: UUID | None = None) -> None:
        if not self.aberta:
            raise ErroDeDominio("Ocorrência já está resolvida.")
        self.estado = EstadoOcorrencia.RESOLVIDA
        self.resolvida_em = instante_utc(instante, "resolvida_em")
        self.resolvida_por = resolvida_por


@dataclass(frozen=True)
class Interrupcao:
    """Uma parada da operação. Fica aberta (``encerrada_em is None``) até a retomada ou o
    cancelamento; depois é preservada com o ``desfecho``."""

    ocorrencia_id: UUID
    interrompida_em: datetime
    minutos_operados: int
    doca_id: UUID | None = None
    encerrada_em: datetime | None = None
    desfecho: DesfechoInterrupcao | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "interrompida_em", instante_utc(self.interrompida_em, "interrompida_em")
        )
        if self.encerrada_em is not None:
            object.__setattr__(
                self, "encerrada_em", instante_utc(self.encerrada_em, "encerrada_em")
            )
        if self.minutos_operados < 0:
            raise ErroDeValidacao("Minutos operados não pode ser negativo.")

    @property
    def aberta(self) -> bool:
        return self.encerrada_em is None

    def encerrar(self, instante: datetime, desfecho: DesfechoInterrupcao) -> Interrupcao:
        if not self.aberta:
            raise ErroDeDominio("Interrupção já foi encerrada.")
        return replace(self, encerrada_em=instante_utc(instante, "encerrada_em"), desfecho=desfecho)
