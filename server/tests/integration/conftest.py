"""Fixtures dos testes de banco (PostgreSQL real, nunca SQLite nem mocks).

Como rodar: aponte ``TEST_DATABASE_URL`` para um servidor PostgreSQL 14+ (um usuário que possa
criar bancos). Cada execução cria um banco descartável, aplica as migrações do Alembic e o apaga no
fim. Sem a variável, estes testes são pulados (o motivo aparece no resumo do pytest).

    TEST_DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1:5432/postgres pytest tests/integration
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho
from app.infrastructure.db import modelos  # noqa: F401
from app.infrastructure.db.base import Base
from app.infrastructure.db.engine import criar_engine
from app.infrastructure.db.migracoes import atualizar
from app.infrastructure.db.uow import criar_fabrica_de_uow
from tests.integration.cenario import Cenario

URL_ADMIN = os.environ.get("TEST_DATABASE_URL")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "tests/integration" in str(item.path).replace("\\", "/"):
            item.add_marker(pytest.mark.integracao)


@contextmanager
def banco_temporario() -> Iterator[str]:
    """Cria um banco vazio, devolve a URL e o apaga ao sair."""
    if not URL_ADMIN:
        pytest.skip("defina TEST_DATABASE_URL (PostgreSQL 14+) para rodar os testes de banco")
    admin = create_engine(URL_ADMIN, isolation_level="AUTOCOMMIT")
    nome = f"tp_teste_{uuid.uuid4().hex[:12]}"
    with admin.connect() as conexao:
        conexao.execute(text(f'CREATE DATABASE "{nome}"'))
    try:
        yield make_url(URL_ADMIN).set(database=nome).render_as_string(hide_password=False)
    finally:
        with admin.connect() as conexao:
            conexao.execute(text(f'DROP DATABASE IF EXISTS "{nome}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def banco_vazio() -> Iterator[str]:
    """Banco sem nenhuma migração aplicada (para testar a própria migração)."""
    with banco_temporario() as url:
        yield url


@pytest.fixture(scope="session")
def url_migrada() -> Iterator[str]:
    with banco_temporario() as url:
        atualizar(url)
        yield url


@pytest.fixture(scope="session")
def engine(url_migrada: str) -> Iterator[Engine]:
    motor = criar_engine(url_migrada)
    yield motor
    motor.dispose()


@pytest.fixture(autouse=True)
def _tabelas_vazias(request: pytest.FixtureRequest) -> None:
    """Isolamento: cada teste de banco começa com todas as tabelas vazias."""
    if "engine" not in request.fixturenames:
        return
    motor: Engine = request.getfixturevalue("engine")
    tabelas = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with motor.begin() as conexao:
        conexao.execute(text(f"TRUNCATE {tabelas} RESTART IDENTITY CASCADE"))


@pytest.fixture
def sessao(engine: Engine) -> Iterator[Session]:
    with Session(engine, expire_on_commit=False) as s:
        yield s
        s.rollback()


@pytest.fixture
def c(sessao: Session) -> Cenario:
    """Atalho para montar dados de teste na sessão."""
    return Cenario(sessao)


@pytest.fixture
def fabrica(engine: Engine) -> FabricaDeUnidadeDeTrabalho:
    """Fábrica de unidades de trabalho (B4) sobre o banco migrado: commits e rollbacks reais."""
    return criar_fabrica_de_uow(engine)
