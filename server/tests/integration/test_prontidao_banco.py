"""Readiness contra um PostgreSQL real (banco descartável criado por ``banco_temporario``)."""

from __future__ import annotations

import threading
import time

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core.config import Settings
from app.infrastructure.db.engine import criar_engine
from app.infrastructure.db.sonda import SondaPostgres
from app.infrastructure.db.uow import criar_fabrica_de_uow
from app.main import create_app

SEGREDO_DE_TESTE = "senha-super-secreta-do-banco"


def _sessoes_no_banco(url: str) -> int:
    """Conexões abertas no servidor para este banco (a de consulta inclusive)."""
    admin = create_engine(url)
    try:
        with admin.connect() as conexao:
            return int(
                conexao.execute(
                    text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()")
                ).scalar_one()
            )
    finally:
        admin.dispose()


def test_sonda_confirma_um_banco_que_responde(banco_vazio: str):
    sonda = SondaPostgres.para_url(banco_vazio)
    try:
        sonda.verificar()  # não levanta
    finally:
        sonda.encerrar()


def test_readiness_pelo_lifespan_com_banco_real(banco_vazio: str):
    settings = Settings(_env_file=None, env="test", database_url=banco_vazio)
    with TestClient(create_app(settings)) as client:
        r = client.get("/api/v1/health/ready")
        assert r.status_code == 200
        assert r.json()["verificacoes"] == {"banco": "ok"}
        assert SEGREDO_DE_TESTE not in r.text


def test_pool_operacional_saturado_nao_faz_a_readiness_esperar(banco_vazio: str):
    """O pool de requisições com 1 conexão, ocupada: um pedido operacional fica preso à espera
    (pool_timeout padrão de 30 s), mas a readiness usa conexão própria e responde na hora."""
    operacional = criar_engine(banco_vazio, pool_size=1, max_overflow=0)
    sonda = SondaPostgres.para_url(banco_vazio)
    app = create_app(
        Settings(_env_file=None, env="test"),
        fabrica_de_uow=criar_fabrica_de_uow(operacional),
        sonda_do_banco=sonda,
    )
    ocupada = operacional.connect()  # esgota o pool operacional
    preso = threading.Thread(target=lambda: operacional.connect().close(), daemon=True)
    try:
        preso.start()
        time.sleep(0.5)
        assert preso.is_alive(), "o pool deveria estar saturado (pedido operacional preso)"

        client = TestClient(app)
        inicio = time.monotonic()
        pronta = client.get("/api/v1/health/ready")
        duracao = time.monotonic() - inicio
        viva = client.get("/api/v1/health")
        assert pronta.status_code == 200 and pronta.json()["verificacoes"] == {"banco": "ok"}
        assert duracao < 2, f"readiness esperou o pool operacional ({duracao:.1f}s)"
        assert viva.status_code == 200
        assert preso.is_alive(), "o pedido operacional continua preso: a readiness não o liberou"
    finally:
        ocupada.close()  # libera o pool: o pedido preso termina
        preso.join(timeout=10)
        sonda.encerrar()
        operacional.dispose()
    assert not preso.is_alive()


def test_chamadas_repetidas_nao_acumulam_conexoes(banco_vazio: str):
    sonda = SondaPostgres.para_url(banco_vazio)
    try:
        antes = _sessoes_no_banco(banco_vazio)
        for _ in range(40):
            sonda.verificar()
        depois = _sessoes_no_banco(banco_vazio)
    finally:
        sonda.encerrar()
    assert depois == antes, f"sessões no servidor: antes={antes}, depois={depois}"


def test_readiness_com_o_banco_real_derrubado_depois_de_ok(banco_vazio: str):
    """O banco existe e responde; ao ser removido, a mesma sonda passa a falhar (503)."""
    from tests.integration.conftest import URL_ADMIN

    sonda = SondaPostgres.para_url(banco_vazio)
    client = TestClient(create_app(Settings(_env_file=None, env="test"), sonda_do_banco=sonda))
    try:
        assert client.get("/api/v1/health/ready").status_code == 200
        nome = banco_vazio.rsplit("/", 1)[1]
        admin = create_engine(URL_ADMIN, isolation_level="AUTOCOMMIT")
        with admin.connect() as conexao:
            conexao.execute(text(f'ALTER DATABASE "{nome}" ALLOW_CONNECTIONS false'))
        admin.dispose()
        r = client.get("/api/v1/health/ready")
        assert r.status_code == 503
        assert r.json()["verificacoes"] == {"banco": "indisponivel"}
        assert client.get("/api/v1/health").status_code == 200
    finally:
        sonda.encerrar()
