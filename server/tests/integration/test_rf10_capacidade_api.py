"""RF10 · configuração da capacidade do terminal (HTTP -> PostgreSQL real).

Cobre: consulta, aumento, redução (desativação), valores inválidos, recurso em uso, em manutenção
ou em área interditada, permissões, persistência, histórico preservado e concorrência.
"""

from __future__ import annotations

import threading
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.application.casos_de_uso import AdicionarVagas, ComandoAdicionarVagas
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

CAP = "/api/v1/capacity"
_CHEGADA = {
    "placa": "QWE1R23",
    "transportadora": "Rota Sul",
    "motorista": {"nome": "João", "documento": "123"},
    "descricao_carga": "Soja",
    "caracteristicas": ["comum"],
    "tipo": "descarga",
    "documentacao_regular": True,
    "exige_inspecao": False,
}
AREA_COMUM, AREA_FRIA = str(uid(1)), str(uid(2))
V_COMUM, V_FRIA, V_PERIGOSA = str(uid(11)), str(uid(12)), str(uid(13))
DOCA_FRIA, DOCA_PERIGOSA = str(uid(22)), str(uid(23))
EQUIP_1 = str(uid(31))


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


def _capacidade(http, h) -> dict:
    r = http.get(CAP, headers=h["administrador"])
    assert r.status_code == 200, r.text
    return r.json()


def _contar(engine, tabela: str, onde: str = "true") -> int:
    return consultar(engine, f"SELECT count(*) FROM {tabela} WHERE {onde}")[0][0]


def _ocupar_vaga(http, h, vaga: str = V_COMUM) -> dict:
    corpo = {
        "placa": "ABC1D23",
        "transportadora": "Rota Sul",
        "motorista": {"nome": "João", "documento": "123"},
        "descricao_carga": "Soja",
        "caracteristicas": ["comum"],
        "tipo": "descarga",
        "documentacao_regular": True,
        "exige_inspecao": False,
    }
    op = http.post("/api/v1/operations", json=corpo, headers=h["recepcao"]).json()
    r = http.post(
        f"/api/v1/operations/{op['id']}/yard-entry", json={"vaga_id": vaga}, headers=h["recepcao"]
    )
    assert r.status_code == 200, r.text
    return r.json()


class TestConsulta:
    def test_capacidade_reflete_os_recursos_reais_do_banco(self, http, h, engine):
        c = _capacidade(http, h)
        assert c["vagas"] == {
            "total": 3,
            "livres": 3,
            "ocupados": 0,
            "em_manutencao": 0,
            "interditados": 0,
        }
        assert c["docas"]["total"] == _contar(engine, "doca") == 3
        assert c["outros_equipamentos"]["total"] == _contar(engine, "equipamento") == 2
        assert c["empilhadeiras"]["total"] == 0 and c["guindastes"]["total"] == 0
        assert c["limites"] == {"maximo_por_pedido": 50, "maximo_ativos_por_tipo": 200}

    def test_ocupada_e_em_manutencao_aparecem_na_contagem(self, http, h):
        _ocupar_vaga(http, h)
        r = http.put(
            f"/api/v1/resources/vaga/{V_FRIA}/maintenance",
            json={"em_manutencao": True},
            headers=h["supervisor"],
        )
        assert r.status_code == 200, r.text
        v = _capacidade(http, h)["vagas"]
        assert (v["total"], v["livres"], v["ocupados"], v["em_manutencao"]) == (3, 1, 1, 1)

    def test_area_interditada_tira_os_recursos_dela_dos_livres(self, http, h, engine):
        """Vaga e doca desocupadas em área interditada não podem ser alocadas: a contagem as
        mostra como interditadas, não como livres, e a soma continua fechando com o total."""
        r = http.put(
            f"/api/v1/areas/{AREA_FRIA}/interdiction",
            json={"interditada": True, "motivo": "Vazamento"},
            headers=h["supervisor"],
        )
        assert r.status_code == 200, r.text
        c = _capacidade(http, h)
        # um recurso por área no terminal de teste: só a vaga e a doca da Câmara fria saem
        assert c["vagas"] == {
            "total": 3,
            "livres": 2,
            "ocupados": 0,
            "em_manutencao": 0,
            "interditados": 1,
        }
        assert (c["docas"]["total"], c["docas"]["livres"], c["docas"]["interditados"]) == (3, 2, 1)
        assert c["outros_equipamentos"]["interditados"] == 0
        for grupo in ("vagas", "docas", "empilhadeiras", "guindastes", "outros_equipamentos"):
            g = c[grupo]
            assert (
                g["total"] == g["livres"] + g["ocupados"] + g["em_manutencao"] + g["interditados"]
            )
        # o banco concorda: o total é o de recursos ativos, interditados ou não
        assert c["vagas"]["total"] == _contar(engine, "vaga", "ativo")

        http.put(
            f"/api/v1/areas/{AREA_FRIA}/interdiction",
            json={"interditada": False},
            headers=h["supervisor"],
        )
        assert _capacidade(http, h)["vagas"]["interditados"] == 0
        assert _capacidade(http, h)["vagas"]["livres"] == 3

    def test_exige_autenticacao(self, http):
        assert http.get(CAP).status_code == 401

    def test_listagem_de_recursos_informa_a_categoria_do_equipamento(self, http, h):
        http.post(
            f"{CAP}/equipment",
            json={"categoria": "guindaste", "quantidade": 1},
            headers=h["administrador"],
        )
        equipamentos = http.get("/api/v1/resources", headers=h["administrador"]).json()[
            "equipamentos"
        ]
        assert {e["nome"]: e["categoria"] for e in equipamentos} == {
            "Empilhadeira 1": None,
            "Empilhadeira 2": None,
            "Guindaste 1": "guindaste",
        }


