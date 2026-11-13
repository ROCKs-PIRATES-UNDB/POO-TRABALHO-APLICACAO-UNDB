"""Política de fila persistida (substitui a variável global do original, defeito B-15).

Cada alteração é uma NOVA versão (as antigas ficam, imutáveis, com quem e quando); a vigente é a
de maior ``ordem``. Os pesos são linhas filhas, uma por característica, como o ``Mapping`` do
domínio (característica ausente vale 0). Sem versão gravada, a aplicação usa ``PoliticaFila()``.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, Double, ForeignKey, Identity, Integer
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.tipos import CaracteristicaCarga
from app.infrastructure.db.base import Base, enum_pg, pk_uuid


class PoliticaFilaModelo(Base):
    __tablename__ = "politica_fila"
    __table_args__ = (
        # Mesma regra do domínio (bônus > 0); rejeita também NaN e infinito.
        CheckConstraint(
            "bonus_por_minuto > 0 AND bonus_por_minuto < 'Infinity'::double precision",
            name="bonus_positivo",
        ),
    )

    id: Mapped[UUID] = pk_uuid()
    ordem: Mapped[int] = mapped_column(BigInteger, Identity(always=True), nullable=False)
    bonus_por_minuto: Mapped[float] = mapped_column(Double)
    definida_em: Mapped[datetime]
    definida_por: Mapped[UUID | None] = mapped_column(
        ForeignKey("funcionario.id", ondelete="RESTRICT")
    )

    pesos: Mapped[list[PoliticaFilaPesoModelo]] = relationship(
        order_by="PoliticaFilaPesoModelo.caracteristica"
    )


class PoliticaFilaPesoModelo(Base):
    __tablename__ = "politica_fila_peso"

    politica_id: Mapped[UUID] = mapped_column(
        ForeignKey("politica_fila.id", ondelete="RESTRICT"), primary_key=True
    )
    caracteristica: Mapped[CaracteristicaCarga] = mapped_column(
        enum_pg(CaracteristicaCarga, "caracteristica_carga"), primary_key=True
    )
    peso: Mapped[int] = mapped_column(Integer)
