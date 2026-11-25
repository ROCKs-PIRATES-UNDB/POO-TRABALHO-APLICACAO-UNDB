"""B7 e B8 · ocorrências, manutenção, interdição, fila, painel e relatório (HTTP -> PostgreSQL)."""

from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from tests.integration.apoio_b4 import consultar
from tests.integration.apoio_b5 import (
    LOGINS,
    app_com_acesso,
    credenciar,
    entrar,
    preparar,
    relogio,
)
from tests.unit.domain.fabrica import uid

BASE = "/api/v1/operations"
V_COMUM, V_FRIA = str(uid(11)), str(uid(12))
AREA_COMUM, AREA_FRIA = str(uid(1)), str(uid(2))
DOCA_COMUM, EQUIP_1 = str(uid(21)), str(uid(31))
CHEGADA = {
    "placa": "ABC1D23",
    "transportadora": "Rota Sul",
    "motorista": {"nome": "João Silva", "documento": "123.456.789-00"},
    "descricao_carga": "Soja a granel",
    "caracteristicas": ["comum"],
    "tipo": "descarga",
    "documentacao_regular": True,
    "exige_inspecao": False,
}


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
    return TestClient(app_com_acesso(fabrica, relogio_fixo))


@pytest.fixture
def h(http):
    return {papel: entrar(http, login) for papel, login in LOGINS.items()}


def _chegar(http, h, n: int = 0, **extra) -> dict:
    corpo = CHEGADA | {
        "placa": f"AAA{n}B1{n}",
        "motorista": {"nome": f"M{n}", "documento": f"doc{n}"},
    }
    r = http.post(BASE, json=corpo | extra, headers=h["recepcao"])
    assert r.status_code == 201, r.text
    return r.json()


def _no_patio(http, h, n=0, vaga=V_COMUM, **extra) -> dict:
    op = _chegar(http, h, n, **extra)
    r = http.post(f"{BASE}/{op['id']}/yard-entry", json={"vaga_id": vaga}, headers=h["recepcao"])
    assert r.status_code == 200, r.text
    return r.json()