class TestAumentar:
    def test_acrescenta_vagas_persistidas_e_utilizaveis(self, http, h, engine):
        r = http.post(
            f"{CAP}/slots", json={"area_id": AREA_FRIA, "quantidade": 2}, headers=h["administrador"]
        )
        assert r.status_code == 201, r.text
        corpo = r.json()
        assert corpo["afetados"] == ["V-04", "V-05"]
        assert corpo["capacidade"]["vagas"]["total"] == 5
        # persistido na área pedida e visível na leitura de recursos (o que a operação enxerga)
        assert _contar(engine, "vaga", f"area_id = '{AREA_FRIA}' AND ativo") == 3
        vagas = http.get("/api/v1/resources", headers=h["recepcao"]).json()["vagas"]
        assert {v["codigo"] for v in vagas} == {"V-01", "V-02", "V-03", "V-04", "V-05"}
        # e a vaga nova é de fato alocável por uma operação
        nova = next(v for v in vagas if v["codigo"] == "V-04")
        assert nova["estado"] == "LIVRE" and nova["area_refrigerada"] is True

    def test_acrescenta_docas_com_e_sem_tipo(self, http, h):
        r = http.post(
            f"{CAP}/docks",
            json={"area_id": AREA_COMUM, "quantidade": 1, "tipo": "carga"},
            headers=h["administrador"],
        )
        assert r.status_code == 201, r.text
        assert r.json()["afetados"] == ["D-04"]
        r = http.post(
            f"{CAP}/docks",
            json={"area_id": AREA_COMUM, "quantidade": 1},
            headers=h["administrador"],
        )
        docas = http.get("/api/v1/resources", headers=h["administrador"]).json()["docas"]
        por_codigo = {d["codigo"]: d["tipo"] for d in docas}
        assert por_codigo["D-04"] == "carga" and por_codigo["D-05"] is None

    def test_acrescenta_equipamentos_por_categoria(self, http, h, engine):
        r = http.post(
            f"{CAP}/equipment",
            json={
                "categoria": "empilhadeira",
                "quantidade": 2,
                "tipos_compativeis": ["carga"],
                "aceita_carga_fragil": True,
            },
            headers=h["administrador"],
        )
        assert r.status_code == 201, r.text
        assert r.json()["afetados"] == ["Empilhadeira 3", "Empilhadeira 4"]
        assert r.json()["capacidade"]["empilhadeiras"]["total"] == 2
        linhas = consultar(
            engine,
            "SELECT nome, categoria::text, aceita_carga_fragil, tipos_compativeis::text"
            " FROM equipamento WHERE categoria IS NOT NULL ORDER BY nome",
        )
        assert linhas == [
            ("Empilhadeira 3", "EMPILHADEIRA", True, "{CARGA}"),
            ("Empilhadeira 4", "EMPILHADEIRA", True, "{CARGA}"),
        ]

    def test_pedidos_seguidos_nao_repetem_codigo(self, http, h):
        a = http.post(
            f"{CAP}/slots",
            json={"area_id": AREA_COMUM, "quantidade": 2},
            headers=h["administrador"],
        ).json()["afetados"]
        b = http.post(
            f"{CAP}/slots",
            json={"area_id": AREA_COMUM, "quantidade": 2},
            headers=h["administrador"],
        ).json()["afetados"]
        assert a == ["V-04", "V-05"] and b == ["V-06", "V-07"]

    @pytest.mark.parametrize("quantidade", [0, -3, 51, 2.5, "dois", None])
    def test_quantidade_invalida_da_422_e_nao_grava(self, http, h, engine, quantidade):
        r = http.post(
            f"{CAP}/slots",
            json={"area_id": AREA_COMUM, "quantidade": quantidade},
            headers=h["administrador"],
        )
        assert r.status_code == 422, r.text
        assert _contar(engine, "vaga") == 3

    def test_campo_desconhecido_e_categoria_invalida_dao_422(self, http, h):
        base = {"categoria": "guindaste", "quantidade": 1}
        for extra in ({"ativo": False}, {"categoria": "ponte"}, {"responsavel_id": str(uid(46))}):
            r = http.post(f"{CAP}/equipment", json=base | extra, headers=h["administrador"])
            assert r.status_code == 422, (extra, r.text)

    def test_area_inexistente_da_erro_e_nao_grava(self, http, h, engine):
        r = http.post(
            f"{CAP}/slots",
            json={"area_id": str(uid(999)), "quantidade": 1},
            headers=h["administrador"],
        )
        assert r.status_code in (404, 409, 422), r.text
        assert _contar(engine, "vaga") == 3

    def test_limite_de_recursos_ativos(self, http, h, engine):
        for _ in range(3):  # 3 + 150 = 153 vagas
            assert (
                http.post(
                    f"{CAP}/slots",
                    json={"area_id": AREA_COMUM, "quantidade": 50},
                    headers=h["administrador"],
                ).status_code
                == 201
            )
        r = http.post(
            f"{CAP}/slots",
            json={"area_id": AREA_COMUM, "quantidade": 50},
            headers=h["administrador"],
        )
        assert r.status_code == 409, r.text
        assert "comporta até 200" in r.text
        assert _contar(engine, "vaga") == 153


