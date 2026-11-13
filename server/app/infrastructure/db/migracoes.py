"""Executa as migrações do Alembic por código (testes, CLI e a subida do contêiner na B9)."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Connection

PASTA_DAS_MIGRACOES = Path(__file__).resolve().parent / "migrations"


def configuracao(database_url: str | None = None, conexao: Connection | None = None) -> Config:
    """Configuração do Alembic sem depender de ``alembic.ini`` nem do diretório atual."""
    cfg = Config()
    cfg.set_main_option("script_location", str(PASTA_DAS_MIGRACOES))
    if database_url:
        # ``%`` é caractere especial na configuração (interpolação): escapa.
        cfg.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    if conexao is not None:
        cfg.attributes["connection"] = conexao
    return cfg


def atualizar(database_url: str | None = None, revisao: str = "head") -> None:
    command.upgrade(configuracao(database_url), revisao)


def reverter(database_url: str | None = None, revisao: str = "base") -> None:
    command.downgrade(configuracao(database_url), revisao)
