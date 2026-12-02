"""B6 · execução da operação pela API, ponta a ponta sobre PostgreSQL (sem mocks de banco).

Cobre a jornada completa até a liberação, o AGUARDANDO_LIBERACAO (operação ainda ativa, mas sem
recurso nenhum preso), interrupção/retomada/cancelamento, permissões por função e a disputa
concorrente por um recurso único.
"""

from __future__ import annotations

import threading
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
def h(http) -> dict[str, dict[str, str]]:
    return {papel: entrar(http, login) for papel, login in LOGINS.items()}


def _no_patio(http, h, **sobrescritas) -> dict:
    """Chegada -> entrada no pátio (vaga comum). Devolve a operação."""
    op = http.post(BASE, json=CHEGADA | sobrescritas, headers=h["recepcao"]).json()
    r = http.post(f"{BASE}/{op['id']}/yard-entry", json={"vaga_id": V_COMUM}, headers=h["recepcao"])
    assert r.status_code == 200, r.text
    return r.json()


def _em_operacao(http, h) -> dict:
    op = _no_patio(http, h)
    r = http.post(f"{BASE}/{op['id']}/start", headers=h["operador"])
    assert r.status_code == 200 and r.json()["iniciada"] is True, r.text
    return r.json()


def _ocupados(engine) -> dict[str, int]:
    return {
        t: consultar(
            engine,
            f"SELECT count(*) FROM alocacao WHERE liberada_em IS NULL AND {t}_id IS NOT NULL",
        )[0][0]
        for t in ("vaga", "doca", "equipamento")
    }


class TestJornadaAteALiberacao:
    def test_do_patio_a_liberacao_e_os_recursos_voltam_ao_terminar_a_execucao(
        self, http, h, engine
    ):
        op = _no_patio(http, h)
        assert op["estado"] == "NO_PATIO" and op["vaga"]["codigo"] == "V-01"
        assert op["doca"] is None and op["equipamento"] is None

        previa = http.get(f"{BASE}/{op['id']}/allocation-preview", headers=h["operador"]).json()
        assert previa["completa"] is True and previa["doca"]["codigo"] == "D-01"
        assert _ocupados(engine) == {"vaga": 1, "doca": 0, "equipamento": 0}  # prévia não reserva

        r = http.post(f"{BASE}/{op['id']}/start", headers=h["operador"])
        corpo = r.json()
        assert corpo["estado"] == "EM_OPERACAO" and corpo["iniciada"] and not corpo["retomada"]
        assert corpo["vaga"] and corpo["doca"] and corpo["equipamento"]
        assert _ocupados(engine) == {"vaga": 1, "doca": 1, "equipamento": 1}
        assert "finish" in corpo["acoes_permitidas"] and "release" not in corpo["acoes_permitidas"]

        r = http.post(f"{BASE}/{op['id']}/finish", headers=h["operador"])
        assert r.status_code == 200, r.text
        fim = r.json()
        # AGUARDANDO_LIBERACAO: o caminhão ainda está no terminal, mas nenhum recurso fica preso.
        assert fim["estado"] == "AGUARDANDO_LIBERACAO"
        assert fim["vaga"] is None and fim["doca"] is None and fim["equipamento"] is None
        assert fim["acoes_permitidas"] == ["release"]
        assert _ocupados(engine) == {"vaga": 0, "doca": 0, "equipamento": 0}
        assert consultar(engine, "SELECT estado <> 'FINALIZADO' FROM operacao") == [(True,)]

        # Ainda ativa: o mesmo caminhão não abre outra operação até ser liberado.
        r = http.post(BASE, json=CHEGADA, headers=h["recepcao"])
        assert r.status_code == 409 and "já possui uma operação ativa" in r.json()["detail"]
        # ... e a vaga que ele ocupou já serve a outro caminhão.
        outro = http.post(
            BASE,
            json=CHEGADA | {"placa": "XYZ9K88", "motorista": {"nome": "Ana", "documento": "999"}},
            headers=h["recepcao"],
        ).json()
        r = http.post(
            f"{BASE}/{outro['id']}/yard-entry", json={"vaga_id": V_COMUM}, headers=h["recepcao"]
        )
        assert r.status_code == 200

        r = http.post(f"{BASE}/{op['id']}/release", headers=h["recepcao"])
        assert r.status_code == 200 and r.json()["estado"] == "FINALIZADO"
        assert r.json()["finalizada_em"] is not None
        assert consultar(
            engine, "SELECT estado <> 'FINALIZADO' FROM operacao WHERE id = :i", i=op["id"]
        ) == [(False,)]
        # Liberado: a placa pode chegar de novo.
        assert http.post(BASE, json=CHEGADA, headers=h["recepcao"]).status_code == 201
        tipos = [
            e["tipo"]
            for e in http.get(f"{BASE}/{op['id']}", headers=h["recepcao"]).json()["historico"]
        ]
        assert tipos[0] == "CHEGADA" and "OPERACAO_FINALIZADA" in tipos

    def test_liberar_so_depois_de_finalizar(self, http, h):
        op = _em_operacao(http, h)
        r = http.post(f"{BASE}/{op['id']}/release", headers=h["recepcao"])
        assert r.status_code == 409

    def test_finalizar_so_em_operacao(self, http, h):
        op = _no_patio(http, h)
        assert http.post(f"{BASE}/{op['id']}/finish", headers=h["operador"]).status_code == 409