class TestReduzir:
    def _desativar(self, http, h, tipo: str, id_: str, papel: str = "administrador"):
        return http.post(f"{CAP}/{tipo}/{id_}/deactivate", headers=h[papel])

    def test_desativa_recurso_livre_sem_apagar(self, http, h, engine):
        r = self._desativar(http, h, "vaga", V_PERIGOSA)
        assert r.status_code == 200, r.text
        assert r.json()["afetados"] == ["V-03"]
        assert r.json()["capacidade"]["vagas"]["total"] == 2
        # a linha continua no banco, marcada como inativa
        assert consultar(engine, f"SELECT ativo FROM vaga WHERE id = '{V_PERIGOSA}'") == [(False,)]
        codigos = {
            v["codigo"]
            for v in http.get("/api/v1/resources", headers=h["recepcao"]).json()["vagas"]
        }
        assert codigos == {"V-01", "V-02"}

    def test_codigo_desativado_nunca_e_reaproveitado(self, http, h, engine):
        self._desativar(http, h, "vaga", V_PERIGOSA)
        r = http.post(
            f"{CAP}/slots",
            json={"area_id": AREA_COMUM, "quantidade": 1},
            headers=h["administrador"],
        )
        assert r.json()["afetados"] == ["V-04"]
        assert _contar(engine, "vaga", "upper(btrim(codigo)) = 'V-03'") == 1

    def test_desativa_doca_e_equipamento(self, http, h):
        assert self._desativar(http, h, "doca", DOCA_PERIGOSA).status_code == 200
        r = self._desativar(http, h, "equipment", EQUIP_1)
        assert r.status_code == 200, r.text
        c = r.json()["capacidade"]
        assert c["docas"]["total"] == 2 and c["outros_equipamentos"]["total"] == 1

    def test_recurso_ocupado_e_recusado_com_409(self, http, h, engine):
        _ocupar_vaga(http, h)
        r = self._desativar(http, h, "vaga", V_COMUM)
        assert r.status_code == 409, r.text
        assert consultar(engine, f"SELECT ativo FROM vaga WHERE id = '{V_COMUM}'") == [(True,)]

    def test_recurso_em_manutencao_e_recusado_com_409(self, http, h, engine):
        http.put(
            f"/api/v1/resources/vaga/{V_FRIA}/maintenance",
            json={"em_manutencao": True},
            headers=h["supervisor"],
        )
        r = self._desativar(http, h, "vaga", V_FRIA)
        assert r.status_code == 409, r.text
        assert consultar(engine, f"SELECT ativo FROM vaga WHERE id = '{V_FRIA}'") == [(True,)]

    def test_recurso_de_area_interditada_e_recusado_com_409(self, http, h):
        r = http.put(
            f"/api/v1/areas/{AREA_FRIA}/interdiction",
            json={"interditada": True, "motivo": "Vazamento"},
            headers=h["supervisor"],
        )
        assert r.status_code == 200, r.text
        assert self._desativar(http, h, "vaga", V_FRIA).status_code == 409
        assert self._desativar(http, h, "doca", DOCA_FRIA).status_code == 409

    def test_area_nao_se_desativa_e_recurso_inexistente_nao_existe(self, http, h):
        assert self._desativar(http, h, "area", AREA_COMUM).status_code == 422
        assert self._desativar(http, h, "vaga", str(uid(999))).status_code in (404, 409)
        assert self._desativar(http, h, "vaga", "nao-e-uuid").status_code == 422

    def test_desativar_duas_vezes_nao_corrompe(self, http, h):
        assert self._desativar(http, h, "vaga", V_PERIGOSA).status_code == 200
        assert self._desativar(http, h, "vaga", V_PERIGOSA).status_code in (404, 409)

    def test_historico_continua_apontando_para_o_recurso_desativado(self, http, h, engine):
        """Alocação já encerrada cita a vaga; desativá-la não apaga nem altera o histórico."""
        op = http.post("/api/v1/operations", json=_CHEGADA, headers=h["recepcao"]).json()
        with engine.begin() as con:
            con.execute(
                text(
                    "INSERT INTO alocacao (id, operacao_id, vaga_id, alocada_em, liberada_em)"
                    " VALUES (gen_random_uuid(), :o, :v, now() - interval '2 hours',"
                    " now() - interval '1 hour')"
                ),
                {"o": op["id"], "v": V_PERIGOSA},
            )
        antes = {t: _contar(engine, t) for t in ("alocacao", "historico_evento", "operacao")}
        assert self._desativar(http, h, "vaga", V_PERIGOSA).status_code == 200
        assert {t: _contar(engine, t) for t in antes} == antes
        assert _contar(engine, "alocacao", f"vaga_id = '{V_PERIGOSA}'") == 1


