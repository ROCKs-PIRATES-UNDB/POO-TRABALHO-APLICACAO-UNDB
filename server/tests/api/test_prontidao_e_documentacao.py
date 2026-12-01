"""Hardening de implantação: documentação por ambiente e readiness (sem precisar de banco real)."""

from __future__ import annotations

import socket
import time
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.tempo import RelogioFixo
from app.infrastructure.db.sonda import SondaPostgres
from app.main import create_app

SEGREDO = "senha-super-secreta-do-banco"
URL_INALCANCAVEL = f"postgresql+psycopg://usuario_x:{SEGREDO}@127.0.0.1:1/banco_x"
ROTAS_DE_DOCUMENTACAO = ("/api/v1/docs", "/api/v1/openapi.json", "/api/v1/redoc")


def _app(env: str, **kwargs):
    return create_app(settings=Settings(_env_file=None, env=env), **kwargs)


@contextmanager
def _servidor_mudo() -> Iterator[int]:
    """Escuta numa porta local e nunca atende: a conexão TCP é aceita pelo sistema e fica muda."""
    soquete = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    soquete.bind(("127.0.0.1", 0))
    soquete.listen(8)
    try:
        yield soquete.getsockname()[1]
    finally:
        soquete.close()


class _SondaSaudavel:
    def verificar(self) -> None:
        return None


class _SondaQuebrada:
    def verificar(self) -> None:
        raise RuntimeError(f"connection to server failed: {URL_INALCANCAVEL}")


class TestDocumentacaoPorAmbiente:
    @pytest.mark.parametrize("env", ["development", "test"])
    def test_swagger_e_openapi_ficam_disponiveis(self, env: str):
        client = TestClient(_app(env))
        assert client.get("/api/v1/docs").status_code == 200
        r = client.get("/api/v1/openapi.json")
        assert r.status_code == 200
        assert "/api/v1/health" in r.json()["paths"]

    @pytest.mark.parametrize("env", ["development", "test", "production"])
    def test_redoc_nao_e_servido_em_nenhum_ambiente(self, env: str):
        assert TestClient(_app(env)).get("/api/v1/redoc").status_code == 404

    @pytest.mark.parametrize("rota", ROTAS_DE_DOCUMENTACAO)
    def test_producao_nao_serve_documentacao(self, rota: str):
        assert TestClient(_app("production")).get(rota).status_code == 404

    def test_producao_nao_registra_as_rotas_de_documentacao(self):
        caminhos = {getattr(r, "path", "") for r in _app("production").routes}
        assert not caminhos & set(ROTAS_DE_DOCUMENTACAO)

    def test_producao_continua_servindo_a_api_e_o_esquema_programatico(self):
        app = _app("production")
        assert TestClient(app).get("/api/v1/health").status_code == 200
        # as ferramentas do projeto (contrato, openapi-v1.json) usam ``app.openapi()``
        assert "/api/v1/health" in app.openapi()["paths"]

    def test_rota_de_prontidao_nao_entra_no_contrato_openapi(self):
        assert "/api/v1/health/ready" not in _app("test").openapi()["paths"]


class TestProntidao:
    def test_banco_disponivel_deixa_a_api_pronta(self, settings: Settings, relogio: RelogioFixo):
        client = TestClient(create_app(settings, relogio, sonda_do_banco=_SondaSaudavel()))
        r = client.get("/api/v1/health/ready")
        assert r.status_code == 200
        assert r.json()["status"] == "ready"
        assert r.json()["verificacoes"] == {"banco": "ok"}
        assert r.json()["agora"] == "2026-11-13T12:00:00Z"

    def test_banco_indisponivel_responde_503_sem_vazar_detalhes(self, settings, relogio):
        client = TestClient(create_app(settings, relogio, sonda_do_banco=_SondaQuebrada()))
        r = client.get("/api/v1/health/ready")
        assert r.status_code == 503
        corpo = r.json()
        assert corpo["status"] == "unavailable"
        assert corpo["verificacoes"] == {"banco": "indisponivel"}
        assert set(corpo) == {"status", "servico", "versao", "agora", "verificacoes"}
        for sensivel in (SEGREDO, "usuario_x", "127.0.0.1", "postgresql", "connection"):
            assert sensivel not in r.text

    def test_sem_banco_configurado_a_api_nao_esta_pronta(self, client: TestClient):
        r = client.get("/api/v1/health/ready")
        assert r.status_code == 503
        assert r.json()["verificacoes"] == {"banco": "nao_configurado"}

    def test_liveness_responde_mesmo_com_o_banco_fora_do_ar(self, settings, relogio):
        client = TestClient(create_app(settings, relogio, sonda_do_banco=_SondaQuebrada()))
        assert client.get("/api/v1/health/ready").status_code == 503
        vivo = client.get("/api/v1/health")
        assert vivo.status_code == 200
        assert vivo.json()["status"] == "ok"

    def test_sonda_real_contra_servidor_inalcancavel_falha_sem_vazar(self, settings, relogio):
        """Conexão recusada de verdade (porta 1): readiness 503 e nenhuma credencial na resposta."""
        sonda = SondaPostgres.para_url(URL_INALCANCAVEL)
        try:
            client = TestClient(create_app(settings, relogio, sonda_do_banco=sonda))
            r = client.get("/api/v1/health/ready")
        finally:
            sonda.encerrar()
        assert r.status_code == 503
        assert SEGREDO not in r.text and "usuario_x" not in r.text

    def test_servidor_que_aceita_e_nao_responde_e_cortado_pelo_timeout_de_conexao(
        self, settings, relogio
    ):
        """Timeout real, sem mock: um soquete que aceita a conexão TCP e nunca fala PostgreSQL."""
        with _servidor_mudo() as porta:
            url = f"postgresql+psycopg://usuario_x:{SEGREDO}@127.0.0.1:{porta}/banco_x"
            sonda = SondaPostgres.para_url(url, tempo_para_conectar_s=1)
            try:
                client = TestClient(create_app(settings, relogio, sonda_do_banco=sonda))
                inicio = time.monotonic()
                r = client.get("/api/v1/health/ready")
                duracao = time.monotonic() - inicio
            finally:
                sonda.encerrar()
        assert r.status_code == 503
        assert r.json()["verificacoes"] == {"banco": "indisponivel"}
        assert 0.8 <= duracao < 4, f"o corte deveria ocorrer perto de 1 s, levou {duracao:.1f}s"
        assert SEGREDO not in r.text

    def test_subida_com_database_url_inalcancavel_nao_derruba_o_liveness(self, relogio):
        settings = Settings(_env_file=None, env="test", database_url=URL_INALCANCAVEL)
        with TestClient(create_app(settings, relogio)) as client:  # executa o lifespan
            assert client.get("/api/v1/health").status_code == 200
            r = client.get("/api/v1/health/ready")
        assert r.status_code == 503
        assert SEGREDO not in r.text
