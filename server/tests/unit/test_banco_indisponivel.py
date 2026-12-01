"""Banco inacessível (P2 da Fase 3.2): só a falta de conexão vira 503; o resto não é mascarado."""

from __future__ import annotations

import logging

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg import errors as pg
from sqlalchemy.exc import DBAPIError, IntegrityError, OperationalError, ProgrammingError

from app.api.v1.erros import registrar_tratadores
from app.infrastructure.db.traducao_de_erros import banco_indisponivel

SEGREDO = "senha-secreta-123 host=bd-interno.exemplo SELECT * FROM funcionario"


def _envolver(classe: type[DBAPIError], orig: BaseException, **opcoes: bool) -> DBAPIError:
    return classe("SELECT 1", None, orig, **opcoes)


# (rótulo, erro) que significam "o banco não está atendendo".
INDISPONIVEL = [
    (
        "conexão recusada (sem SQLSTATE)",
        _envolver(OperationalError, psycopg.OperationalError(SEGREDO)),
    ),
    (
        "conexão invalidada pelo driver",
        _envolver(OperationalError, psycopg.OperationalError(SEGREDO), connection_invalidated=True),
    ),
    ("57P01 servidor desligando", _envolver(OperationalError, pg.AdminShutdown(SEGREDO))),
    ("57P03 ainda subindo", _envolver(OperationalError, pg.CannotConnectNow(SEGREDO))),
    ("53300 sem conexões livres", _envolver(OperationalError, pg.TooManyConnections(SEGREDO))),
    ("08006 falha de conexão", _envolver(OperationalError, pg.ConnectionFailure(SEGREDO))),
]

# Erros do banco que NÃO são indisponibilidade: defeito, dado ou concorrência.
NAO_INDISPONIVEL = [
    ("23505 unicidade", _envolver(IntegrityError, pg.UniqueViolation(SEGREDO))),
    ("23502 NOT NULL", _envolver(IntegrityError, pg.NotNullViolation(SEGREDO))),
    ("42601 SQL inválido", _envolver(ProgrammingError, pg.SyntaxError(SEGREDO))),
    ("42P01 tabela inexistente", _envolver(ProgrammingError, pg.UndefinedTable(SEGREDO))),
    ("40001 serialização", _envolver(OperationalError, pg.SerializationFailure(SEGREDO))),
    ("40P01 deadlock", _envolver(OperationalError, pg.DeadlockDetected(SEGREDO))),
    ("57014 consulta cancelada", _envolver(OperationalError, pg.QueryCanceled(SEGREDO))),
    ("55P03 trava indisponível", _envolver(OperationalError, pg.LockNotAvailable(SEGREDO))),
]


def _cliente(erro: BaseException) -> TestClient:
    app = FastAPI()
    registrar_tratadores(app)

    @app.get("/x")
    def _levantar() -> None:
        raise erro

    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize(("rotulo", "erro"), INDISPONIVEL, ids=[r for r, _ in INDISPONIVEL])
def test_classifica_falta_de_conexao_como_indisponivel(rotulo, erro):
    assert banco_indisponivel(erro) is True


@pytest.mark.parametrize(("rotulo", "erro"), NAO_INDISPONIVEL, ids=[r for r, _ in NAO_INDISPONIVEL])
def test_erro_de_sql_dados_ou_concorrencia_nao_e_indisponibilidade(rotulo, erro):
    assert banco_indisponivel(erro) is False


@pytest.mark.parametrize(("rotulo", "erro"), INDISPONIVEL, ids=[r for r, _ in INDISPONIVEL])
def test_indisponibilidade_vira_503_no_envelope_padrao_sem_vazar_nada(rotulo, erro, caplog):
    with caplog.at_level(logging.ERROR, logger="app.api"):
        r = _cliente(erro).get("/x")
    assert r.status_code == 503
    assert r.headers["content-type"].startswith("application/json")
    corpo = r.json()
    assert set(corpo) == {"codigo", "detail"}
    assert corpo["codigo"] == "BANCO_INDISPONIVEL"
    assert "senha" not in r.text and "SELECT" not in r.text and "bd-interno" not in r.text
    # O diagnóstico fica no log do servidor.
    assert any("Banco de dados indisponível" in m for m in caplog.messages)


@pytest.mark.parametrize(("rotulo", "erro"), NAO_INDISPONIVEL, ids=[r for r, _ in NAO_INDISPONIVEL])
def test_outros_erros_do_banco_continuam_como_antes_nao_viram_503(rotulo, erro):
    r = _cliente(erro).get("/x")
    assert r.status_code == 500
    assert "BANCO_INDISPONIVEL" not in r.text
