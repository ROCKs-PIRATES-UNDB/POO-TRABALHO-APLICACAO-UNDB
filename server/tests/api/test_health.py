from __future__ import annotations

from fastapi.testclient import TestClient

from app import __version__
from app.core.config import Settings
from app.main import create_app


def test_health_responde_ok(client: TestClient):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json() == {
        "status": "ok",
        "servico": "terminal-portuario-server",
        "versao": __version__,
        "ambiente": "test",
        "agora": "2026-11-13T12:00:00Z",
    }


def test_health_usa_o_relogio_injetado(client: TestClient, relogio):
    from datetime import timedelta

    relogio.avancar(timedelta(hours=1, minutes=30))
    assert client.get("/api/v1/health").json()["agora"] == "2026-11-13T13:30:00Z"


def test_openapi_e_docs_ficam_sob_o_prefixo_da_versao(client: TestClient):
    r = client.get("/api/v1/openapi.json")
    assert r.status_code == 200
    esquema = r.json()
    assert esquema["info"]["title"] == "Terminal Portuário — API"
    assert "/api/v1/health" in esquema["paths"]
    assert client.get("/api/v1/docs").status_code == 200
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_rota_inexistente_devolve_404(client: TestClient):
    assert client.get("/api/v1/nao-existe").status_code == 404


def test_cors_libera_somente_as_origens_configuradas():
    settings = Settings(_env_file=None, env="test", cors_origins=["https://painel.exemplo.com"])
    client = TestClient(create_app(settings=settings))
    permitida = client.get("/api/v1/health", headers={"Origin": "https://painel.exemplo.com"})
    negada = client.get("/api/v1/health", headers={"Origin": "https://outro.exemplo.com"})
    assert permitida.headers.get("access-control-allow-origin") == "https://painel.exemplo.com"
    assert "access-control-allow-origin" not in negada.headers


def test_cors_preflight_aceita_post_do_front(client: TestClient):
    r = client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "http://localhost:3000"
