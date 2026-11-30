"""Melhoria 1 · ``GET /drivers/lookup`` sem banco: o contrato de acesso continua valendo."""

from __future__ import annotations

from fastapi.testclient import TestClient

BUSCA = "/api/v1/drivers/lookup"


def test_sem_token_responde_401_mesmo_sem_banco(client: TestClient):
    r = client.get(BUSCA, params={"documento": "12345678909"})
    assert r.status_code == 401
    assert r.json()["codigo"] == "NAO_AUTENTICADO"


def test_com_token_mas_sem_autenticacao_configurada_responde_503(client: TestClient):
    r = client.get(
        BUSCA, params={"documento": "12345678909"}, headers={"Authorization": "Bearer qualquer"}
    )
    assert r.status_code == 503
    assert r.json()["codigo"] == "AUTENTICACAO_NAO_CONFIGURADA"
