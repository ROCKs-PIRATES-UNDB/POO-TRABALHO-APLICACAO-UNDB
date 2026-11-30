"""RF09 · produtividade por tipo de operação (carga × descarga), PostgreSQL.

Operações por hora de tempo EFETIVAMENTE operado (sem as paradas). Elegíveis: liberadas em
``[de, ate)``, não canceladas, iniciadas e com tempo operado > 0. Numerador e denominador saem da
mesma população. Os números dos testes são só dados de teste efêmeros (banco de teste).
"""

from __future__ import annotations

from datetime import datetime, timedelta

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
RELATORIO = "/api/v1/reports/summary"
V_COMUM = str(uid(11))
CHEGADA = {
    "transportadora": "Rota Sul",
    "descricao_carga": "Soja a granel",
    "caracteristicas": ["comum"],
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


def _no_patio(http, h, n: int, tipo: str) -> dict:
    corpo = (
        CHEGADA
        | {"tipo": tipo, "placa": f"TP{n:03d}X"}
        | {"motorista": {"nome": f"M{n}", "documento": f"doc{n}"}}
    )
    r = http.post(BASE, json=corpo, headers=h["recepcao"])
    assert r.status_code == 201, r.text
    op = r.json()
    r = http.post(f"{BASE}/{op['id']}/yard-entry", json={"vaga_id": V_COMUM}, headers=h["recepcao"])
    assert r.status_code == 200, r.text
    return op


def _post(http, h, op: dict, acao: str, papel: str, **corpo) -> None:
    r = http.post(f"{BASE}/{op['id']}/{acao}", json=corpo or None, headers=h[papel])
    assert r.status_code in (200, 201), (acao, r.text)


def _ciclo(http, h, relogio_fixo, n: int, tipo: str, operado: int) -> dict:
    """Pátio -> início -> ``operado`` min -> fim -> liberação (o relógio só avança aqui)."""
    op = _no_patio(http, h, n, tipo)
    _post(http, h, op, "start", "operador")
    relogio_fixo.avancar(timedelta(minutes=operado))
    _post(http, h, op, "finish", "operador")
    _post(http, h, op, "release", "recepcao")
    return op


def _prod(http, h, de: datetime, ate: datetime) -> dict[str, dict]:
    r = http.get(
        RELATORIO, params={"de": de.isoformat(), "ate": ate.isoformat()}, headers=h["supervisor"]
    )
    assert r.status_code == 200, r.text
    return {i["tipo"]: i for i in r.json()["produtividade_por_tipo"]}


def _janela(relogio_fixo, antes: datetime) -> tuple[datetime, datetime]:
    return antes, relogio_fixo.agora() + timedelta(minutes=1)


class TestProdutividadePorTipo:
    def test_carga_e_descarga_com_contagem_soma_e_taxa(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        for n, minutos in enumerate((20, 40)):  # carga: 2 operações, 60 min
            _ciclo(http, h, relogio_fixo, n, "carga", minutos)
        for n, minutos in enumerate((15, 15, 30), start=10):  # descarga: 3 operações, 60 min
            _ciclo(http, h, relogio_fixo, n, "descarga", minutos)
        p = _prod(http, h, *_janela(relogio_fixo, inicio))
        assert list(p) == ["carga", "descarga"]  # sempre os dois, nesta ordem
        assert (p["carga"]["operacoes"], p["carga"]["tempo_operado_minutos"]) == (2, 60.0)
        assert p["carga"]["operacoes_por_hora"] == pytest.approx(2.0)
        assert (p["descarga"]["operacoes"], p["descarga"]["tempo_operado_minutos"]) == (3, 60.0)
        assert p["descarga"]["operacoes_por_hora"] == pytest.approx(3.0)

    def test_minutos_para_horas_sem_arredondar(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        for n in range(4):  # 4 operações de carga, 120 min no total -> 2 op/h
            _ciclo(http, h, relogio_fixo, n, "carga", 30)
        p = _prod(http, h, *_janela(relogio_fixo, inicio))
        assert p["carga"]["tempo_operado_minutos"] == 120.0
        assert p["carga"]["operacoes_por_hora"] == pytest.approx(2.0)
        _ciclo(http, h, relogio_fixo, 9, "descarga", 7)  # 1 op em 7 min: 60/7 op/h, sem arredondar
        p = _prod(http, h, *_janela(relogio_fixo, inicio))
        assert p["descarga"]["operacoes_por_hora"] == pytest.approx(60 / 7, rel=1e-9)

    def test_tempo_exclui_as_paradas_por_interrupcao(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        op = _no_patio(http, h, 0, "descarga")
        _post(http, h, op, "start", "operador")
        relogio_fixo.avancar(timedelta(minutes=5))
        _post(http, h, op, "interrupt", "operador", descricao="Chuva")
        relogio_fixo.avancar(timedelta(minutes=30))  # parada: não conta
        _post(http, h, op, "start", "operador")
        relogio_fixo.avancar(timedelta(minutes=10))
        _post(http, h, op, "finish", "operador")
        _post(http, h, op, "release", "recepcao")
        p = _prod(http, h, *_janela(relogio_fixo, inicio))
        assert p["descarga"]["tempo_operado_minutos"] == 15.0
        assert p["descarga"]["operacoes_por_hora"] == pytest.approx(4.0)

    def test_cancelada_antes_de_iniciar_nao_entra(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        op = _no_patio(http, h, 0, "carga")
        relogio_fixo.avancar(timedelta(minutes=10))
        _post(http, h, op, "cancel", "recepcao", motivo="Desistiu")
        _post(http, h, op, "release", "recepcao")
        p = _prod(http, h, *_janela(relogio_fixo, inicio))
        assert p["carga"] == {
            "tipo": "carga",
            "operacoes": 0,
            "tempo_operado_minutos": 0.0,
            "operacoes_por_hora": None,
        }

    def test_cancelada_depois_de_iniciar_nao_entra_nem_com_tempo_acumulado(
        self, http, h, relogio_fixo
    ):
        inicio = relogio_fixo.agora()
        _ciclo(http, h, relogio_fixo, 0, "carga", 30)  # elegível
        op = _no_patio(http, h, 1, "carga")
        _post(http, h, op, "start", "operador")
        relogio_fixo.avancar(timedelta(minutes=50))
        _post(http, h, op, "interrupt", "operador", descricao="Quebra")
        _post(http, h, op, "cancel", "recepcao", motivo="Desistiu")
        _post(http, h, op, "release", "recepcao")
        r = http.get(
            RELATORIO,
            params={
                "de": inicio.isoformat(),
                "ate": (relogio_fixo.agora() + timedelta(minutes=1)).isoformat(),
            },
            headers=h["supervisor"],
        ).json()
        carga = {i["tipo"]: i for i in r["produtividade_por_tipo"]}["carga"]
        assert (carga["operacoes"], carga["tempo_operado_minutos"]) == (1, 30.0)
        assert carga["operacoes_por_hora"] == pytest.approx(2.0)
        # regressão: o indicador existente mantém a SUA população (inclui a cancelada que operou)
        assert r["tempo_medio_operado_minutos"] == pytest.approx(40.0, abs=0.1)
        assert (r["finalizadas"], r["canceladas"]) == (2, 1)

    def test_iniciada_com_tempo_zero_fica_fora_do_numerador_e_do_denominador(
        self, http, h, relogio_fixo
    ):
        inicio = relogio_fixo.agora()
        _ciclo(http, h, relogio_fixo, 0, "descarga", 0)  # início e fim no mesmo instante
        p = _prod(http, h, *_janela(relogio_fixo, inicio))
        assert p["descarga"]["operacoes"] == 0 and p["descarga"]["operacoes_por_hora"] is None
        _ciclo(http, h, relogio_fixo, 1, "descarga", 30)
        p = _prod(http, h, *_janela(relogio_fixo, inicio))
        assert (p["descarga"]["operacoes"], p["descarga"]["tempo_operado_minutos"]) == (1, 30.0)
        assert p["descarga"]["operacoes_por_hora"] == pytest.approx(2.0)

    def test_em_andamento_nao_entra(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        andamento = _no_patio(http, h, 0, "carga")
        _post(http, h, andamento, "start", "operador")
        relogio_fixo.avancar(timedelta(minutes=30))
        p = _prod(http, h, *_janela(relogio_fixo, inicio))
        assert p["carga"]["operacoes"] == 0 and p["carga"]["operacoes_por_hora"] is None

    def test_finalizada_mas_nao_liberada_nao_entra(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        op = _no_patio(http, h, 0, "carga")
        _post(http, h, op, "start", "operador")
        relogio_fixo.avancar(timedelta(minutes=10))
        _post(http, h, op, "finish", "operador")  # aguardando liberação, ainda não liberada
        p = _prod(http, h, *_janela(relogio_fixo, inicio))
        assert p["carga"]["operacoes"] == 0 and p["carga"]["operacoes_por_hora"] is None

    def test_um_tipo_sem_operacoes_elegiveis(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        _ciclo(http, h, relogio_fixo, 0, "carga", 30)
        p = _prod(http, h, *_janela(relogio_fixo, inicio))
        assert p["carga"]["operacoes_por_hora"] == pytest.approx(2.0)
        assert p["descarga"] == {
            "tipo": "descarga",
            "operacoes": 0,
            "tempo_operado_minutos": 0.0,
            "operacoes_por_hora": None,
        }

    def test_ambos_sem_operacoes_nao_ha_divisao_por_zero_nem_infinito(self, http, h, relogio_fixo):
        agora = relogio_fixo.agora()
        r = http.get(
            RELATORIO,
            params={"de": (agora - timedelta(days=1)).isoformat(), "ate": agora.isoformat()},
            headers=h["supervisor"],
        )
        assert r.status_code == 200
        itens = r.json()["produtividade_por_tipo"]
        assert [i["tipo"] for i in itens] == ["carga", "descarga"]
        assert all(i["operacoes"] == 0 and i["operacoes_por_hora"] is None for i in itens)
        assert "Infinity" not in r.text and "NaN" not in r.text

    def test_periodo_pela_liberacao_de_inclusivo_e_ate_exclusivo(self, http, h, relogio_fixo):
        _ciclo(http, h, relogio_fixo, 0, "carga", 30)
        liberada_em = relogio_fixo.agora()  # relógio fixo: instante da liberação
        hora = timedelta(hours=1)
        com_de_igual = _prod(http, h, liberada_em, liberada_em + hora)
        assert com_de_igual["carga"]["operacoes"] == 1
        com_ate_igual = _prod(http, h, liberada_em - hora, liberada_em)
        assert com_ate_igual["carga"]["operacoes"] == 0
        assert com_ate_igual["carga"]["operacoes_por_hora"] is None

    def test_operacao_liberada_fora_do_periodo_nao_entra(self, http, h, relogio_fixo):
        _ciclo(http, h, relogio_fixo, 0, "carga", 60)  # antes do período
        relogio_fixo.avancar(timedelta(minutes=5))
        inicio = relogio_fixo.agora()
        _ciclo(http, h, relogio_fixo, 1, "carga", 30)
        fim = relogio_fixo.agora() + timedelta(minutes=1)
        p = _prod(http, h, inicio, fim)
        assert (p["carga"]["operacoes"], p["carga"]["tempo_operado_minutos"]) == (1, 30.0)
        _ciclo(http, h, relogio_fixo, 2, "carga", 90)  # depois do período
        assert _prod(http, h, inicio, fim)["carga"]["operacoes"] == 1