class TestInterrupcaoRetomadaECancelamento:
    def test_interromper_libera_doca_e_equipamento_e_mantem_a_vaga(self, http, h, engine):
        op = _em_operacao(http, h)
        r = http.post(
            f"{BASE}/{op['id']}/interrupt",
            json={"descricao": "Chuva forte no cais"},
            headers=h["operador"],
        )
        assert r.status_code == 200, r.text
        corpo = r.json()
        assert corpo["estado"] == "AGUARDANDO_RECURSO"
        assert corpo["vaga"] and corpo["doca"] is None and corpo["equipamento"] is None
        assert [o["tipo"] for o in corpo["ocorrencias"]] == ["ATRASO"]
        # O motivo informado é a descrição da ocorrência (não só do histórico).
        assert [o["descricao"] for o in corpo["ocorrencias"]] == ["Chuva forte no cais"]
        assert _ocupados(engine) == {"vaga": 1, "doca": 0, "equipamento": 0}

    def test_retomar_realoca_e_encerra_a_interrupcao(self, http, h, engine):
        op = _em_operacao(http, h)
        http.post(
            f"{BASE}/{op['id']}/interrupt", json={"descricao": "Pausa"}, headers=h["operador"]
        )
        r = http.post(f"{BASE}/{op['id']}/start", headers=h["operador"])
        assert r.status_code == 200 and r.json()["retomada"] is True
        assert r.json()["estado"] == "EM_OPERACAO" and r.json()["doca"]
        assert consultar(engine, "SELECT desfecho::text FROM interrupcao") == [("RETOMADA",)]

    def test_equipamento_quebrado_vai_para_manutencao_e_a_retomada_usa_outro(self, http, h, engine):
        op = _em_operacao(http, h)
        quebrado = op["equipamento"]["id"]
        r = http.post(
            f"{BASE}/{op['id']}/interrupt",
            json={"descricao": "Hidráulico estourou", "equipamento_quebrado": True},
            headers=h["operador"],
        )
        assert r.status_code == 200
        oc = r.json()["ocorrencias"][0]
        assert oc["tipo"] == "EQUIPAMENTO_QUEBRADO" and oc["recurso_id"] == quebrado
        assert consultar(
            engine, "SELECT em_manutencao FROM equipamento WHERE id = :i", i=quebrado
        ) == [(True,)]
        r = http.post(f"{BASE}/{op['id']}/start", headers=h["operador"])
        assert r.json()["iniciada"] is True
        assert r.json()["equipamento"]["id"] != quebrado

    def test_cancelar_em_andamento_exige_interromper_antes(self, http, h):
        op = _em_operacao(http, h)
        r = http.post(
            f"{BASE}/{op['id']}/cancel", json={"motivo": "Desistência"}, headers=h["recepcao"]
        )
        assert r.status_code == 409 and "interrompa antes" in r.json()["detail"]

    def test_cancelar_depois_de_interromper_libera_tudo_e_vai_a_liberacao(self, http, h, engine):
        op = _em_operacao(http, h)
        http.post(
            f"{BASE}/{op['id']}/interrupt", json={"descricao": "Pausa"}, headers=h["operador"]
        )
        r = http.post(
            f"{BASE}/{op['id']}/cancel", json={"motivo": "Cliente desistiu"}, headers=h["recepcao"]
        )
        assert r.status_code == 200, r.text
        corpo = r.json()
        assert corpo["cancelada"] is True and corpo["motivo_cancelamento"] == "Cliente desistiu"
        assert corpo["estado"] == "AGUARDANDO_LIBERACAO"
        assert corpo["vaga"] is None
        assert _ocupados(engine) == {"vaga": 0, "doca": 0, "equipamento": 0}
        assert consultar(engine, "SELECT desfecho::text FROM interrupcao") == [("CANCELAMENTO",)]
        assert consultar(engine, "SELECT estado <> 'FINALIZADO' FROM operacao") == [
            (True,)
        ]  # ainda ativa
        assert (
            http.post(f"{BASE}/{op['id']}/release", headers=h["recepcao"]).json()["estado"]
            == "FINALIZADO"
        )

    def test_cancelar_exige_motivo(self, http, h):
        op = _no_patio(http, h)
        assert (
            http.post(
                f"{BASE}/{op['id']}/cancel", json={"motivo": ""}, headers=h["recepcao"]
            ).status_code
            == 422
        )
        assert (
            http.post(
                f"{BASE}/{op['id']}/cancel", json={"motivo": "   "}, headers=h["recepcao"]
            ).status_code
            == 422
        )

    def test_interromper_exige_descricao(self, http, h):
        op = _em_operacao(http, h)
        r = http.post(
            f"{BASE}/{op['id']}/interrupt", json={"descricao": "   "}, headers=h["operador"]
        )
        assert r.status_code == 422