class TestOcorrencias:
    def test_qualquer_funcao_registra_e_o_estado_nao_muda(self, http, h, engine):
        op = _no_patio(http, h)
        for papel in ("recepcao", "inspetor", "operador", "supervisor", "administrador"):
            r = http.post(
                f"{BASE}/{op['id']}/occurrences",
                json={"tipo": "CARGA_DIVERGENTE", "descricao": f"Visto por {papel}"},
                headers=h[papel],
            )
            assert r.status_code == 201, (papel, r.text)
        corpo = http.get(f"{BASE}/{op['id']}", headers=h["recepcao"]).json()
        assert corpo["estado"] == "NO_PATIO"
        assert len(corpo["ocorrencias"]) == 5
        assert {o["estado"] for o in corpo["ocorrencias"]} == {"ABERTA"}
        assert consultar(engine, "SELECT count(*) FROM alocacao WHERE liberada_em IS NULL") == [
            (1,)
        ]  # só a vaga: nada mexeu em recurso

    def test_caminhao_com_problema_e_so_registro_d3o(self, http, h):
        op = _chegar(http, h)
        r = http.post(
            f"{BASE}/{op['id']}/occurrences",
            json={"tipo": "CAMINHAO_COM_PROBLEMA", "descricao": "Pneu careca"},
            headers=h["recepcao"],
        )
        assert r.status_code == 201
        assert r.json()["estado"] == "AGUARDANDO_ENTRADA"
        assert r.json()["acoes_permitidas"] == op["acoes_permitidas"]  # nada bloqueado

    def test_responsavel_e_quem_esta_autenticado(self, http, h, terminal):
        op = _chegar(http, h)
        r = http.post(
            f"{BASE}/{op['id']}/occurrences",
            json={"tipo": "ATRASO", "descricao": "Fila no portão"},
            headers=h["inspetor"],
        )
        assert r.json()["ocorrencias"][-1]["responsavel_id"] == str(terminal.inspetor.id)
        assert (
            http.post(
                f"{BASE}/{op['id']}/occurrences",
                json={"tipo": "ATRASO", "descricao": "x", "responsavel_id": str(uuid4())},
                headers=h["inspetor"],
            ).status_code
            == 422
        )

    def test_resolver_so_supervisao_e_administracao(self, http, h, engine):
        op = _chegar(http, h)
        oc = http.post(
            f"{BASE}/{op['id']}/occurrences",
            json={"tipo": "ACIDENTE", "descricao": "Avaria na cancela", "severidade": "alta"},
            headers=h["recepcao"],
        ).json()["ocorrencias"][-1]
        url = f"{BASE}/{op['id']}/occurrences/{oc['id']}/resolve"
        for papel in ("recepcao", "inspetor", "operador"):
            assert http.post(url, headers=h[papel]).status_code == 403
        r = http.post(url, headers=h["supervisor"])
        assert r.status_code == 200, r.text
        resolvida = next(o for o in r.json()["ocorrencias"] if o["id"] == oc["id"])
        assert resolvida["estado"] == "RESOLVIDA" and resolvida["resolvida_em"]
        # resolver de novo é recusado (não se resolve duas vezes)
        assert http.post(url, headers=h["administrador"]).status_code == 409
        assert http.post(
            f"{BASE}/{op['id']}/occurrences/{uuid4()}/resolve", headers=h["supervisor"]
        ).status_code in (404, 409)

    def test_dados_invalidos_e_recurso_inexistente(self, http, h):
        op = _chegar(http, h)
        url = f"{BASE}/{op['id']}/occurrences"
        assert (
            http.post(
                url, json={"tipo": "ATRASO", "descricao": "  "}, headers=h["recepcao"]
            ).status_code
            == 422
        )
        assert (
            http.post(
                url, json={"tipo": "NAO_EXISTE", "descricao": "x"}, headers=h["recepcao"]
            ).status_code
            == 422
        )
        r = http.post(
            url,
            json={
                "tipo": "ATRASO",
                "descricao": "x",
                "recurso_tipo": "doca",
                "recurso_id": str(uuid4()),
            },
            headers=h["recepcao"],
        )
        assert r.status_code == 404
        r = http.post(
            url,
            json={"tipo": "ATRASO", "descricao": "x", "recurso_tipo": "doca"},
            headers=h["recepcao"],
        )
        assert r.status_code == 422  # tipo sem identificador

    def test_documentacao_irregular_avulsa_nao_duplica_a_aberta(self, http, h):
        op = _chegar(http, h, documentacao_regular=False)
        http.post(
            f"{BASE}/{op['id']}/documentation", json={"regular": False}, headers=h["recepcao"]
        )
        r = http.post(
            f"{BASE}/{op['id']}/occurrences",
            json={"tipo": "DOCUMENTACAO_IRREGULAR", "descricao": "Outra vez"},
            headers=h["recepcao"],
        )
        assert r.status_code == 409  # D2: no máximo uma irregularidade documental aberta

    def test_operacao_inexistente_e_sem_token(self, http, h):
        assert (
            http.post(
                f"{BASE}/{uuid4()}/occurrences",
                json={"tipo": "ATRASO", "descricao": "x"},
                headers=h["recepcao"],
            ).status_code
            == 404
        )
        assert http.post(f"{BASE}/{uuid4()}/occurrences", json={}).status_code == 401


