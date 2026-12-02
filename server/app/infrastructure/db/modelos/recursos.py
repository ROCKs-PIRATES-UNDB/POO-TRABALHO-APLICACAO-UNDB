"""Recursos físicos: áreas, vagas, docas e equipamentos.

A ocupação NÃO é uma coluna do recurso: é a existência de uma ``alocacao`` aberta
(``liberada_em IS NULL``). Assim há uma só fonte de verdade e um recurso não pode, por construção,
"estar ocupado" sem alocação nem apontar para duas operações. ``em_manutencao`` é a única
condição própria do recurso; o banco impede que ela coexista com uma alocação aberta (gatilhos
``trg_*_manutencao``). O estado do domínio (``LIVRE``/``DISPONIVEL``/``OCUPADO``/``EM_MANUTENCAO``)
é montado pelo repositório (B4) a partir disso.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.tipos import CategoriaEquipamento, TipoOperacao
from app.infrastructure.db.base import Base, enum_pg, pk_uuid

if TYPE_CHECKING:
    from app.infrastructure.db.modelos.operacao import AlocacaoModelo

_ABERTA = "and_({alvo}.{coluna} == {recurso}.id, AlocacaoModelo.liberada_em.is_(None))"


class AreaModelo(Base):
    __tablename__ = "area"
    __table_args__ = (
        CheckConstraint(
            "interditada OR motivo_interdicao IS NULL", name="motivo_so_se_interditada"
        ),
        CheckConstraint(
            "motivo_interdicao IS NULL OR motivo_interdicao ~ '\\S'",
            name="motivo_preenchido",
        ),
    )

    id: Mapped[UUID] = pk_uuid()
    nome: Mapped[str]
    refrigerada: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    autorizada_carga_perigosa: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    interditada: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    motivo_interdicao: Mapped[str | None]


class VagaModelo(Base):
    __tablename__ = "vaga"
    # O código identifica a vaga para quem opera: único, sem distinguir maiúsculas nem espaços nas
    # pontas (``V-01`` e `` v-01`` são a mesma vaga).
    __table_args__ = (
        CheckConstraint("codigo ~ '\\S'", name="codigo_preenchido"),
        Index("uq_vaga_codigo_normalizado", text("upper(btrim(codigo))"), unique=True),
    )

    id: Mapped[UUID] = pk_uuid()
    codigo: Mapped[str]
    area_id: Mapped[UUID] = mapped_column(ForeignKey("area.id", ondelete="RESTRICT"), index=True)
    em_manutencao: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    # Desativado = fora de operação, mas ainda referenciado pelo histórico (RF10).
    ativo: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))

    area: Mapped[AreaModelo] = relationship()
    alocacao_aberta: Mapped[AlocacaoModelo | None] = relationship(
        "AlocacaoModelo",
        primaryjoin=_ABERTA.format(alvo="AlocacaoModelo", coluna="vaga_id", recurso="VagaModelo"),
        viewonly=True,
        uselist=False,
    )


class DocaModelo(Base):
    __tablename__ = "doca"
    __table_args__ = (
        CheckConstraint("codigo ~ '\\S'", name="codigo_preenchido"),
        Index("uq_doca_codigo_normalizado", text("upper(btrim(codigo))"), unique=True),
    )

    id: Mapped[UUID] = pk_uuid()
    codigo: Mapped[str]
    area_id: Mapped[UUID] = mapped_column(ForeignKey("area.id", ondelete="RESTRICT"), index=True)
    # NULL = aceita carga e descarga (``Doca.tipo`` do domínio).
    tipo: Mapped[TipoOperacao | None] = mapped_column(enum_pg(TipoOperacao, "tipo_operacao"))
    em_manutencao: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    # Desativado = fora de operação, mas ainda referenciado pelo histórico (RF10).
    ativo: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))

    area: Mapped[AreaModelo] = relationship()
    alocacao_aberta: Mapped[AlocacaoModelo | None] = relationship(
        "AlocacaoModelo",
        primaryjoin=_ABERTA.format(alvo="AlocacaoModelo", coluna="doca_id", recurso="DocaModelo"),
        viewonly=True,
        uselist=False,
    )


class EquipamentoModelo(Base):
    """Equipamento genérico (D5): compatível por tipo de operação e por aceitar carga frágil."""

    __tablename__ = "equipamento"

    id: Mapped[UUID] = pk_uuid()
    nome: Mapped[str]
    tipos_compativeis: Mapped[list[TipoOperacao]] = mapped_column(
        ARRAY(enum_pg(TipoOperacao, "tipo_operacao")),
        server_default=text("ARRAY['CARGA','DESCARGA']::tipo_operacao[]"),
    )
    aceita_carga_fragil: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    # NULL = equipamento sem categoria (cadastrado antes do RF10).
    categoria: Mapped[CategoriaEquipamento | None] = mapped_column(
        enum_pg(CategoriaEquipamento, "categoria_equipamento")
    )
    em_manutencao: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    # Desativado = fora de operação, mas ainda referenciado pelo histórico (RF10).
    ativo: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))

    alocacao_aberta: Mapped[AlocacaoModelo | None] = relationship(
        "AlocacaoModelo",
        primaryjoin=_ABERTA.format(
            alvo="AlocacaoModelo", coluna="equipamento_id", recurso="EquipamentoModelo"
        ),
        viewonly=True,
        uselist=False,
    )
