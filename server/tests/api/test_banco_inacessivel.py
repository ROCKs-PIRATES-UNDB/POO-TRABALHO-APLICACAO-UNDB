"""``DATABASE_URL`` definida, mas o PostgreSQL não responde: 503 padronizado (P2 da Fase 3.2).

Não precisa de PostgreSQL nem mexe em nenhum banco: a URL aponta para uma porta em que ninguém
escuta, então a conexão é recusada na hora (o mesmo que um banco desligado).
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.tempo import RelogioFixo
from app.main import create_app

SENHA_DO_BANCO = "senha-do-banco-xyz"
URL_SEM_BANCO = f"postgresql+psycopg://usuario:{SENHA_DO_BANCO}@127.0.0.1:1/terminal"
SEGREDO = "chave-de-teste-com-mais-de-trinta-e-dois-caracteres"
BASE = "/api/v1"


@pytest.fixture
def cliente(relogio: RelogioFixo) -> Iterator[TestClient]:
    settings = Settings(
        _env_file=None, env="test", database_url=URL_SEM_BANCO, auth_secret_key=SEGREDO
    )
    # ``with`` roda o ciclo de vida: o engine é criado como em produção (conexão só no 1º uso).
    with TestClient(create_app(settings=settings, relogio=relogio)) as c:
        yield c


def _token(cliente: TestClient, relogio: RelogioFixo) -> dict[str, str]:
    emitido = cliente.app.state.emissor_de_token.emitir(uuid4(), 1, relogio.agora())  # type: ignore[attr-defined]
    return {"Authorization": f"Bearer {emitido.token}"}


def _confere_503(r, caplog) -> None:
    assert r.status_code == 503, r.text
    assert r.headers["content-type"].startswith("application/json")
    assert r.json()["codigo"] == "BANCO_INDISPONIVEL"
    assert isinstance(r.json()["detail"], str) and r.json()["detail"]
    for onde in (r.text, caplog.text):
        assert SENHA_DO_BANCO not in onde
    assert "127.0.0.1" not in r.text and "Traceback" not in r.text


def test_liveness_continua_ok_e_readiness_diz_que_o_banco_esta_fora(cliente):
    assert cliente.get(f"{BASE}/health").status_code == 200
    r = cliente.get(f"{BASE}/health/ready")
    assert r.status_code == 503
    assert r.json()["verificacoes"]["banco"] == "indisponivel"


def test_login_com_banco_fora_responde_503_padronizado(cliente, caplog):
    with caplog.at_level(logging.ERROR, logger="app.api"):
        r = cliente.post(f"{BASE}/auth/login", json={"login": "admin", "senha": "qualquer-senha-1"})
    _confere_503(r, caplog)


@pytest.mark.parametrize(
    "rota", ["/auth/me", "/dashboard", "/operations", "/resources", "/employees", "/queue"]
)
def test_rotas_autenticadas_com_banco_fora_respondem_503_padronizado(
    cliente, relogio, caplog, rota
):
    with caplog.at_level(logging.ERROR, logger="app.api"):
        r = cliente.get(f"{BASE}{rota}", headers=_token(cliente, relogio))
    _confere_503(r, caplog)


def test_o_503_traz_os_cabecalhos_de_cors_para_o_front_conseguir_le_lo(cliente):
    origem = "http://localhost:3000"
    r = cliente.post(
        f"{BASE}/auth/login",
        json={"login": "admin", "senha": "qualquer-senha-1"},
        headers={"Origin": origem},
    )
    assert r.status_code == 503
    assert r.headers.get("access-control-allow-origin") == origem


def test_erros_de_autenticacao_e_validacao_nao_mudam_com_o_banco_fora(cliente):
    # Sem token: 401 antes de qualquer acesso ao banco.
    r = cliente.get(f"{BASE}/dashboard")
    assert r.status_code == 401 and r.json()["codigo"] == "NAO_AUTENTICADO"
    # Corpo inválido: 422 da validação, também antes do banco.
    r = cliente.post(f"{BASE}/auth/login", json={"login": "admin"})
    assert r.status_code == 422