class TestPermissoes:
    @pytest.mark.parametrize("papel", ["recepcao", "inspetor", "operador", "supervisor"])
    def test_so_a_administracao_altera(self, http, h, engine, papel):
        chamadas = (
            http.post(
                f"{CAP}/slots", json={"area_id": AREA_COMUM, "quantidade": 1}, headers=h[papel]
            ),
            http.post(
                f"{CAP}/docks", json={"area_id": AREA_COMUM, "quantidade": 1}, headers=h[papel]
            ),
            http.post(
                f"{CAP}/equipment",
                json={"categoria": "guindaste", "quantidade": 1},
                headers=h[papel],
            ),
            http.post(f"{CAP}/vaga/{V_PERIGOSA}/deactivate", headers=h[papel]),
        )
        assert [c.status_code for c in chamadas] == [403, 403, 403, 403]
        assert (
            _contar(engine, "vaga"),
            _contar(engine, "doca"),
            _contar(engine, "equipamento"),
        ) == (3, 3, 2)
        assert _contar(engine, "vaga", "ativo") == 3

    def test_sem_token_da_401_e_a_leitura_continua_aberta_a_autenticados(self, http, h):
        assert (
            http.post(f"{CAP}/slots", json={"area_id": AREA_COMUM, "quantidade": 1}).status_code
            == 401
        )
        assert http.get(CAP, headers=h["recepcao"]).status_code == 200

    def test_permissao_aparece_para_o_frontend(self, http, h):
        sessao = http.get("/api/v1/auth/me", headers=h["administrador"]).json()
        assert {
            "adicionar_vagas",
            "adicionar_docas",
            "adicionar_equipamentos",
            "desativar_recurso",
        } <= set(sessao["permissoes"])
        sup = http.get("/api/v1/auth/me", headers=h["supervisor"]).json()
        assert not {"adicionar_vagas", "desativar_recurso"} & set(sup["permissoes"])


