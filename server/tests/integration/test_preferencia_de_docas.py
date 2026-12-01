"""Preferência de docas pela API (HTTP -> PostgreSQL migrado): prévia e início, mesma doca.

Terminal do teste (docas): D-00 câmara fria sem tipo (a de MENOR código, que a consulta ao banco
traria primeiro), D-01 pátio sem tipo, D-02 câmara fria de descarga, D-03 perigosos sem tipo, D-04
pátio B de descarga (a de MAIOR código). A ordem esperada para uma descarga comum só sai da política
do domínio: D-04 (convencional do tipo), D-01 (convencional sem tipo), D-02 (especial do tipo),
D-00 e D-03 (especiais sem tipo, pelo código).
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.domain.recursos import Area, Doca
from app.domain.tipos import TipoOperacao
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


@pytest.fixture
def terminal(fabrica):
    t = montar_terminal()
    patio_b = Area(uid(60), "Pátio B")
    t.recursos.areas.append(patio_b)
    t.recursos.docas.append(Doca(uid(61), "D-00", t.area_fria))
    t.recursos.docas.append(Doca(uid(62), "D-04", patio_b, tipo=TipoOperacao.DESCARGA))
    preparar(fabrica, t)
    credenciar(fabrica, t, relogio())
    return t


@pytest.fixture
def http(fabrica, terminal) -> TestClient:
    return TestClient(app_com_acesso(fabrica, relogio()))


def _no_patio(http, placa, caracteristicas=("comum",), tipo="descarga") -> str:
    recepcao = entrar(http, LOGINS["recepcao"])
    r = http.post(
        BASE,
        headers=recepcao,
        json={
            "placa": placa,
            "transportadora": "Rota Sul",
            "motorista": {"nome": "João Silva", "documento": "123.456.789-00"},
            "descricao_carga": "Carga de teste",
            "caracteristicas": list(caracteristicas),
            "tipo": tipo,
            "documentacao_regular": True,
            "exige_inspecao": False,
        },
    )
    assert r.status_code == 201, r.text
    op = r.json()["id"]
    vagas = http.get(f"{BASE}/{op}/yard-entry-options", headers=recepcao).json()["vagas"]
    vaga = next(v["vaga_id"] for v in vagas if v["disponivel"])
    assert (
        http.post(f"{BASE}/{op}/yard-entry", headers=recepcao, json={"vaga_id": vaga}).status_code
        == 200
    )
    return op


def _previa(http, op) -> dict:
    r = http.get(f"{BASE}/{op}/allocation-preview", headers=entrar(http, LOGINS["operador"]))
    assert r.status_code == 200, r.text
    return r.json()


def _iniciar(http, op) -> dict:
    r = http.post(f"{BASE}/{op}/start", headers=entrar(http, LOGINS["operador"]))
    assert r.status_code == 200, r.text
    return r.json()


def test_descarga_comum_prefere_a_doca_convencional_do_tipo(http):
    op = _no_patio(http, "AAA1A11")
    assert _previa(http, op)["doca"]["codigo"] == "D-04"


def test_a_previa_e_o_inicio_usam_a_mesma_doca_e_a_alternativa_vem_na_ordem_da_preferencia(http):
    primeira, segunda = _no_patio(http, "AAA1A11"), _no_patio(http, "BBB2B22")
    previa = _previa(http, primeira)["doca"]["codigo"]
    assert _iniciar(http, primeira)["doca"]["codigo"] == previa == "D-04"
    # a do tipo está ocupada: cai na convencional sem tipo, que continua elegível
    previa = _previa(http, segunda)["doca"]["codigo"]
    assert _iniciar(http, segunda)["doca"]["codigo"] == previa == "D-01"


def test_carga_perigosa_nao_vai_para_a_convencional_nem_para_a_doca_de_menor_codigo(http):
    op = _no_patio(http, "AAA1A11", ("perigosa",))
    assert _previa(http, op)["doca"]["codigo"] == "D-03"


def test_carga_refrigerada_fica_na_area_refrigerada_e_prefere_a_doca_do_tipo(http):
    op = _no_patio(http, "AAA1A11", ("refrigerada",))
    assert _previa(http, op)["doca"]["codigo"] == "D-02"  # do tipo antes de D-00 (sem tipo)


def test_carregamento_nao_usa_doca_de_descarga_e_cai_na_sem_tipo_convencional(http):
    op = _no_patio(http, "AAA1A11", tipo="carga")
    assert _previa(http, op)["doca"]["codigo"] == "D-01"