class TestAguardandoRecurso:
    def test_sem_doca_compativel_aguarda_sem_reservar_nada(self, http, h, engine):
        # carga refrigerada: a única doca fria só aceita descarga; operação de CARGA não a usa.
        op = http.post(
            BASE,
            json=CHEGADA | {"caracteristicas": ["refrigerada"], "tipo": "carga"},
            headers=h["recepcao"],
        ).json()
        http.post(f"{BASE}/{op['id']}/yard-entry", json={"vaga_id": V_FRIA}, headers=h["recepcao"])
        r = http.post(f"{BASE}/{op['id']}/start", headers=h["operador"])
        assert r.status_code == 200, r.text
        corpo = r.json()
        assert corpo["iniciada"] is False and "doca" in corpo["faltando"]
        assert corpo["estado"] == "AGUARDANDO_RECURSO"
        assert corpo["doca"] is None and corpo["equipamento"] is None
        assert corpo["vaga"] is not None  # a vaga da entrada continua com ele
        assert _ocupados(engine) == {"vaga": 1, "doca": 0, "equipamento": 0}

    def test_operador_sem_habilitacao_para_o_tipo_nao_inicia(self, http, h, engine):
        op = _no_patio(http, h)  # descarga; Olga só é habilitada para carga
        r = http.post(f"{BASE}/{op['id']}/start", headers=h["operador_so_carga"])
        assert r.status_code == 409, r.text
        assert consultar(engine, "SELECT estado::text FROM operacao") == [("NO_PATIO",)]
        assert _ocupados(engine) == {"vaga": 1, "doca": 0, "equipamento": 0}

    def test_iniciar_antes_de_estar_no_patio_e_409(self, http, h):
        op = http.post(BASE, json=CHEGADA, headers=h["recepcao"]).json()  # AGUARDANDO_ENTRADA
        assert http.post(f"{BASE}/{op['id']}/start", headers=h["operador"]).status_code == 409


