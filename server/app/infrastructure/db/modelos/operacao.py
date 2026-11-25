"""A operação e tudo que fica preso a ela: histórico, inspeções, ocorrências, interrupções e
alocações de recursos.

Garantias que o banco dá por conta própria (e que os testes de ``tests/integration`` provocam):

- um caminhão tem no máximo UMA operação ativa (índice único parcial, D7.3);
- um recurso tem no máximo UMA alocação aberta, e uma operação, no máximo uma de cada tipo;
- histórico (eventos, inspeções, alocações, interrupções) nunca é apagado nem reescrito, exceto
  para *fechar* uma alocação ou uma interrupção;
- uma interrupção pertence à ocorrência e à operação certas (chave estrangeira composta).

O que NÃO é do banco: a máquina de estados, a compatibilidade carga × recurso (D5/D6) e as
invariantes entre linhas (por exemplo "EM_OPERACAO ocupa vaga, doca e equipamento"). Isso fica no
domínio, para não existir em dois lugares. O repositório (B4) pode conferir os dados lidos com
``domain.invariantes.verificar_invariantes``.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.tipos import (
    CaracteristicaCarga,
    DesfechoInterrupcao,
    EstadoCaminhao,
    EstadoOcorrencia,
    ImpactoOcorrencia,
    SeveridadeOcorrencia,
    TipoEvento,
    TipoOcorrencia,
    TipoOperacao,
)
from app.infrastructure.db.base import Base, enum_pg, pk_uuid
from app.infrastructure.db.modelos.cadastro import (
    CaminhaoModelo,
    FuncionarioModelo,
    MotoristaModelo,
    TransportadoraModelo,
)


def _ordem() -> Mapped[int]:
    """Ordem de inserção. Preserva a sequência da lista do domínio quando dois registros têm o
    mesmo instante (várias ações usam o mesmo ``Contexto.instante``)."""
    return mapped_column(BigInteger, Identity(always=True), nullable=False)


class OperacaoModelo(Base):
    __tablename__ = "operacao"
    __table_args__ = (
        CheckConstraint("cardinality(caracteristicas) >= 1", name="caracteristica_obrigatoria"),
        CheckConstraint(
            "NOT (caracteristicas @> ARRAY['COMUM']::caracteristica_carga[]"
            " AND cardinality(caracteristicas) > 1)",
            name="comum_e_exclusiva",
        ),
        CheckConstraint("descricao_carga ~ '\\S'", name="descricao_carga_preenchida"),
        CheckConstraint(
            "NOT cancelada OR (motivo_cancelamento IS NOT NULL AND motivo_cancelamento ~ '\\S')",
            name="cancelamento_com_motivo",
        ),
        CheckConstraint(
            "estado <> 'EM_OPERACAO' OR iniciada_em IS NOT NULL", name="em_operacao_tem_inicio"
        ),
        CheckConstraint(
            "(estado = 'EM_OPERACAO') = (trecho_iniciado_em IS NOT NULL)",
            name="trecho_so_em_operacao",
        ),
        CheckConstraint("tempo_operado >= interval '0'", name="tempo_operado_nao_negativo"),
        # D7.3: operação ativa = qualquer estado diferente do terminal (FINALIZADO).
        # AGUARDANDO_LIBERACAO continua ativa; ``cancelada`` é marcador, não estado.
        Index(
            "uq_operacao_ativa_por_caminhao",
            "caminhao_id",
            unique=True,
            postgresql_where=text("estado <> 'FINALIZADO'"),
        ),
        # Histórico do caminhão e fila de atendimento (ESTADOS_NA_FILA do domínio).
        Index("ix_operacao_caminhao_chegada", "caminhao_id", "chegada_em"),
        Index(
            "ix_operacao_na_fila",
            "chegada_em",
            postgresql_where=text(
                "estado IN ('AGUARDANDO_ENTRADA', 'NO_PATIO', 'AGUARDANDO_RECURSO')"
            ),
        ),
    )

    id: Mapped[UUID] = pk_uuid()
    caminhao_id: Mapped[UUID] = mapped_column(ForeignKey("caminhao.id", ondelete="RESTRICT"))
    # D7.1: o motorista é desta viagem.
    motorista_id: Mapped[UUID] = mapped_column(
        ForeignKey("motorista.id", ondelete="RESTRICT"), index=True
    )
    # D3-T: a transportadora desta viagem (a do caminhão é a do cadastro, não muda a cada chegada).
    transportadora_id: Mapped[UUID] = mapped_column(
        ForeignKey("transportadora.id", ondelete="RESTRICT"), index=True
    )
    tipo: Mapped[TipoOperacao] = mapped_column(enum_pg(TipoOperacao, "tipo_operacao"))
    # D8 (aberta): a carga fica embutida, como no domínio (valor sem identidade própria).
    descricao_carga: Mapped[str]
    caracteristicas: Mapped[list[CaracteristicaCarga]] = mapped_column(
        ARRAY(enum_pg(CaracteristicaCarga, "caracteristica_carga"))
    )
    chegada_em: Mapped[datetime]
    estado: Mapped[EstadoCaminhao] = mapped_column(enum_pg(EstadoCaminhao, "estado_caminhao"))
    # D8/D9 (abertas): documentação é um indicador e a inspeção é um indicador guardado.
    documentacao_regular: Mapped[bool] = mapped_column(Boolean)
    exige_inspecao: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    responsavel_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("funcionario.id", ondelete="RESTRICT"), index=True
    )
    iniciada_em: Mapped[datetime | None]
    finalizada_em: Mapped[datetime | None]
    cancelada: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    motivo_cancelamento: Mapped[str | None]
    # Soma dos trechos EM_OPERACAO já encerrados; o trecho em curso começa em trecho_iniciado_em.
    tempo_operado: Mapped[timedelta] = mapped_column(server_default=text("interval '0'"))
    trecho_iniciado_em: Mapped[datetime | None]
    # Apoio ao controle otimista (o ORM incrementa a cada UPDATE). Quem usa e como é da B4/B6.
    versao: Mapped[int] = mapped_column(Integer, server_default=text("1"), default=1)

    __mapper_args__ = {"version_id_col": versao}  # noqa: RUF012

    caminhao: Mapped[CaminhaoModelo] = relationship()
    motorista: Mapped[MotoristaModelo] = relationship()
    transportadora: Mapped[TransportadoraModelo] = relationship()
    responsavel: Mapped[FuncionarioModelo | None] = relationship()
    eventos: Mapped[list[EventoHistoricoModelo]] = relationship(
        order_by="EventoHistoricoModelo.ordem", back_populates="operacao"
    )
    inspecoes: Mapped[list[InspecaoModelo]] = relationship(
        order_by="InspecaoModelo.ordem", back_populates="operacao"
    )
    ocorrencias: Mapped[list[OcorrenciaModelo]] = relationship(
        order_by="OcorrenciaModelo.ordem", back_populates="operacao"
    )
    interrupcoes: Mapped[list[InterrupcaoModelo]] = relationship(
        order_by="InterrupcaoModelo.interrompida_em", back_populates="operacao"
    )
    alocacoes: Mapped[list[AlocacaoModelo]] = relationship(
        order_by="AlocacaoModelo.alocada_em", back_populates="operacao"
    )


class EventoHistoricoModelo(Base):
    """Linha do tempo. Somente inserção (gatilho ``trg_historico_evento_imutavel``)."""

    __tablename__ = "historico_evento"
    __table_args__ = (Index("ix_historico_evento_operacao_ordem", "operacao_id", "ordem"),)

    id: Mapped[UUID] = pk_uuid()
    operacao_id: Mapped[UUID] = mapped_column(ForeignKey("operacao.id", ondelete="RESTRICT"))
    ordem: Mapped[int] = _ordem()
    tipo: Mapped[TipoEvento] = mapped_column(enum_pg(TipoEvento, "tipo_evento"))
    descricao: Mapped[str]
    ocorrido_em: Mapped[datetime]
    responsavel_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("funcionario.id", ondelete="RESTRICT")
    )
    estado_anterior: Mapped[EstadoCaminhao | None] = mapped_column(
        enum_pg(EstadoCaminhao, "estado_caminhao")
    )
    estado_novo: Mapped[EstadoCaminhao | None] = mapped_column(
        enum_pg(EstadoCaminhao, "estado_caminhao")
    )

    operacao: Mapped[OperacaoModelo] = relationship(back_populates="eventos")


class InspecaoModelo(Base):
    """Inspeção realizada. Imutável depois de gravada (como ``Inspecao`` no domínio)."""

    __tablename__ = "inspecao"
    __table_args__ = (
        CheckConstraint("resultado ~ '\\S'", name="resultado_preenchido"),
        Index("ix_inspecao_operacao_ordem", "operacao_id", "ordem"),
    )

    id: Mapped[UUID] = pk_uuid()
    operacao_id: Mapped[UUID] = mapped_column(ForeignKey("operacao.id", ondelete="RESTRICT"))
    ordem: Mapped[int] = _ordem()
    resultado: Mapped[str]
    aprovado: Mapped[bool] = mapped_column(Boolean)
    realizada_em: Mapped[datetime]
    responsavel_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("funcionario.id", ondelete="RESTRICT")
    )

    operacao: Mapped[OperacaoModelo] = relationship(back_populates="inspecoes")


class OcorrenciaModelo(Base):
    """Ocorrência (sempre ligada a uma operação, como no PDF do cliente).

    O recurso afetado (``recurso_tipo`` + ``recurso_id`` no domínio) vira UMA entre quatro
    chaves estrangeiras reais, para o banco garantir que o recurso existe. Nenhuma preenchida =
    ocorrência sem recurso. O tipo é quem está preenchido.
    """

    __tablename__ = "ocorrencia"
    __table_args__ = (
        UniqueConstraint("id", "operacao_id"),  # alvo da chave composta de ``interrupcao``
        CheckConstraint("descricao ~ '\\S'", name="descricao_preenchida"),
        CheckConstraint(
            "num_nonnulls(area_id, vaga_id, doca_id, equipamento_id) <= 1",
            name="no_maximo_um_recurso",
        ),
        CheckConstraint(
            "(estado = 'RESOLVIDA') = (resolvida_em IS NOT NULL)", name="resolucao_consistente"
        ),
        CheckConstraint(
            "resolvida_por IS NULL OR estado = 'RESOLVIDA'", name="resolvida_por_so_se_resolvida"
        ),
        Index("ix_ocorrencia_operacao_ordem", "operacao_id", "ordem"),
        Index("ix_ocorrencia_estado", "estado"),
        # D2: um problema de documentação ainda não resolvido tem UMA ocorrência por operação.
        # Resolvida a anterior, uma nova irregularidade pode abrir outra. Segunda linha de defesa
        # do domínio (``Operacao.validar_documentacao``), que vale também numa corrida.
        Index(
            "uq_ocorrencia_documentacao_aberta",
            "operacao_id",
            unique=True,
            postgresql_where=text("tipo = 'DOCUMENTACAO_IRREGULAR' AND estado = 'ABERTA'"),
        ),
    )

    id: Mapped[UUID] = pk_uuid()
    operacao_id: Mapped[UUID] = mapped_column(ForeignKey("operacao.id", ondelete="RESTRICT"))
    ordem: Mapped[int] = _ordem()
    tipo: Mapped[TipoOcorrencia] = mapped_column(enum_pg(TipoOcorrencia, "tipo_ocorrencia"))
    descricao: Mapped[str]
    criada_em: Mapped[datetime]
    responsavel_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("funcionario.id", ondelete="RESTRICT")
    )
    severidade: Mapped[SeveridadeOcorrencia] = mapped_column(
        enum_pg(SeveridadeOcorrencia, "severidade_ocorrencia")
    )
    impacto: Mapped[ImpactoOcorrencia] = mapped_column(
        enum_pg(ImpactoOcorrencia, "impacto_ocorrencia")
    )
    area_id: Mapped[UUID | None] = mapped_column(ForeignKey("area.id", ondelete="RESTRICT"))
    vaga_id: Mapped[UUID | None] = mapped_column(ForeignKey("vaga.id", ondelete="RESTRICT"))
    doca_id: Mapped[UUID | None] = mapped_column(ForeignKey("doca.id", ondelete="RESTRICT"))
    equipamento_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("equipamento.id", ondelete="RESTRICT")
    )
    estado: Mapped[EstadoOcorrencia] = mapped_column(
        enum_pg(EstadoOcorrencia, "estado_ocorrencia"), server_default=text("'ABERTA'")
    )
    resolvida_em: Mapped[datetime | None]
    resolvida_por: Mapped[UUID | None] = mapped_column(
        ForeignKey("funcionario.id", ondelete="RESTRICT")
    )

    operacao: Mapped[OperacaoModelo] = relationship(back_populates="ocorrencias")


class InterrupcaoModelo(Base):
    """Uma parada da operação (``Interrupcao`` do domínio). A chave é a própria ocorrência.

    Só pode ser *fechada* uma vez (``encerrada_em`` + ``desfecho``) e nunca é apagada
    (gatilho ``trg_interrupcao_historico``).
    """

    __tablename__ = "interrupcao"
    __table_args__ = (
        ForeignKeyConstraint(
            ["ocorrencia_id", "operacao_id"],
            ["ocorrencia.id", "ocorrencia.operacao_id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("minutos_operados >= 0", name="minutos_nao_negativos"),
        CheckConstraint(
            "(encerrada_em IS NULL) = (desfecho IS NULL)", name="encerramento_completo"
        ),
        # No máximo uma interrupção aberta por operação (invariante do domínio).
        Index(
            "uq_interrupcao_aberta_por_operacao",
            "operacao_id",
            unique=True,
            postgresql_where=text("encerrada_em IS NULL"),
        ),
    )

    ocorrencia_id: Mapped[UUID] = mapped_column(primary_key=True)
    operacao_id: Mapped[UUID] = mapped_column(ForeignKey("operacao.id", ondelete="RESTRICT"))
    interrompida_em: Mapped[datetime]
    minutos_operados: Mapped[int] = mapped_column(Integer)
    doca_id: Mapped[UUID | None] = mapped_column(ForeignKey("doca.id", ondelete="RESTRICT"))
    encerrada_em: Mapped[datetime | None]
    desfecho: Mapped[DesfechoInterrupcao | None] = mapped_column(
        enum_pg(DesfechoInterrupcao, "desfecho_interrupcao")
    )

    operacao: Mapped[OperacaoModelo] = relationship(back_populates="interrupcoes")


class AlocacaoModelo(Base):
    """Uso de UM recurso por UMA operação durante um intervalo. Aberta = ``liberada_em IS NULL``.

    É a única fonte da ocupação dos recursos e guarda o histórico de alocações. O tipo do recurso
    é quem está preenchido entre ``vaga_id``, ``doca_id`` e ``equipamento_id`` (exatamente um).
    """

    __tablename__ = "alocacao"
    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(vaga_id, doca_id, equipamento_id) = 1", name="exatamente_um_recurso"
        ),
        # Um recurso não fica aberto em duas alocações (nem para a mesma operação).
        Index(
            "uq_alocacao_vaga_aberta",
            "vaga_id",
            unique=True,
            postgresql_where=text("liberada_em IS NULL"),
        ),
        Index(
            "uq_alocacao_doca_aberta",
            "doca_id",
            unique=True,
            postgresql_where=text("liberada_em IS NULL"),
        ),
        Index(
            "uq_alocacao_equipamento_aberto",
            "equipamento_id",
            unique=True,
            postgresql_where=text("liberada_em IS NULL"),
        ),
        # Uma operação segura, no máximo, uma vaga, uma doca e um equipamento de cada vez.
        Index(
            "uq_alocacao_operacao_vaga_aberta",
            "operacao_id",
            unique=True,
            postgresql_where=text("liberada_em IS NULL AND vaga_id IS NOT NULL"),
        ),
        Index(
            "uq_alocacao_operacao_doca_aberta",
            "operacao_id",
            unique=True,
            postgresql_where=text("liberada_em IS NULL AND doca_id IS NOT NULL"),
        ),
        Index(
            "uq_alocacao_operacao_equipamento_aberto",
            "operacao_id",
            unique=True,
            postgresql_where=text("liberada_em IS NULL AND equipamento_id IS NOT NULL"),
        ),
        Index("ix_alocacao_operacao_alocada_em", "operacao_id", "alocada_em"),
    )

    id: Mapped[UUID] = pk_uuid()
    operacao_id: Mapped[UUID] = mapped_column(ForeignKey("operacao.id", ondelete="RESTRICT"))
    vaga_id: Mapped[UUID | None] = mapped_column(ForeignKey("vaga.id", ondelete="RESTRICT"))
    doca_id: Mapped[UUID | None] = mapped_column(ForeignKey("doca.id", ondelete="RESTRICT"))
    equipamento_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("equipamento.id", ondelete="RESTRICT")
    )
    alocada_em: Mapped[datetime]
    liberada_em: Mapped[datetime | None]

    operacao: Mapped[OperacaoModelo] = relationship(back_populates="alocacoes")
