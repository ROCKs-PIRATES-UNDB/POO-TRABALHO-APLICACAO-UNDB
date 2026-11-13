"""Base declarativa, convenção de nomes e tipos de coluna compartilhados.

Decisões (B3):

- **Datas:** toda coluna de data é ``TIMESTAMPTZ`` e passa por ``InstanteUTC``, que recusa
  ``datetime`` sem fuso (o defeito B-02 do back-end original) e devolve sempre em UTC. O PostgreSQL
  guarda o instante absoluto; UTC é só a referência de entrada e de saída.
- **Enums:** tipos nativos do PostgreSQL. São gravados pelo *nome* do membro Python
  (``FRAGIL``, ``PRIORITARIA``), em ASCII e estável; os valores da API (``"frágil"``) continuam
  sendo os do domínio. Um teste confere que o banco e o domínio têm os mesmos rótulos.
- **Nomes de restrições:** convenção fixa, para a migração e os testes se referirem a elas.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from uuid import UUID, uuid4

from sqlalchemy import MetaData, Text, text
from sqlalchemy.dialects.postgresql import ENUM
from sqlalchemy.orm import DeclarativeBase, MappedColumn, mapped_column
from sqlalchemy.types import TIMESTAMP, TypeDecorator

CONVENCAO_DE_NOMES = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class InstanteUTC(TypeDecorator):
    """``TIMESTAMPTZ`` que só aceita ``datetime`` com fuso e devolve em UTC."""

    impl = TIMESTAMP
    cache_ok = True

    def __init__(self) -> None:
        super().__init__(timezone=True)

    def process_bind_param(self, value: datetime | None, dialect):  # noqa: ANN001
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Instante sem fuso horário: use um datetime com tzinfo.")
        return value.astimezone(timezone.utc)

    def process_result_value(self, value: datetime | None, dialect):  # noqa: ANN001
        return None if value is None else value.astimezone(timezone.utc)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=CONVENCAO_DE_NOMES)
    type_annotation_map = {  # noqa: RUF012
        str: Text,
        datetime: InstanteUTC,
    }


def pk_uuid() -> MappedColumn[UUID]:
    """Chave primária UUID. O domínio gera os ids; o banco só preenche se ninguém informar."""
    return mapped_column(primary_key=True, default=uuid4, server_default=text("gen_random_uuid()"))


def enum_pg(enum_python: type[Enum], nome: str) -> ENUM:
    """Enum nativo do PostgreSQL ligado a um ``Enum`` do domínio (gravado pelo nome do membro).

    ``create_type=False``: o tipo é criado pela migração, nunca pelo ORM.
    """
    return ENUM(enum_python, name=nome, create_type=False, validate_strings=True)
