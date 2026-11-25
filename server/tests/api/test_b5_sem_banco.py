"""B5 · a API sem banco configurado continua de pé e responde com clareza (sem PostgreSQL)."""

from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

BASE = "/api/v1/operations"
CORPO = {
    "placa": "ABC1D23",
    "transportadora": "Rota Sul",
    "motorista": {"nome": "João", "documento": "1"},
    "descricao_carga": "Soja",
    "caracteristicas": ["comum"],
    "tipo": "descarga",
    "documentacao_regular": True,
    "exige_inspecao": False,
}
# Um token qualquer: sem banco a conferência dele falha com 503 (antes de saber se o token vale).
CABECALHO = {"Authorization": "Bearer qualquer"}


def test_health_continua_respondendo_sem_banco(client: TestClient):
    assert client.get("/api/v1/health").status_code == 200


def test_rotas_sem_token_respondem_401_mesmo_sem_banco(client: TestClient):
    for resposta in (
        client.post(BASE, json=CORPO),
        client.get(f"{BASE}/{uuid4()}"),
        client.post(f"{BASE}/{uuid4()}/documentation", json={"regular": True}),
    ):
        assert resposta.status_code == 401
        assert resposta.json()["codigo"] == "NAO_AUTENTICADO"


def test_rotas_com_token_mas_sem_autenticacao_configurada_respondem_503(client: TestClient):
    for resposta in (
        client.post(BASE, json=CORPO, headers=CABECALHO),
        client.get(f"{BASE}/{uuid4()}", headers=CABECALHO),
    ):
        assert resposta.status_code == 503
        assert resposta.json()["codigo"] == "AUTENTICACAO_NAO_CONFIGURADA"


def test_com_autenticacao_e_sem_banco_o_503_e_de_banco(relogio):
    from tests.integration.apoio_b5 import SEGREDO

    app = create_app(
        settings=Settings(_env_file=None, env="test", auth_secret_key=SEGREDO), relogio=relogio
    )
    r = TestClient(app).get(f"{BASE}/{uuid4()}", headers=CABECALHO)
    assert r.status_code == 503
    assert r.json()["codigo"] == "BANCO_NAO_CONFIGURADO"


def test_sem_autenticacao_o_503_vem_antes_da_validacao_do_corpo(client: TestClient):
    """Quem chama precisa saber primeiro que o servidor não pode atendê-lo (e não corrigir um
    corpo que, mesmo correto, não seria atendido)."""
    assert client.post(BASE, json={}, headers=CABECALHO).status_code == 503


def test_subir_com_database_url_nao_conecta_ate_o_primeiro_uso(relogio):
    """O engine é preguiçoso: URL inalcançável não impede a API de subir e responder /health."""
    settings = Settings(
        _env_file=None,
        env="test",
        database_url="postgresql+psycopg://x:y@127.0.0.1:1/inexistente?connect_timeout=1",
    )
    app = create_app(settings=settings, relogio=relogio)
    with TestClient(app) as cliente:
        assert app.state.fabrica_de_uow is not None
        assert cliente.get("/api/v1/health").status_code == 200
    assert app.state.fabrica_de_uow is None  # engine descartado no desligamento


def test_fabrica_injetada_nao_e_substituida_nem_descartada(settings, relogio):
    def fabrica():  # nunca chamada: só provamos que o ciclo de vida a preserva
        raise AssertionError

    app = create_app(
        settings=Settings(
            _env_file=None, env="test", database_url="postgresql+psycopg://a@127.0.0.1:1/b"
        ),
        relogio=relogio,
        fabrica_de_uow=fabrica,
    )
    with TestClient(app):
        assert app.state.fabrica_de_uow is fabrica
    assert app.state.fabrica_de_uow is fabrica
