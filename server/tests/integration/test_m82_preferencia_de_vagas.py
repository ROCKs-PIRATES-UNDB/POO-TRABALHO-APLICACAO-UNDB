"""M8.2 · a ORDEM das opções de entrada e da prévia de alocação (HTTP -> PostgreSQL migrado).

A matriz do que SERVE continua em ``test_opcoes_de_entrada.py`` e ``test_entrada_patio.py``. Aqui:
vagas convencionais antes das especiais, as especiais como alternativa quando as convencionais
estão ocupadas, e a prévia da alocação escolhendo a mesma vaga que a lista põe em primeiro. O
terminal tem a especial ``V-00`` com o MENOR código (a consulta ao banco a traria primeiro), então
a ordem esperada só sai da política do domínio, não da consulta.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.domain.recursos import Area, Vaga
from tests.integration.apoio_b4 import montar_terminal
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
PREFIXO = "Vaga indisponível ou inadequada para a carga. Motivo: "
# V-00 fria (especial), V-01 comum, V-02 fria, V-03 perigosos, V-04 convencional (Pátio B)
CONVENCIONAIS = ["V-01", "V-04"]
ESPECIAIS = ["V-00", "V-02", "V-03"]


@pytest.fixture
def terminal(fabrica):
    t = montar_terminal()
    patio_b = Area(uid(60), "Pátio B")
    t.recursos.areas.append(patio_b)
    t.recursos.vagas.append(Vaga(uid(51), "V-00", t.area_fria))
    t.recursos.vagas.append(Vaga(uid(52), "V-04", patio_b))
    preparar(fabrica, t)
    credenciar(fabrica, t, relogio())
    return t


@pytest.fixture
def http(fabrica, terminal) -> TestClient:
    cliente = TestClient(app_com_acesso(fabrica, relogio()))
    cliente.headers.update(entrar(cliente, LOGINS["recepcao"]))
    return cliente


def _chegar(http, placa, caracteristicas=("comum",)) -> str:
    r = http.post(
        BASE,
        json={
            "placa": placa,
            "transportadora": "Rota Sul",
            "motorista": {"nome": "João Silva", "documento": "123.456.789-00"},
            "descricao_carga": "Carga de teste",
            "caracteristicas": list(caracteristicas),
            "tipo": "descarga",
            "documentacao_regular": True,
            "exige_inspecao": False,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _vagas(http, op_id) -> list[dict]:
    r = http.get(f"{BASE}/{op_id}/yard-entry-options")
    assert r.status_code == 200, r.text
    return r.json()["vagas"]


def _entrar(http, op_id, vaga_id):
    return http.post(f"{BASE}/{op_id}/yard-entry", json={"vaga_id": vaga_id})


def _id(vagas, codigo) -> str:
    return next(v["vaga_id"] for v in vagas if v["codigo"] == codigo)


def _primeira_disponivel(vagas) -> str:
    return next(v["codigo"] for v in vagas if v["disponivel"])


def test_carga_comum_ve_as_convencionais_antes_das_especiais(http):
    vagas = _vagas(http, _chegar(http, "AAA1A11"))
    assert [v["codigo"] for v in vagas] == CONVENCIONAIS + ESPECIAIS
    assert all(v["disponivel"] for v in vagas)  # a ordem não esconde nem bloqueia nenhuma
    assert _primeira_disponivel(vagas) in CONVENCIONAIS  # o que o seletor do Front pré-marca


def test_sem_convencional_livre_as_especiais_compativeis_continuam_disponiveis(http):
    for placa, codigo in (("AAA1A11", "V-01"), ("BBB2B22", "V-04")):
        op = _chegar(http, placa)
        assert _entrar(http, op, _id(_vagas(http, op), codigo)).status_code == 200
    op = _chegar(http, "CCC3C33")
    vagas = _vagas(http, op)
    assert [v["codigo"] for v in vagas] == CONVENCIONAIS + ESPECIAIS  # mesma ordem
    assert {v["codigo"]: v["motivo"] for v in vagas if not v["disponivel"]} == {
        "V-01": "Ocupada",
        "V-04": "Ocupada",
    }
    assert _primeira_disponivel(vagas) == "V-00"  # a especial de menor código
    assert _entrar(http, op, _id(vagas, "V-00")).status_code == 200  # a operação não fica sem vaga


def test_carga_refrigerada_continua_limitada_as_vagas_refrigeradas(http):
    op = _chegar(http, "AAA1A11", ("refrigerada",))
    vagas = _vagas(http, op)
    assert [v["codigo"] for v in vagas if v["disponivel"]] == ["V-00", "V-02"]
    motivos = {v["codigo"]: v["motivo"] for v in vagas if not v["disponivel"]}
    assert motivos == {c: "Área sem refrigeração" for c in ("V-01", "V-03", "V-04")}
    # a lista e a confirmação seguem a mesma regra, mesmo para a vaga convencional "preferida"
    r = _entrar(http, op, _id(vagas, "V-01"))
    assert r.status_code == 409
    assert PREFIXO + "Área sem refrigeração" in r.text


def test_carga_perigosa_continua_limitada_as_areas_autorizadas(http):
    op = _chegar(http, "AAA1A11", ("perigosa",))
    vagas = _vagas(http, op)
    assert [v["codigo"] for v in vagas if v["disponivel"]] == ["V-03"]
    r = _entrar(http, op, _id(vagas, "V-01"))
    assert r.status_code == 409
    assert PREFIXO + "Área não autorizada para carga perigosa" in r.text


def test_carga_comum_continua_podendo_entrar_na_area_de_perigosos(http):
    op = _chegar(http, "AAA1A11")
    assert _entrar(http, op, _id(_vagas(http, op), "V-03")).status_code == 200


def test_a_ordem_nao_depende_de_quem_pergunta_nem_de_quantas_vezes(http):
    op = _chegar(http, "AAA1A11")
    ordens = {tuple(v["codigo"] for v in _vagas(http, op)) for _ in range(3)}
    assert ordens == {tuple(CONVENCIONAIS + ESPECIAIS)}


@pytest.mark.parametrize("ocupar", [[], ["V-01", "V-04"]])
def test_a_previa_da_alocacao_escolhe_a_mesma_vaga_que_a_lista_poe_primeiro(http, ocupar):
    for n, codigo in enumerate(ocupar):
        op = _chegar(http, f"OCP{n}A1{n}")
        assert _entrar(http, op, _id(_vagas(http, op), codigo)).status_code == 200
    op = _chegar(http, "ZZZ9Z99")
    esperada = _primeira_disponivel(_vagas(http, op))
    operador = entrar(http, LOGINS["operador"])
    previa = http.get(f"{BASE}/{op}/allocation-preview", headers=operador)
    assert previa.status_code == 200, previa.text
    assert previa.json()["vaga"]["codigo"] == esperada
    assert esperada == ("V-00" if ocupar else "V-01")