class TestManutencaoEInterdicao:
    def test_manutencao_de_equipamento_e_doca_so_supervisao_e_administracao(self, http, h):
        for papel in ("recepcao", "inspetor", "operador"):
            r = http.put(
                f"/api/v1/resources/equipment/{EQUIP_1}/maintenance",
                json={"em_manutencao": True},
                headers=h[papel],
            )
            assert r.status_code == 403
        r = http.put(
            f"/api/v1/resources/equipment/{EQUIP_1}/maintenance",
            json={"em_manutencao": True},
            headers=h["supervisor"],
        )
        assert r.status_code == 200, r.text
        eq = next(e for e in r.json()["equipamentos"] if e["id"] == EQUIP_1)
        assert eq["estado"] == "EM_MANUTENCAO"
        r = http.put(
            f"/api/v1/resources/doca/{DOCA_COMUM}/maintenance",
            json={"em_manutencao": True},
            headers=h["administrador"],
        )
        assert r.status_code == 200
        assert (
            next(d for d in r.json()["docas"] if d["id"] == DOCA_COMUM)["estado"] == "EM_MANUTENCAO"
        )

    def test_recurso_em_manutencao_nao_e_alocado(self, http, h):
        op = _no_patio(http, h)
        # as duas docas que servem a descarga comum ficam em manutenção; sobra a perigosa
        for doca in (DOCA_COMUM, str(uid(22))):
            http.put(
                f"/api/v1/resources/doca/{doca}/maintenance",
                json={"em_manutencao": True},
                headers=h["supervisor"],
            )
        previa = http.get(f"{BASE}/{op['id']}/allocation-preview", headers=h["operador"]).json()
        assert previa["doca"] is None or previa["doca"]["id"] not in (DOCA_COMUM, str(uid(22)))

    def test_recurso_ocupado_nao_entra_em_manutencao(self, http, h):
        _no_patio(http, h)  # ocupa V-01
        r = http.put(
            f"/api/v1/resources/vaga/{V_COMUM}/maintenance",
            json={"em_manutencao": True},
            headers=h["supervisor"],
        )
        assert r.status_code == 409 and "ocupado" in r.json()["detail"].lower()

    def test_manutencao_de_recurso_inexistente_e_404_e_tipo_invalido_e_422(self, http, h):
        assert (
            http.put(
                f"/api/v1/resources/doca/{uuid4()}/maintenance",
                json={"em_manutencao": True},
                headers=h["supervisor"],
            ).status_code
            == 404
        )
        assert (
            http.put(
                f"/api/v1/resources/area/{AREA_COMUM}/maintenance",
                json={"em_manutencao": True},
                headers=h["supervisor"],
            ).status_code
            == 422
        )
        assert (
            http.put(
                f"/api/v1/resources/foo/{uuid4()}/maintenance",
                json={"em_manutencao": True},
                headers=h["supervisor"],
            ).status_code
            == 422
        )

    def test_interdicao_com_motivo_bloqueia_a_entrada_e_a_reabertura_libera(self, http, h):
        r = http.put(
            f"/api/v1/areas/{AREA_COMUM}/interdiction",
            json={"interditada": True, "motivo": "  Piso danificado "},
            headers=h["supervisor"],
        )
        assert r.status_code == 200
        assert (
            r.json()["interditada"] is True and r.json()["motivo_interdicao"] == "Piso danificado"
        )
        op = _chegar(http, h)
        r = http.post(
            f"{BASE}/{op['id']}/yard-entry", json={"vaga_id": V_COMUM}, headers=h["recepcao"]
        )
        assert r.status_code == 409
        r = http.put(
            f"/api/v1/areas/{AREA_COMUM}/interdiction",
            json={"interditada": False},
            headers=h["administrador"],
        )
        assert r.json()["interditada"] is False and r.json()["motivo_interdicao"] is None
        assert (
            http.post(
                f"{BASE}/{op['id']}/yard-entry", json={"vaga_id": V_COMUM}, headers=h["recepcao"]
            ).status_code
            == 200
        )

    def test_nao_interdita_area_com_recurso_ocupado_e_so_supervisao_interdita(self, http, h):
        _no_patio(http, h)
        r = http.put(
            f"/api/v1/areas/{AREA_COMUM}/interdiction",
            json={"interditada": True, "motivo": "x"},
            headers=h["supervisor"],
        )
        assert r.status_code == 409 and "Libere os recursos ocupados" in r.json()["detail"]
        assert (
            http.put(
                f"/api/v1/areas/{AREA_FRIA}/interdiction",
                json={"interditada": True, "motivo": "x"},
                headers=h["operador"],
            ).status_code
            == 403
        )
        assert (
            http.put(
                f"/api/v1/areas/{uuid4()}/interdiction",
                json={"interditada": True},
                headers=h["supervisor"],
            ).status_code
            == 404
        )

    def test_a_interdicao_fica_gravada(self, http, h, engine):
        http.put(
            f"/api/v1/areas/{AREA_FRIA}/interdiction",
            json={"interditada": True, "motivo": "Câmara fria em reparo"},
            headers=h["supervisor"],
        )
        assert consultar(
            engine, "SELECT interditada, motivo_interdicao FROM area WHERE id = :i", i=AREA_FRIA
        ) == [(True, "Câmara fria em reparo")]