class TestConsistencia:
    def test_seeds_e_dados_existentes_continuam_validos(self, http, h):
        recursos = http.get("/api/v1/resources", headers=h["administrador"]).json()
        assert len(recursos["vagas"]) == 3 and len(recursos["docas"]) == 3

    def test_uso_de_equipamentos_omite_desativado_sem_uso_e_mantem_o_usado(
        self, fabrica, http, h, engine, relogio_fixo
    ):
        agora = relogio_fixo.agora()
        op = http.post("/api/v1/operations", json=_CHEGADA, headers=h["recepcao"]).json()
        with engine.begin() as con:
            con.execute(
                text(
                    "INSERT INTO alocacao"
                    " (id, operacao_id, equipamento_id, alocada_em, liberada_em)"
                    " VALUES (gen_random_uuid(), :o, :e, :de, :ate)"
                ),
                {
                    "o": op["id"],
                    "e": EQUIP_1,
                    "de": agora - timedelta(hours=2),
                    "ate": agora - timedelta(hours=1),
                },
            )
        for equipamento in (EQUIP_1, str(uid(32))):
            r = http.post(f"{CAP}/equipment/{equipamento}/deactivate", headers=h["administrador"])
            assert r.status_code == 200, r.text
        with fabrica() as uow:
            uso = uow.recursos.uso_de_equipamentos(
                agora - timedelta(days=1), agora + timedelta(days=1), agora
            )
        # a Empilhadeira 2 nunca foi usada: sai do relatório; a 1 continua, com o uso registrado
        assert [u.nome for u in uso] == ["Empilhadeira 1"]

    def test_duas_adicoes_simultaneas_nao_repetem_codigos(
        self, fabrica, terminal, relogio_fixo, engine
    ):
        """Dois administradores pedem vagas ao mesmo tempo: os recursos são travados (FOR UPDATE),
        então a segunda leitura já enxerga a primeira e a numeração não colide."""
        erros: list[BaseException] = []

        def pedir():
            try:
                AdicionarVagas(fabrica, relogio_fixo).executar(
                    ComandoAdicionarVagas(terminal.administrador.id, uid(1), 3)
                )
            except BaseException as erro:  # noqa: BLE001
                erros.append(erro)

        threads = [threading.Thread(target=pedir) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        assert not erros, erros
        codigos = [c for (c,) in consultar(engine, "SELECT codigo FROM vaga ORDER BY codigo")]
        assert codigos == [f"V-{n:02d}" for n in range(1, 10)]


def test_banco_recusa_alocar_recurso_desativado(http, h, engine):
    """A defesa não depende só da aplicação: o gatilho recusa alocação em recurso desativado."""
    http.post(f"{CAP}/vaga/{V_PERIGOSA}/deactivate", headers=h["administrador"])
    op = http.post(
        "/api/v1/operations",
        json={
            "placa": "ZZZ9Z99",
            "transportadora": "X",
            "motorista": {"nome": "A", "documento": "9"},
            "descricao_carga": "Sacos",
            "caracteristicas": ["comum"],
            "tipo": "descarga",
            "documentacao_regular": True,
            "exige_inspecao": False,
        },
        headers=h["recepcao"],
    ).json()
    with engine.begin() as con, pytest.raises(Exception, match="desativado"):
        con.execute(
            text(
                "INSERT INTO alocacao (id, operacao_id, vaga_id, alocada_em)"
                " VALUES (gen_random_uuid(), :o, :v, now())"
            ),
            {"o": op["id"], "v": V_PERIGOSA},
        )
