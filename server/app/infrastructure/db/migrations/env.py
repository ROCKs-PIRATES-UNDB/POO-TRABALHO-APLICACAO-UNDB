"""Ambiente do Alembic.

A URL do banco vem, nesta ordem, de: conexão já aberta (``config.attributes["connection"]``, usada
pelos testes e pelo código), ``sqlalchemy.url`` informado na configuração ou ``DATABASE_URL``.
"""

from __future__ import annotations

from alembic import context
from sqlalchemy import create_engine, pool

from app.core.config import obter_settings
from app.infrastructure.db import modelos  # noqa: F401  (registra as tabelas no metadata)
from app.infrastructure.db.base import Base

config = context.config
target_metadata = Base.metadata


def _url() -> str:
    url = config.get_main_option("sqlalchemy.url") or obter_settings().database_url
    if not url:
        raise RuntimeError(
            "DATABASE_URL não definida. Exemplo: "
            "postgresql+psycopg://USUARIO:SENHA@localhost:5432/NOME_DO_BANCO"
        )
    return url


def _executar(conexao) -> None:  # noqa: ANN001
    context.configure(
        connection=conexao,
        target_metadata=target_metadata,
        compare_type=True,
        # O PostgreSQL só aceita ALTER TYPE ... ADD VALUE fora de bloco em versões antigas;
        # cada revisão roda na sua transação.
        transaction_per_migration=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def rodar_offline() -> None:
    context.configure(
        url=_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def rodar_online() -> None:
    conexao = config.attributes.get("connection")
    if conexao is not None:
        _executar(conexao)
        return
    engine = create_engine(_url(), poolclass=pool.NullPool)
    try:
        with engine.connect() as nova:
            _executar(nova)
    finally:
        engine.dispose()


if context.is_offline_mode():
    rodar_offline()
else:
    rodar_online()
