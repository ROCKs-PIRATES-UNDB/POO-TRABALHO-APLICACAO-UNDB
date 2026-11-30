"""M8.1 · ``GET /operations/{id}/yard-entry-options`` (HTTP -> PostgreSQL migrado, sem mocks).

A matriz de compatibilidade por característica é do domínio (``tests/unit/domain/
test_entrada_patio.py``); aqui se confere o que só a API mostra: o contrato, as permissões, o
estado da operação, e que a LISTA e a CONFIRMAÇÃO dão a mesma resposta para a mesma vaga.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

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
V01, V02, V03 = str(uid(11)), str(uid(12)), str(uid(13))
AREA_FRIA = str(uid(2))
PREFIXO = "Vaga indisponível ou inadequada para a carga. Motivo: "
SEM_REFRIGERACAO = "Área sem refrigeração"
SEM_AUTORIZACAO = "Área não autorizada para carga perigosa"


@pytest.fixture
def terminal(fabrica):
    t = preparar(fabrica)
    credenciar(fabrica, t, relogio())
    return t


@pytest.fixture
def http(fabrica, terminal) -> TestClient:
    cliente = TestClient(app_com_acesso(fabrica, relogio()))
    cliente.headers.update(entrar(cliente, LOGINS["recepcao"]))
    return cliente


def _chegar(http, placa="ABC1D23", caracteristicas=("comum",), **extra) -> str:
    corpo = {
        "placa": placa,
        "transportadora": "Rota Sul",
        "motorista": {"nome": "João Silva", "documento": "123.456.789-00"},
        "descricao_carga": "Carga de teste",
        "caracteristicas": list(caracteristicas),
        "tipo": "descarga",
        "documentacao_regular": True,
        "exige_inspecao": False,
        **extra,
    }
    r = http.post(BASE, json=corpo)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _opcoes(http, op_id, **kw):
    return http.get(f"{BASE}/{op_id}/yard-entry-options", **kw)


def _por_codigo(resposta) -> dict[str, dict]:
    return {v["codigo"]: v for v in resposta.json()["vagas"]}


def test_formato_ordem_e_carga_comum(http):
    r = _opcoes(http, _chegar(http))
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert list(corpo) == ["vagas"]
    assert [v["codigo"] for v in corpo["vagas"]] == ["V-01", "V-02", "V-03"]
    assert set(corpo["vagas"][0]) == {"vaga_id", "codigo", "area", "disponivel", "motivo"}
    assert [(v["vaga_id"], v["area"]) for v in corpo["vagas"]] == [
        (V01, "Pátio A"),
        (V02, "Câmara fria"),
        (V03, "Área de perigosos"),
    ]
    assert all(v["disponivel"] is True and v["motivo"] is None for v in corpo["vagas"])


@pytest.mark.parametrize(
    ("caracteristicas", "motivos"),
    [
        (["refrigerada"], {"V-01": SEM_REFRIGERACAO, "V-02": None, "V-03": SEM_REFRIGERACAO}),
        (["perigosa"], {"V-01": SEM_AUTORIZACAO, "V-02": SEM_AUTORIZACAO, "V-03": None}),
        (
            ["refrigerada", "perigosa"],  # nenhuma vaga serve; só o 1º motivo de cada
            {"V-01": SEM_REFRIGERACAO, "V-02": SEM_AUTORIZACAO, "V-03": SEM_REFRIGERACAO},
        ),
        (["frágil", "prioritária"], {"V-01": None, "V-02": None, "V-03": None}),
    ],
)
def test_disponibilidade_e_motivo_seguem_a_carga(http, caracteristicas, motivos):
    vagas = _por_codigo(_opcoes(http, _chegar(http, caracteristicas=caracteristicas)))
    assert {c: v["motivo"] for c, v in vagas.items()} == motivos
    assert {c: v["disponivel"] for c, v in vagas.items()} == {
        c: m is None for c, m in motivos.items()
    }


def test_vaga_ocupada_aparece_com_o_motivo(http):
    primeira = _chegar(http, "AAA1A11")
    assert http.post(f"{BASE}/{primeira}/yard-entry", json={"vaga_id": V01}).status_code == 200
    vagas = _por_codigo(_opcoes(http, _chegar(http, "BBB2B22")))
    assert vagas["V-01"]["motivo"] == "Ocupada" and vagas["V-01"]["disponivel"] is False
    assert vagas["V-02"]["disponivel"] is True


def test_area_interditada_e_vaga_em_manutencao_aparecem_com_o_motivo(http):
    op = _chegar(http)
    supervisor = entrar(http, LOGINS["supervisor"])
    r = http.put(
        f"/api/v1/areas/{AREA_FRIA}/interdiction",
        json={"interditada": True, "motivo": "Obra"},
        headers=supervisor,
    )
    assert r.status_code == 200, r.text
    r = http.put(
        f"/api/v1/resources/vaga/{V01}/maintenance",
        json={"em_manutencao": True},
        headers=supervisor,
    )
    assert r.status_code == 200, r.text
    vagas = _por_codigo(_opcoes(http, op))
    assert vagas["V-01"]["motivo"] == "Em manutenção"
    assert vagas["V-02"]["motivo"] == "Área interditada" and vagas["V-02"]["disponivel"] is False
    assert vagas["V-03"]["disponivel"] is True


def test_a_lista_e_a_confirmacao_dao_a_mesma_resposta(http):
    """Cada vaga indisponível é recusada (409) com o motivo da lista; uma disponível entra."""
    op = _chegar(http, caracteristicas=["refrigerada"])
    vagas = _opcoes(http, op).json()["vagas"]
    for v in (v for v in vagas if not v["disponivel"]):
        r = http.post(f"{BASE}/{op}/yard-entry", json={"vaga_id": v["vaga_id"]})
        assert r.status_code == 409, r.text
        assert set(r.json()) == {"codigo", "detail"}  # formato do erro preservado
        assert r.json()["detail"] == f"{PREFIXO}{v['motivo']}."
    disponivel = next(v for v in vagas if v["disponivel"])
    r = http.post(f"{BASE}/{op}/yard-entry", json={"vaga_id": disponivel["vaga_id"]})
    assert r.status_code == 200, r.text


def test_vaga_que_fica_indisponivel_depois_da_consulta_e_recusada_com_o_motivo(http):
    op = _chegar(http, "AAA1A11")
    outra = _chegar(http, "BBB2B22")
    assert _por_codigo(_opcoes(http, op))["V-01"]["disponivel"] is True
    assert http.post(f"{BASE}/{outra}/yard-entry", json={"vaga_id": V01}).status_code == 200
    r = http.post(f"{BASE}/{op}/yard-entry", json={"vaga_id": V01})
    assert r.status_code == 409
    assert r.json()["detail"] == PREFIXO + "Ocupada."
    assert _por_codigo(_opcoes(http, op))["V-01"]["motivo"] == "Ocupada"  # a lista se atualiza


def test_operacao_inexistente_e_404(http):
    assert _opcoes(http, uuid4()).status_code == 404


@pytest.mark.parametrize(
    "preparo",
    [
        {"documentacao_regular": False},  # AGUARDANDO_DOCUMENTACAO
        {"exige_inspecao": True},  # AGUARDANDO_INSPECAO
    ],
)
def test_operacao_antes_da_entrada_e_409(http, preparo):
    r = _opcoes(http, _chegar(http, **preparo))
    assert r.status_code == 409
    assert r.json()["detail"] == "Operação não está liberada para entrada."


def test_operacao_que_ja_entrou_e_409(http):
    op = _chegar(http)
    assert http.post(f"{BASE}/{op}/yard-entry", json={"vaga_id": V01}).status_code == 200
    assert _opcoes(http, op).status_code == 409


@pytest.mark.parametrize(
    ("login", "status"),
    [
        ("recepcao", 200),
        ("supervisor", 200),
        ("administrador", 200),
        ("inspetor", 403),
        ("operador", 403),
    ],
)
def test_permissao_e_a_da_autorizacao_de_entrada(http, login, status):
    op = _chegar(http)
    assert _opcoes(http, op, headers=entrar(http, LOGINS[login])).status_code == status


def test_sem_token_e_401(fabrica, terminal):
    anonimo = TestClient(app_com_acesso(fabrica, relogio()))
    assert anonimo.get(f"{BASE}/{uuid4()}/yard-entry-options").status_code == 401
