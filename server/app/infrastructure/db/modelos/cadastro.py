"""Cadastro: transportadoras, motoristas, caminhões e funcionários."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.tipos import FuncaoFuncionario, TipoOperacao
from app.infrastructure.db.base import Base, enum_pg, pk_uuid


class TransportadoraModelo(Base):
    __tablename__ = "transportadora"
    __table_args__ = (CheckConstraint("nome ~ '\\S'", name="nome_preenchido"),)

    id: Mapped[UUID] = pk_uuid()
    nome: Mapped[str]


class MotoristaModelo(Base):
    """Motorista (D7.1: ligado à operação, não ao caminhão).

    Sem unicidade por documento: buscar-ou-criar motorista não foi decidido (ver relatório B3).
    """

    __tablename__ = "motorista"
    __table_args__ = (
        CheckConstraint("nome ~ '\\S' AND documento ~ '\\S'", name="dados_preenchidos"),
    )

    id: Mapped[UUID] = pk_uuid()
    nome: Mapped[str]
    documento: Mapped[str]


class CaminhaoModelo(Base):
    """Veículo. ``placa`` já vem normalizada pelo domínio (``cadastro.normalizar_placa``).

    O banco só exige o que qualquer normalização futura (B-13) também cumpriria: sem espaço em
    branco
    nas pontas, em maiúsculas e não vazia. A unicidade vale sobre a placa exatamente como gravada.
    """

    __tablename__ = "caminhao"
    __table_args__ = (
        UniqueConstraint("placa"),
        CheckConstraint(
            r"placa <> '' AND placa = upper(placa) AND placa !~ '^\s|\s$'",
            name="placa_normalizada",
        ),
    )

    id: Mapped[UUID] = pk_uuid()
    placa: Mapped[str]
    transportadora_id: Mapped[UUID] = mapped_column(
        ForeignKey("transportadora.id", ondelete="RESTRICT"), index=True
    )

    transportadora: Mapped[TransportadoraModelo] = relationship()


class FuncionarioModelo(Base):
    __tablename__ = "funcionario"

    id: Mapped[UUID] = pk_uuid()
    nome: Mapped[str]
    funcao: Mapped[FuncaoFuncionario] = mapped_column(
        enum_pg(FuncaoFuncionario, "funcao_funcionario")
    )
    habilitacoes: Mapped[list[TipoOperacao]] = mapped_column(
        ARRAY(enum_pg(TipoOperacao, "tipo_operacao")),
        server_default=text("'{}'::tipo_operacao[]"),
    )
