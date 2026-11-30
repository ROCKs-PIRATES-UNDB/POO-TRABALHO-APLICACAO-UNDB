"""F4.2 · relatório: caminhões atendidos = placas distintas com operação concluída (PostgreSQL).

Período por liberação (``[de, ate)``); canceladas (antes ou depois do início) nunca contam;
``finalizadas`` segue sendo o total de operações liberadas.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.application.casos_de_uso.consultas import placa_canonica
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
CHEGADA = {
    "transportadora": "Rota Sul",
    "descricao_carga": "Carga de teste",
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


def _chegar(http, h, n: int, placa: str | None = None) -> dict:
    corpo = CHEGADA | {
        "placa": f"AT{n:03d}X" if placa is None else placa,
        "motorista": {"nome": f"M{n}", "documento": f"doc{n}"},
    }
    r = http.post(BASE, json=corpo, headers=h["recepcao"])
    assert r.status_code == 201, r.text
    return r.json()


def _post(http, h, op: dict, acao: str, papel: str, **corpo) -> None:
    r = http.post(f"{BASE}/{op['id']}/{acao}", json=corpo or None, headers=h[papel])
    assert r.status_code in (200, 201), (acao, r.text)


def _concluida(http, h, relogio_fixo, n: int, placa: str | None = None) -> dict:
    """Chegada -> pátio -> início -> fim -> liberação (concluída normalmente)."""
    op = _chegar(http, h, n, placa)
    _post(http, h, op, "yard-entry", "recepcao", vaga_id=V_COMUM)
    relogio_fixo.avancar(timedelta(minutes=5))
    _post(http, h, op, "start", "operador")
    relogio_fixo.avancar(timedelta(minutes=10))
    _post(http, h, op, "finish", "operador")
    _post(http, h, op, "release", "recepcao")
    return op


def _cancelada_antes_do_inicio(http, h, n: int, placa: str | None = None) -> dict:
    op = _chegar(http, h, n, placa)
    _post(http, h, op, "cancel", "recepcao", motivo="Desistiu")
    _post(http, h, op, "release", "recepcao")
    return op


def _cancelada_apos_o_inicio(http, h, relogio_fixo, n: int, placa: str | None = None) -> dict:
    op = _chegar(http, h, n, placa)
    _post(http, h, op, "yard-entry", "recepcao", vaga_id=V_COMUM)
    relogio_fixo.avancar(timedelta(minutes=5))
    _post(http, h, op, "start", "operador")
    relogio_fixo.avancar(timedelta(minutes=5))
    _post(http, h, op, "interrupt", "operador", descricao="Chuva")
    _post(http, h, op, "cancel", "recepcao", motivo="Desistiu")
    _post(http, h, op, "release", "recepcao")
    return op


def _relatorio(http, h, de: datetime, ate: datetime) -> dict:
    r = http.get(
        RELATORIO, params={"de": de.isoformat(), "ate": ate.isoformat()}, headers=h["supervisor"]
    )
    assert r.status_code == 200, r.text
    return r.json()


def _ate_agora(http, h, relogio_fixo, inicio: datetime) -> dict:
    return _relatorio(http, h, inicio, relogio_fixo.agora() + timedelta(minutes=1))


class TestCaminhoesAtendidos:
    def test_mesma_placa_em_duas_concluidas_conta_um_caminhao(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        _concluida(http, h, relogio_fixo, 0, "REP1A23")
        _concluida(http, h, relogio_fixo, 1, "REP1A23")
        rel = _ate_agora(http, h, relogio_fixo, inicio)
        assert rel["caminhoes_atendidos"] == 1
        assert rel["finalizadas"] == 2  # o total de operações segue sendo outro número

    def test_placas_diferentes_contam_separadamente(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        for n in range(3):
            _concluida(http, h, relogio_fixo, n)
        rel = _ate_agora(http, h, relogio_fixo, inicio)
        assert (rel["caminhoes_atendidos"], rel["finalizadas"]) == (3, 3)

    def test_cancelada_antes_do_inicio_nao_conta(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        _cancelada_antes_do_inicio(http, h, 0)
        rel = _ate_agora(http, h, relogio_fixo, inicio)
        assert (rel["caminhoes_atendidos"], rel["finalizadas"], rel["canceladas"]) == (0, 1, 1)

    def test_cancelada_apos_o_inicio_nao_conta(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        _cancelada_apos_o_inicio(http, h, relogio_fixo, 0)
        rel = _ate_agora(http, h, relogio_fixo, inicio)
        assert (rel["caminhoes_atendidos"], rel["finalizadas"], rel["canceladas"]) == (0, 1, 1)
        assert rel["tempo_medio_operado_minutos"] is not None  # operou, mas não foi "atendida"

    def test_placa_com_concluida_e_canceladas_conta_uma_vez(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        _cancelada_antes_do_inicio(http, h, 0, "MIS1A23")
        _concluida(http, h, relogio_fixo, 1, "MIS1A23")
        _cancelada_apos_o_inicio(http, h, relogio_fixo, 2, "MIS1A23")
        rel = _ate_agora(http, h, relogio_fixo, inicio)
        assert rel["caminhoes_atendidos"] == 1
        assert (rel["finalizadas"], rel["concluidas"], rel["canceladas"]) == (3, 1, 2)

    def test_so_canceladas_na_placa_nao_contam_mesmo_com_outra_atendida(
        self, http, h, relogio_fixo
    ):
        inicio = relogio_fixo.agora()
        _concluida(http, h, relogio_fixo, 0, "OKK1A23")
        _cancelada_antes_do_inicio(http, h, 1, "NAO1A23")
        rel = _ate_agora(http, h, relogio_fixo, inicio)
        assert rel["caminhoes_atendidos"] == 1

    def test_liberadas_fora_do_periodo_nao_contam(self, http, h, relogio_fixo):
        _concluida(http, h, relogio_fixo, 0)  # liberada antes do período
        relogio_fixo.avancar(timedelta(minutes=5))
        inicio = relogio_fixo.agora()
        _concluida(http, h, relogio_fixo, 1)
        fim = relogio_fixo.agora() + timedelta(minutes=1)
        _concluida(http, h, relogio_fixo, 2)  # liberada depois do período
        rel = _relatorio(http, h, inicio, fim)
        assert (rel["caminhoes_atendidos"], rel["finalizadas"]) == (1, 1)

    def test_mesma_placa_em_periodos_diferentes_conta_em_cada_um(self, http, h, relogio_fixo):
        primeiro = relogio_fixo.agora()
        _concluida(http, h, relogio_fixo, 0, "DIA1A23")
        fim_primeiro = relogio_fixo.agora() + timedelta(minutes=1)
        relogio_fixo.avancar(timedelta(hours=2))
        segundo = relogio_fixo.agora()
        _concluida(http, h, relogio_fixo, 1, "DIA1A23")
        assert _relatorio(http, h, primeiro, fim_primeiro)["caminhoes_atendidos"] == 1
        assert _ate_agora(http, h, relogio_fixo, segundo)["caminhoes_atendidos"] == 1
        assert _ate_agora(http, h, relogio_fixo, primeiro)["caminhoes_atendidos"] == 1

    def test_formatacoes_diferentes_da_mesma_placa_contam_uma_vez(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        _concluida(http, h, relogio_fixo, 0, "abc-1d23")
        _concluida(http, h, relogio_fixo, 1, "ABC1D23")
        _concluida(http, h, relogio_fixo, 2, " abc 1d23 ")
        rel = _ate_agora(http, h, relogio_fixo, inicio)
        assert (rel["caminhoes_atendidos"], rel["finalizadas"]) == (1, 3)

    def test_chegada_sem_placa_e_recusada_e_nao_gera_contagem(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        for placa in ("", "   ", "---"):
            corpo = CHEGADA | {"placa": placa, "motorista": {"nome": "M", "documento": "d"}}
            r = http.post(BASE, json=corpo, headers=h["recepcao"])
            assert r.status_code in (400, 422), (placa, r.status_code)
        rel = _ate_agora(http, h, relogio_fixo, inicio)
        assert (rel["caminhoes_atendidos"], rel["finalizadas"]) == (0, 0)

    def test_periodo_sem_atendimentos_retorna_zero(self, http, h, relogio_fixo):
        agora = relogio_fixo.agora()
        rel = _relatorio(http, h, agora - timedelta(days=1), agora)
        assert rel["caminhoes_atendidos"] == 0

    def test_campos_antigos_preservam_suas_semanticas(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        _concluida(http, h, relogio_fixo, 0, "SEM1A23")
        _concluida(http, h, relogio_fixo, 1, "SEM1A23")
        _cancelada_antes_do_inicio(http, h, 2)
        rel = _ate_agora(http, h, relogio_fixo, inicio)
        assert {
            "de", "ate", "finalizadas", "concluidas", "canceladas", "caminhoes_atendidos",
            "tempo_medio_operado_minutos", "espera_media_ate_inicio_minutos",
            "ocorrencias_por_tipo", "interrupcoes", "maiores_esperas", "uso_de_equipamentos",
            "cargas_por_caracteristica",
        } <= set(rel)  # fmt: skip
        assert (rel["finalizadas"], rel["concluidas"], rel["canceladas"]) == (3, 2, 1)
        assert rel["caminhoes_atendidos"] == 1
        assert len(rel["maiores_esperas"]) == 2  # uma linha por operação, não por placa
        assert len(rel["cargas_por_caracteristica"]) == 5


class TestPlacaCanonica:
    @staticmethod
    def _op(placa):
        return SimpleNamespace(caminhao=SimpleNamespace(placa=placa))

    @pytest.mark.parametrize(
        ("bruta", "esperada"),
        [("abc-1d23", "ABC1D23"), (" ABC 1D23 ", "ABC1D23"), ("ABC1D23", "ABC1D23")],
    )
    def test_formatacoes_viram_a_mesma_forma(self, bruta, esperada):
        assert placa_canonica(self._op(bruta)) == esperada

    @pytest.mark.parametrize("ruim", ["", "   ", "---", "ABCDEFG", "1234567", "A1"])
    def test_vazia_ou_invalida_nao_gera_placa_nem_erro(self, ruim):
        assert placa_canonica(self._op(ruim)) is None