class TestPermissoes:
    def test_matriz_na_execucao(self, http, h):
        op = _no_patio(http, h)
        i = f"{BASE}/{op['id']}"
        # recepção/inspetor não iniciam; operador não cancela nem libera.
        for papel in ("recepcao", "inspetor"):
            assert http.post(f"{i}/start", headers=h[papel]).status_code == 403
        assert (
            http.post(f"{i}/cancel", json={"motivo": "x"}, headers=h["operador"]).status_code == 403
        )
        assert http.post(f"{i}/release", headers=h["operador"]).status_code == 403
        assert http.get(f"{i}/allocation-preview", headers=h["recepcao"]).status_code == 403
        # RF03: iniciar é só do OPERADOR. Supervisão e administração são recusadas pela matriz
        # (403, falta de permissão), não por conflito de regra (409); nada muda na operação.
        for papel in ("supervisor", "administrador"):
            r = http.post(f"{i}/start", headers=h[papel])
            assert r.status_code == 403 and r.json()["codigo"] == "PERMISSAO_NEGADA", papel
            assert http.get(f"{i}/allocation-preview", headers=h[papel]).status_code == 403
        assert http.get(f"{i}", headers=h["supervisor"]).json()["estado"] == "NO_PATIO"
        # o operador inicia; supervisão e administração encerram e liberam.
        assert http.post(f"{i}/start", headers=h["operador"]).status_code == 200
        assert http.post(f"{i}/finish", headers=h["administrador"]).status_code == 200
        assert http.post(f"{i}/release", headers=h["supervisor"]).status_code == 200

    def test_sem_token_e_401(self, http):
        for metodo, url in (
            ("post", f"{BASE}/{uuid4()}/start"),
            ("post", f"{BASE}/{uuid4()}/finish"),
            ("post", f"{BASE}/{uuid4()}/release"),
            ("get", f"{BASE}/{uuid4()}/allocation-preview"),
        ):
            assert getattr(http, metodo)(url).status_code == 401

    def test_operacao_inexistente_e_404(self, http, h):
        assert http.post(f"{BASE}/{uuid4()}/start", headers=h["operador"]).status_code == 404

    def test_responsavel_do_evento_e_quem_esta_autenticado(self, http, h, terminal, engine):
        op = _no_patio(http, h)
        http.post(f"{BASE}/{op['id']}/start", headers=h["operador"])
        quem = consultar(
            engine,
            "SELECT responsavel_id::text FROM historico_evento "
            "WHERE tipo::text = 'OPERACAO_INICIADA'",
        )
        assert quem == [(str(terminal.operador.id),)]


class TestConcorrencia:
    def test_tres_operacoes_iniciando_juntas_nunca_dividem_doca_nem_equipamento(
        self, fabrica, relogio_fixo, terminal, http, h, engine
    ):
        """Três cargas disputam as docas de carga e os dois equipamentos ao mesmo tempo. A trava
        dos recursos serializa: cada recurso vai para no máximo uma operação e quem não consegue
        o conjunto completo fica AGUARDANDO_RECURSO sem reservar nada."""
        ids = []
        vagas = (V_COMUM, V_FRIA, str(uid(13)))
        for n, vaga in enumerate(vagas):
            op = http.post(
                BASE,
                json=CHEGADA
                | {
                    "placa": f"AAA{n}B11",
                    "motorista": {"nome": "M", "documento": f"d{n}"},
                    "tipo": "carga",
                },
                headers=h["recepcao"],
            ).json()
            r = http.post(
                f"{BASE}/{op['id']}/yard-entry", json={"vaga_id": vaga}, headers=h["recepcao"]
            )
            assert r.status_code == 200, r.text
            ids.append(op["id"])
        barreira = threading.Barrier(3)
        resultados: list[dict] = []

        def iniciar(operacao_id: str):
            cliente = TestClient(app_com_acesso(fabrica, relogio_fixo))
            cab = entrar(cliente, LOGINS["operador"])
            barreira.wait()
            resultados.append(cliente.post(f"{BASE}/{operacao_id}/start", headers=cab).json())

        fios = [threading.Thread(target=iniciar, args=(i,)) for i in ids]
        [f.start() for f in fios]
        [f.join(60) for f in fios]
        assert len(resultados) == 3 and all("iniciada" in r for r in resultados), resultados
        iniciadas = [r for r in resultados if r["iniciada"]]
        aguardando = [r for r in resultados if not r["iniciada"]]
        assert 1 <= len(iniciadas) <= 2 and aguardando  # recurso é finito: alguém espera
        for r in aguardando:
            assert r["estado"] == "AGUARDANDO_RECURSO" and r["doca"] is None
            assert r["equipamento"] is None and r["faltando"]
        for coluna in ("doca_id", "equipamento_id", "vaga_id"):
            usados = consultar(
                engine,
                f"SELECT {coluna}::text FROM alocacao WHERE liberada_em IS NULL "
                f"AND {coluna} IS NOT NULL",
            )
            assert len(usados) == len(set(usados))  # nenhum recurso em duas operações
        assert _ocupados(engine)["doca"] == len(iniciadas)
        assert _ocupados(engine)["equipamento"] == len(iniciadas)
