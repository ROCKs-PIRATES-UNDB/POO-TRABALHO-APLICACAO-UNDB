"""Cadastro: transportadoras, motoristas, caminhões e funcionários."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.tipos import FuncaoFuncionario, TipoOperacao
from app.infrastructure.db.base import Base, enum_pg, pk_uuid


class TransportadoraModelo(Base):
    """Transportadora. Identidade por nome (D3-T): espaços repetidos unificados e sem distinção de
    maiúsculas, a mesma chave de ``domain.cadastro.chave_da_transportadora``."""

    __tablename__ = "transportadora"
    __table_args__ = (
        CheckConstraint("nome ~ '\\S'", name="nome_preenchido"),
        Index(
            "uq_transportadora_nome_normalizado",
            text(r"lower(regexp_replace(btrim(nome), '\s+', ' ', 'g'))"),
            unique=True,
        ),
    )

    id: Mapped[UUID] = pk_uuid()
    nome: Mapped[str]


class MotoristaModelo(Base):
    """Motorista (D7.1: ligado à operação, não ao caminhão).

    D4-M: identificado pelo ``documento`` na forma canônica (letras e dígitos em maiúsculas,
    ``domain.cadastro.normalizar_documento``). Duas operações do mesmo motorista apontam para o
    mesmo cadastro; o nome nunca é chave de identidade.
    """

    __tablename__ = "motorista"
    __table_args__ = (
        UniqueConstraint("documento"),
        CheckConstraint("nome ~ '\\S'", name="nome_preenchido"),
        CheckConstraint("documento ~ '^[0-9A-Z]+$'", name="documento_canonico"),
    )

    id: Mapped[UUID] = pk_uuid()
    nome: Mapped[str]
    documento: Mapped[str]


class CaminhaoModelo(Base):
    """Veículo. ``placa`` já vem canônica do domínio (``cadastro.normalizar_placa``, B-13).

    O banco repete a forma canônica (5 a 8 letras ou dígitos maiúsculos, com ao menos uma letra e
    um dígito) e garante a unicidade: ``ABC-1D23`` e ``abc 1d23`` não podem virar dois caminhões.
    """

    __tablename__ = "caminhao"
    __table_args__ = (
        UniqueConstraint("placa"),
        CheckConstraint(
            "placa ~ '^[A-Z0-9]{5,8}$' AND placa ~ '[A-Z]' AND placa ~ '[0-9]'",
            name="placa_canonica",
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
    ativo: Mapped[bool] = mapped_column(server_default=text("true"))


class CredencialModelo(Base):
    """Credencial de acesso do funcionário (D5-R). Separada de ``funcionario`` de propósito: o
    hash da senha nunca viaja nos objetos de domínio nem nas consultas de cadastro.

    ``login`` é gravado em minúsculas. ``senha_hash`` é o hash Argon2 completo (algoritmo,
    parâmetros e sal incluídos). ``senha_alterada_em`` invalida tokens emitidos antes da troca.
    ``falhas_consecutivas`` e ``bloqueada_ate`` limitam tentativas de adivinhar a senha.
    """

    __tablename__ = "credencial"
    __table_args__ = (
        UniqueConstraint("login"),
        CheckConstraint(
            "login = lower(login) AND login ~ '^[a-z0-9._@-]{3,64}$'", name="login_valido"
        ),
        CheckConstraint("senha_hash ~ '\\S'", name="senha_hash_preenchido"),
        CheckConstraint("falhas_consecutivas >= 0", name="falhas_nao_negativas"),
    )

    funcionario_id: Mapped[UUID] = mapped_column(
        ForeignKey("funcionario.id", ondelete="RESTRICT"), primary_key=True
    )
    login: Mapped[str]
    senha_hash: Mapped[str]
    senha_alterada_em: Mapped[datetime]
    falhas_consecutivas: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    bloqueada_ate: Mapped[datetime | None]
    criada_em: Mapped[datetime]
