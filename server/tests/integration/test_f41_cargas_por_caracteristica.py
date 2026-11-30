"""F4.1 · relatório: cargas por característica (PostgreSQL).

Mesma população de ``finalizadas`` (operações liberadas em ``[de, ate)``). As características se
combinam, então a soma das categorias pode passar do total de operações.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.domain.tipos import CaracteristicaCarga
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
RELATORIO = "/api/v1/reports/summary"
V_COMUM = str(uid(11))
TODAS = [c.value for c in CaracteristicaCarga]
CHEGADA = {
    "transportadora": "Rota Sul",
    "descricao_carga": "Carga de teste",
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


def _chegar(http, h, n: int, caracteristicas: list[str]) -> dict:
    corpo = CHEGADA | {
        "placa": f"CG{n:03d}X",
        "motorista": {"nome": f"M{n}", "documento": f"doc{n}"},
        "caracteristicas": caracteristicas,
    }
    r = http.post(BASE, json=corpo, headers=h["recepcao"])
    assert r.status_code == 201, r.text
    return r.json()


def _post(http, h, op: dict, acao: str, papel: str, **corpo) -> None:
    r = http.post(f"{BASE}/{op['id']}/{acao}", json=corpo or None, headers=h[papel])
    assert r.status_code in (200, 201), (acao, r.text)


def _liberar_cancelada(http, h, n: int, caracteristicas: list[str]) -> dict:
    """Chega e é cancelada antes de entrar (não precisa de vaga) e liberada."""
    op = _chegar(http, h, n, caracteristicas)
    _post(http, h, op, "cancel", "recepcao", motivo="Desistiu")
    _post(http, h, op, "release", "recepcao")
    return op


def _liberar_concluida(http, h, relogio_fixo, n: int) -> dict:
    op = _chegar(http, h, n, ["comum"])
    _post(http, h, op, "yard-entry", "recepcao", vaga_id=V_COMUM)
    relogio_fixo.avancar(timedelta(minutes=5))
    _post(http, h, op, "start", "operador")
    relogio_fixo.avancar(timedelta(minutes=10))
    _post(http, h, op, "finish", "operador")
    _post(http, h, op, "release", "recepcao")
    return op


def _relatorio(http, h, de: datetime, ate: datetime) -> dict:
    r = http.get(
        RELATORIO, params={"de": de.isoformat(), "ate": ate.isoformat()}, headers=h["supervisor"]
    )
    assert r.status_code == 200, r.text
    return r.json()


def _contagem(rel: dict) -> dict[str, int]:
    return {c["caracteristica"]: c["operacoes"] for c in rel["cargas_por_caracteristica"]}


class TestCargasPorCaracteristica:
    def test_conta_por_caracteristica_e_o_total_de_operacoes_fica_separado(
        self, http, h, relogio_fixo
    ):
        inicio = relogio_fixo.agora()
        _liberar_cancelada(http, h, 0, ["prioritária", "frágil"])
        _liberar_cancelada(http, h, 1, ["prioritária"])
        _liberar_cancelada(http, h, 2, ["perigosa", "refrigerada", "frágil"])
        _liberar_concluida(http, h, relogio_fixo, 3)
        rel = _relatorio(http, h, inicio, relogio_fixo.agora() + timedelta(minutes=1))
        assert _contagem(rel) == {
            "comum": 1, "prioritária": 2, "frágil": 2, "perigosa": 1, "refrigerada": 1,
        }  # fmt: skip
        assert rel["finalizadas"] == 4  # total de operações, não a soma das categorias (7)
        assert sum(_contagem(rel).values()) == 7

    def test_cinco_caracteristicas_sempre_presentes_e_ordenadas(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        _liberar_cancelada(http, h, 0, ["perigosa"])
        _liberar_cancelada(http, h, 1, ["perigosa", "frágil"])
        rel = _relatorio(http, h, inicio, relogio_fixo.agora() + timedelta(minutes=1))
        itens = rel["cargas_por_caracteristica"]
        assert sorted(c["caracteristica"] for c in itens) == sorted(TODAS)
        assert [c["operacoes"] for c in itens] == [2, 1, 0, 0, 0]
        assert [c["caracteristica"] for c in itens[:2]] == ["perigosa", "frágil"]
        # empate (zeros) pela ordem do enum
        assert [c["caracteristica"] for c in itens[2:]] == [
            c for c in TODAS if c not in ("perigosa", "frágil")
        ]

    def test_periodo_sem_operacoes_traz_as_cinco_com_zero_na_ordem_do_enum(
        self, http, h, relogio_fixo
    ):
        agora = relogio_fixo.agora()
        rel = _relatorio(http, h, agora - timedelta(days=1), agora)
        assert rel["finalizadas"] == 0
        assert [
            (c["caracteristica"], c["operacoes"]) for c in rel["cargas_por_caracteristica"]
        ] == [(c, 0) for c in TODAS]

    def test_usa_a_liberacao_como_periodo_e_ignora_operacao_ainda_ativa(
        self, http, h, relogio_fixo
    ):
        _liberar_cancelada(http, h, 0, ["perigosa"])  # liberada antes do período
        relogio_fixo.avancar(timedelta(minutes=5))
        inicio = relogio_fixo.agora()
        _liberar_cancelada(http, h, 1, ["refrigerada"])
        fim = relogio_fixo.agora() + timedelta(minutes=1)
        _chegar(http, h, 2, ["prioritária"])  # ainda ativa: não conta
        relogio_fixo.avancar(timedelta(minutes=10))
        _liberar_cancelada(http, h, 3, ["frágil"])  # liberada depois do período
        rel = _relatorio(http, h, inicio, fim)
        assert rel["finalizadas"] == 1
        assert _contagem(rel) == {
            "comum": 0, "prioritária": 0, "frágil": 0, "perigosa": 0, "refrigerada": 1,
        }  # fmt: skip

    def test_campos_anteriores_do_relatorio_continuam_presentes(self, http, h, relogio_fixo):
        agora = relogio_fixo.agora()
        rel = _relatorio(http, h, agora - timedelta(days=1), agora)
        assert {
            "de", "ate", "finalizadas", "concluidas", "canceladas", "tempo_medio_operado_minutos",
            "espera_media_ate_inicio_minutos", "ocorrencias_por_tipo", "interrupcoes",
            "maiores_esperas", "uso_de_equipamentos", "cargas_por_caracteristica",
        } <= set(rel)  # fmt: skip