class TestConsultas:
    def test_lista_de_recursos_mostra_quem_ocupa(self, http, h):
        op = _no_patio(http, h)
        r = http.get("/api/v1/resources", headers=h["inspetor"]).json()
        assert len(r["areas"]) == 3 and len(r["vagas"]) == 3
        ocupada = next(v for v in r["vagas"] if v["id"] == V_COMUM)
        assert ocupada["estado"] == "OCUPADO" and ocupada["operacao_id"] == op["id"]

    def test_listar_operacoes_ativas_e_filtrar_por_estado(self, http, h, relogio_fixo):
        a = _chegar(http, h, 0)
        relogio_fixo.avancar(timedelta(minutes=1))
        b = _no_patio(http, h, 1)
        todas = http.get(BASE, headers=h["recepcao"]).json()
        assert {o["id"] for o in todas} == {a["id"], b["id"]}
        assert todas[0]["placa"] == "AAA0B10"  # chegada mais antiga primeiro
        so_patio = http.get(BASE, params={"estado": "NO_PATIO"}, headers=h["recepcao"]).json()
        assert [o["id"] for o in so_patio] == [b["id"]]
        dois = http.get(
            BASE,
            params=[("estado", "NO_PATIO"), ("estado", "AGUARDANDO_ENTRADA")],
            headers=h["recepcao"],
        ).json()
        assert len(dois) == 2
        assert (
            http.get(BASE, params={"estado": "INVENTADO"}, headers=h["recepcao"]).status_code == 422
        )

    def test_fila_ordena_por_prioridade_e_explica(self, http, h):
        comum = _chegar(http, h, 0)
        prio = _chegar(http, h, 1, caracteristicas=["prioritária"])
        fila = http.get("/api/v1/queue", headers=h["recepcao"]).json()
        assert [i["operacao"]["id"] for i in fila] == [prio["id"], comum["id"]]
        assert [i["posicao"] for i in fila] == [1, 2]
        assert {f["origem"] for f in fila[0]["fatores"]} == {"prioritária", "espera"}
        assert fila[0]["pontuacao"] >= 100

    def test_espera_aumenta_a_pontuacao_com_o_relogio(self, http, h, relogio_fixo):
        _chegar(http, h, 0)
        antes = http.get("/api/v1/queue", headers=h["recepcao"]).json()[0]
        relogio_fixo.avancar(timedelta(minutes=60))
        depois = http.get("/api/v1/queue", headers=h["recepcao"]).json()[0]
        assert depois["espera_minutos"] - antes["espera_minutos"] == pytest.approx(60, abs=0.2)
        assert depois["pontuacao"] > antes["pontuacao"]

    def test_fila_nao_inclui_quem_ja_esta_em_operacao_nem_liberacao(self, http, h):
        op = _no_patio(http, h)
        http.post(f"{BASE}/{op['id']}/start", headers=h["operador"])
        assert http.get("/api/v1/queue", headers=h["recepcao"]).json() == []

    def test_painel_conta_o_que_existe(self, http, h):
        a = _no_patio(http, h, 0)
        _chegar(http, h, 1)
        http.post(f"{BASE}/{a['id']}/start", headers=h["operador"])
        http.post(
            f"{BASE}/{a['id']}/occurrences",
            json={"tipo": "ATRASO", "descricao": "Demora"},
            headers=h["operador"],
        )
        p = http.get("/api/v1/dashboard", headers=h["inspetor"]).json()
        assert p["operacoes_ativas"] == 2
        assert p["operacoes_por_estado"]["EM_OPERACAO"] == 1
        assert p["operacoes_por_estado"]["AGUARDANDO_ENTRADA"] == 1
        assert p["fila_tamanho"] == 1
        assert p["vagas"] == {"total": 3, "por_estado": {"LIVRE": 2, "OCUPADO": 1}}
        assert p["docas"]["por_estado"] == {"LIVRE": 2, "OCUPADO": 1}
        assert p["equipamentos"]["por_estado"] == {"DISPONIVEL": 1, "OCUPADO": 1}
        assert p["ocorrencias_abertas"] == 1 and p["ocorrencias_abertas_por_tipo"] == {"ATRASO": 1}
        assert p["areas_interditadas"] == 0

    def test_painel_vazio(self, http, h):
        p = http.get("/api/v1/dashboard", headers=h["recepcao"]).json()
        assert p["operacoes_ativas"] == 0 and p["fila_tamanho"] == 0
        assert p["maior_espera_na_fila_minutos"] == 0
        assert p["ocorrencias_abertas"] == 0

    def test_relatorio_do_periodo(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        # uma operação completa (operada por 30 min) e uma cancelada
        a = _no_patio(http, h, 0)
        relogio_fixo.avancar(timedelta(minutes=10))
        http.post(f"{BASE}/{a['id']}/start", headers=h["operador"])
        relogio_fixo.avancar(timedelta(minutes=30))
        http.post(f"{BASE}/{a['id']}/finish", headers=h["operador"])
        http.post(f"{BASE}/{a['id']}/release", headers=h["recepcao"])
        b = _no_patio(http, h, 1)
        http.post(f"{BASE}/{b['id']}/cancel", json={"motivo": "Desistiu"}, headers=h["recepcao"])
        http.post(f"{BASE}/{b['id']}/release", headers=h["recepcao"])
        fim = relogio_fixo.agora() + timedelta(minutes=1)
        r = http.get(
            "/api/v1/reports/summary",
            params={"de": inicio.isoformat(), "ate": fim.isoformat()},
            headers=h["supervisor"],
        )
        assert r.status_code == 200, r.text
        rel = r.json()
        assert (rel["finalizadas"], rel["concluidas"], rel["canceladas"]) == (2, 1, 1)
        assert rel["tempo_medio_operado_minutos"] == pytest.approx(30, abs=0.2)
        assert rel["espera_media_ate_inicio_minutos"] == pytest.approx(10, abs=0.2)
        assert rel["interrupcoes"] == 0
        # período sem nada
        vazio = http.get(
            "/api/v1/reports/summary",
            params={
                "de": (inicio - timedelta(days=5)).isoformat(),
                "ate": (inicio - timedelta(days=4)).isoformat(),
            },
            headers=h["supervisor"],
        ).json()
        assert vazio["finalizadas"] == 0 and vazio["tempo_medio_operado_minutos"] is None

    def test_relatorio_valida_o_periodo(self, http, h, relogio_fixo):
        agora = relogio_fixo.agora()
        url = "/api/v1/reports/summary"
        casos = [
            {"de": agora.isoformat(), "ate": agora.isoformat()},
            {"de": (agora + timedelta(days=1)).isoformat(), "ate": agora.isoformat()},
            {"de": (agora - timedelta(days=400)).isoformat(), "ate": agora.isoformat()},
            {"de": "2026-01-01T00:00:00", "ate": "2026-01-02T00:00:00"},  # sem fuso
            {"de": "ontem", "ate": "hoje"},
            {},
        ]
        for params in casos:
            assert http.get(url, params=params, headers=h["supervisor"]).status_code == 422, params

    def test_consultas_exigem_autenticacao(self, http):
        for url in ("/operations", "/queue", "/dashboard", "/resources", "/reports/summary"):
            assert http.get(f"/api/v1{url}").status_code == 401, url
