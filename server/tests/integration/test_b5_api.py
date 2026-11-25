"""B5 · API ponta a ponta: HTTP → caso de uso → PostgreSQL migrado (sem mocks de banco).

Os dois clientes cobrem os dois caminhos de configuração: fábrica injetada (a maioria) e
``DATABASE_URL`` lida pelo ciclo de vida da aplicação (``with TestClient``).
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from tests.integration.apoio_b4 import consultar
from tests.integration.apoio_b5 import (
    LOGINS,
    SEGREDO,
    SENHAS_DE_TESTE,
    app_com_acesso,
    contar,
    credenciar,
    entrar,
    preparar,
    relogio,
)
from tests.unit.domain.fabrica import uid

BASE = "/api/v1/operations"
V_COMUM, V_FRIA = str(uid(11)), str(uid(12))


@pytest.fixture
def relogio_fixo():
    return relogio()


@pytest.fixture
def terminal(fabrica, relogio_fixo):
    t = preparar(fabrica)
    credenciar(fabrica, t, relogio_fixo)
    return t


@pytest.fixture
def http(fabrica, terminal, relogio_fixo) -> TestClient:
    """Cliente já autenticado como a recepção; as demais funções passam ``headers=`` próprios."""
    cliente = TestClient(app_com_acesso(fabrica, relogio_fixo))
    cliente.headers.update(entrar(cliente, LOGINS["recepcao"]))
    return cliente


@pytest.fixture
def inspetor(http) -> dict[str, str]:
    return entrar(http, LOGINS["inspetor"])


def _chegada(terminal, **sobrescritas):
    corpo = {
        "placa": "abc1d23",
        "transportadora": "Rota Sul",
        "motorista": {"nome": "João Silva", "documento": "123.456.789-00"},
        "descricao_carga": "Soja a granel",
        "caracteristicas": ["comum"],
        "tipo": "descarga",
        "documentacao_regular": True,
        "exige_inspecao": False,
    }
    corpo.update(sobrescritas)
    return corpo


class TestJornadaCompleta:
    def test_chegada_documentacao_inspecao_e_entrada(self, http, terminal, engine, inspetor):
        r = http.post(
            BASE, json=_chegada(terminal, documentacao_regular=False, exige_inspecao=True)
        )
        assert r.status_code == 201, r.text
        op = r.json()
        assert op["estado"] == "AGUARDANDO_DOCUMENTACAO"
        assert op["caminhao"]["placa"] == "ABC1D23"
        assert op["caminhao_ja_cadastrado"] is False
        assert op["vaga"] is None
        op_id = op["id"]

        r = http.post(f"{BASE}/{op_id}/documentation", json={"regular": True})
        assert r.status_code == 200, r.text
        estado_depois_da_documentacao = r.json()["estado"]

        if estado_depois_da_documentacao == "AGUARDANDO_INSPECAO":
            r = http.post(
                f"{BASE}/{op_id}/inspections",
                json={"resultado": "Sem avarias", "aprovado": True},
                headers=inspetor,
            )
            assert r.status_code == 200, r.text
            assert len(r.json()["inspecoes"]) == 1
        assert r.json()["estado"] == "AGUARDANDO_ENTRADA"
        assert "yard-entry" in r.json()["acoes_permitidas"]

        r = http.post(f"{BASE}/{op_id}/yard-entry", json={"vaga_id": V_COMUM})
        assert r.status_code == 200, r.text
        corpo = r.json()
        assert corpo["estado"] == "NO_PATIO"
        assert corpo["vaga"]["codigo"] == "V-01"
        assert corpo["vaga"]["id"] == V_COMUM

        lido = http.get(f"{BASE}/{op_id}")
        assert lido.status_code == 200
        assert lido.json() == corpo  # a consulta devolve exatamente o que foi confirmado
        assert [e["tipo"] for e in corpo["historico"]][0] == "CHEGADA"
        assert consultar(engine, "SELECT estado::text FROM operacao") == [("NO_PATIO",)]

    def test_caminhao_conhecido_e_indicado_na_resposta(self, http, terminal):
        primeira = http.post(BASE, json=_chegada(terminal)).json()
        assert primeira["caminhao_ja_cadastrado"] is False
        # Mesma placa enquanto a operação está ativa: recusada (nada de segunda operação ativa).
        r = http.post(BASE, json=_chegada(terminal, placa=" ABC1D23 "))
        assert r.status_code == 409
        assert r.json()["codigo"] == "REGRA_VIOLADA"
        assert "já possui uma operação ativa" in r.json()["detail"]

    def test_documentacao_irregular_abre_ocorrencia_na_resposta(self, http, terminal):
        op = http.post(BASE, json=_chegada(terminal, documentacao_regular=False)).json()
        r = http.post(
            f"{BASE}/{op['id']}/documentation",
            json={"regular": False},
        )
        assert r.status_code == 200
        assert r.json()["estado"] == "AGUARDANDO_DOCUMENTACAO"
        assert [o["tipo"] for o in r.json()["ocorrencias"]] == ["DOCUMENTACAO_IRREGULAR"]


class TestErros:
    def test_corpo_invalido_e_422_e_nada_e_gravado(self, http, terminal, engine):
        for corpo in (
            _chegada(terminal, placa=""),
            _chegada(terminal, caracteristicas=[]),
            _chegada(terminal, caracteristicas=["inexistente"]),
            _chegada(terminal, tipo="viagem"),
            _chegada(terminal, responsavel_id=str(uuid4())),  # o responsável vem do token
        ):
            assert http.post(BASE, json=corpo).status_code == 422, corpo
        assert contar(engine, "operacao") == 0

    def test_campos_obrigatorios_sem_padrao(self, http, terminal):
        corpo = _chegada(terminal)
        del corpo["documentacao_regular"]
        assert http.post(BASE, json=corpo).status_code == 422
        corpo = _chegada(terminal)
        del corpo["exige_inspecao"]
        assert http.post(BASE, json=corpo).status_code == 422

    def test_campo_desconhecido_e_recusado_chegada_em_nao_e_aceita(self, http, terminal):
        r = http.post(BASE, json=_chegada(terminal, chegada_em="2020-01-01T00:00:00Z"))
        assert r.status_code == 422  # quem decide a hora é o relógio do servidor

    def test_dado_em_branco_do_dominio_e_422(self, http, terminal):
        r = http.post(BASE, json=_chegada(terminal, transportadora="   "))
        assert r.status_code == 422
        assert r.json()["codigo"] == "DADO_INVALIDO"

    def test_responsavel_no_corpo_e_recusado(self, http, terminal):
        """O responsável é quem está autenticado: o corpo não o aceita (nem para ser ignorado)."""
        r = http.post(BASE, json=_chegada(terminal, responsavel_id=str(terminal.recepcao.id)))
        assert r.status_code == 422

    def test_operacao_inexistente_e_404_em_todas_as_rotas(self, http, terminal, inspetor):
        falso = str(uuid4())
        assert http.get(f"{BASE}/{falso}").status_code == 404
        assert (
            http.post(
                f"{BASE}/{falso}/documentation",
                json={"regular": True},
            ).status_code
            == 404
        )
        assert (
            http.post(
                f"{BASE}/{falso}/inspections",
                json={"resultado": "ok", "aprovado": True},
                headers=inspetor,
            ).status_code
            == 404
        )
        assert (
            http.post(
                f"{BASE}/{falso}/yard-entry",
                json={"vaga_id": V_COMUM},
            ).status_code
            == 404
        )
        assert http.get(f"{BASE}/nao-e-uuid").status_code == 422

    def test_etapa_errada_e_409(self, http, terminal, inspetor):
        op = http.post(BASE, json=_chegada(terminal)).json()  # já aguarda a entrada
        r = http.post(
            f"{BASE}/{op['id']}/documentation",
            json={"regular": True},
        )
        assert r.status_code == 409
        r = http.post(
            f"{BASE}/{op['id']}/inspections",
            json={"resultado": "ok", "aprovado": True},
            headers=inspetor,
        )
        assert r.status_code == 409

    def test_vaga_inadequada_e_409_e_a_operacao_continua_aguardando(self, http, terminal):
        op = http.post(BASE, json=_chegada(terminal, caracteristicas=["refrigerada"])).json()
        r = http.post(
            f"{BASE}/{op['id']}/yard-entry",
            json={"vaga_id": V_COMUM},
        )
        assert r.status_code == 409
        assert "inadequada" in r.json()["detail"]
        assert http.get(f"{BASE}/{op['id']}").json()["estado"] == "AGUARDANDO_ENTRADA"
        # ... e a vaga fria serve.
        r = http.post(
            f"{BASE}/{op['id']}/yard-entry",
            json={"vaga_id": V_FRIA},
        )
        assert r.status_code == 200 and r.json()["vaga"]["area_refrigerada"] is True

    def test_vaga_inexistente_e_404(self, http, terminal):
        op = http.post(BASE, json=_chegada(terminal)).json()
        r = http.post(
            f"{BASE}/{op['id']}/yard-entry",
            json={"vaga_id": str(uuid4())},
        )
        assert r.status_code == 404

    def test_resposta_de_erro_nao_vaza_sql_nem_nomes_de_tabela(self, http, terminal):
        http.post(BASE, json=_chegada(terminal))
        r = http.post(BASE, json=_chegada(terminal))
        texto = r.text.lower()
        for proibido in ("uq_", "psycopg", "sqlalchemy", "select ", "insert ", "traceback"):
            assert proibido not in texto


class TestCicloDeVidaComDatabaseUrl:
    """A aplicação abre o próprio engine a partir de ``DATABASE_URL`` (sem fábrica injetada)."""

    def test_app_usa_o_banco_configurado_e_descarta_o_engine_ao_parar(
        self, engine, fabrica, terminal
    ):
        url = engine.url.render_as_string(hide_password=False)
        app = create_app(
            settings=Settings(
                _env_file=None, env="test", database_url=url, auth_secret_key=SEGREDO
            ),
            relogio=relogio(),
            servico_de_senha=SENHAS_DE_TESTE,
        )
        assert app.state.fabrica_de_uow is None  # nada aberto antes de subir

        with TestClient(app) as cliente:
            assert app.state.fabrica_de_uow is not None
            cliente.headers.update(entrar(cliente, LOGINS["recepcao"]))
            r = cliente.post(BASE, json=_chegada(terminal))
            assert r.status_code == 201, r.text
            op_id = r.json()["id"]
            assert cliente.get(f"{BASE}/{op_id}").json()["estado"] == "AGUARDANDO_ENTRADA"

        assert app.state.fabrica_de_uow is None  # engine descartado ao parar
        assert consultar(engine, "SELECT id::text FROM operacao") == [(op_id,)]


def test_openapi_lista_as_rotas_da_b5(http):
    caminhos = http.get("/api/v1/openapi.json").json()["paths"]
    assert set(caminhos) >= {
        "/api/v1/operations",
        "/api/v1/operations/{operacao_id}",
        "/api/v1/operations/{operacao_id}/documentation",
        "/api/v1/operations/{operacao_id}/inspections",
        "/api/v1/operations/{operacao_id}/yard-entry",
    }
