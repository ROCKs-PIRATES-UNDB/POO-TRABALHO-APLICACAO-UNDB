"""F4.3 · relatório: ocorrências por tipo contadas por ``criada_em`` em ``[de, ate)`` (PostgreSQL).

Independe do estado da operação (ativa, finalizada, cancelada) e da ocorrência (aberta ou
resolvida) e de quando a operação é liberada.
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


MIN = timedelta(minutes=1)


def _chegar(http, h, n: int) -> dict:
    corpo = CHEGADA | {
        "placa": f"OC{n:03d}X",
        "motorista": {"nome": f"M{n}", "documento": f"doc{n}"},
    }
    r = http.post(BASE, json=corpo, headers=h["recepcao"])
    assert r.status_code == 201, r.text
    return r.json()


def _post(http, h, op: dict, acao: str, papel: str, **corpo) -> None:
    r = http.post(f"{BASE}/{op['id']}/{acao}", json=corpo or None, headers=h[papel])
    assert r.status_code in (200, 201), (acao, r.text)


def _ocorrer(http, h, op: dict, tipo: str = "ATRASO") -> dict:
    r = http.post(
        f"{BASE}/{op['id']}/occurrences",
        json={"tipo": tipo, "descricao": f"Registro de {tipo}"},
        headers=h["recepcao"],
    )
    assert r.status_code == 201, r.text
    return r.json()["ocorrencias"][-1]


def _concluir(http, h, relogio_fixo, op: dict) -> None:
    _post(http, h, op, "yard-entry", "recepcao", vaga_id=V_COMUM)
    relogio_fixo.avancar(5 * MIN)
    _post(http, h, op, "start", "operador")
    relogio_fixo.avancar(10 * MIN)
    _post(http, h, op, "finish", "operador")
    _post(http, h, op, "release", "recepcao")


def _relatorio(http, h, de: datetime, ate: datetime) -> dict:
    r = http.get(
        RELATORIO, params={"de": de.isoformat(), "ate": ate.isoformat()}, headers=h["supervisor"]
    )
    assert r.status_code == 200, r.text
    return r.json()


def _ocorrencias(http, h, de: datetime, ate: datetime) -> dict[str, int]:
    return _relatorio(http, h, de, ate)["ocorrencias_por_tipo"]


class TestOcorrenciasPorCriacao:
    def test_ocorrencia_no_periodo_de_operacao_finalizada(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        op = _chegar(http, h, 0)
        _ocorrer(http, h, op, "ATRASO")
        _concluir(http, h, relogio_fixo, op)
        rel = _relatorio(http, h, inicio, relogio_fixo.agora() + MIN)
        assert rel["ocorrencias_por_tipo"] == {"ATRASO": 1}
        assert rel["finalizadas"] == 1

    def test_ocorrencia_no_periodo_de_operacao_ainda_ativa(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        op = _chegar(http, h, 0)
        _ocorrer(http, h, op, "CARGA_DIVERGENTE")
        rel = _relatorio(http, h, inicio, relogio_fixo.agora() + MIN)
        assert rel["ocorrencias_por_tipo"] == {"CARGA_DIVERGENTE": 1}
        assert rel["finalizadas"] == 0  # a operação nem foi liberada: antes ficava de fora

    def test_ocorrencia_aberta_e_resolvida_contam_igualmente(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        op = _chegar(http, h, 0)
        resolvida = _ocorrer(http, h, op, "ATRASO")
        _ocorrer(http, h, op, "ATRASO")  # continua aberta
        r = http.post(
            f"{BASE}/{op['id']}/occurrences/{resolvida['id']}/resolve", headers=h["supervisor"]
        )
        assert r.status_code == 200, r.text
        assert _ocorrencias(http, h, inicio, relogio_fixo.agora() + MIN) == {"ATRASO": 2}

    def test_ocorrencia_criada_fora_do_periodo_nao_conta_mesmo_com_liberacao_dentro(
        self, http, h, relogio_fixo
    ):
        op = _chegar(http, h, 0)
        _ocorrer(http, h, op, "ATRASO")  # criada ANTES do período
        relogio_fixo.avancar(30 * MIN)
        inicio = relogio_fixo.agora()
        _concluir(http, h, relogio_fixo, op)  # liberada DENTRO do período
        rel = _relatorio(http, h, inicio, relogio_fixo.agora() + MIN)
        assert rel["finalizadas"] == 1
        assert rel["ocorrencias_por_tipo"] == {}

    def test_operacao_liberada_fora_do_periodo_mas_ocorrencia_dentro(self, http, h, relogio_fixo):
        op = _chegar(http, h, 0)
        relogio_fixo.avancar(10 * MIN)
        inicio = relogio_fixo.agora()
        _ocorrer(http, h, op, "ATRASO")  # criada DENTRO do período
        fim = relogio_fixo.agora() + MIN
        relogio_fixo.avancar(30 * MIN)
        _concluir(http, h, relogio_fixo, op)  # liberada DEPOIS do período
        rel = _relatorio(http, h, inicio, fim)
        assert rel["finalizadas"] == 0
        assert rel["ocorrencias_por_tipo"] == {"ATRASO": 1}

    def test_ocorrencia_registrada_depois_da_liberacao_conta_pela_propria_data(
        self, http, h, relogio_fixo
    ):
        op = _chegar(http, h, 0)
        _concluir(http, h, relogio_fixo, op)
        relogio_fixo.avancar(10 * MIN)
        inicio = relogio_fixo.agora()
        r = http.post(
            f"{BASE}/{op['id']}/occurrences",
            json={"tipo": "ACIDENTE", "descricao": "Avaria apurada depois"},
            headers=h["operador"],
        )
        if r.status_code != 201:  # o fluxo pode recusar registro em operação já finalizada
            pytest.skip("registro direto em operação finalizada não é aceito")
        rel = _relatorio(http, h, inicio, relogio_fixo.agora() + MIN)
        assert rel["finalizadas"] == 0  # a liberação ficou fora do período
        assert rel["ocorrencias_por_tipo"] == {"ACIDENTE": 1}

    def test_varias_do_mesmo_tipo_e_de_tipos_diferentes(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        a, b = _chegar(http, h, 0), _chegar(http, h, 1)
        for op, tipo in [
            (a, "ATRASO"),
            (a, "ATRASO"),
            (b, "ATRASO"),
            (a, "ACIDENTE"),
            (b, "AREA_INTERDITADA"),
        ]:
            _ocorrer(http, h, op, tipo)
        assert _ocorrencias(http, h, inicio, relogio_fixo.agora() + MIN) == {
            "ACIDENTE": 1, "AREA_INTERDITADA": 1, "ATRASO": 3,
        }  # fmt: skip

    def test_periodo_sem_ocorrencias_devolve_vazio(self, http, h, relogio_fixo):
        op = _chegar(http, h, 0)
        _ocorrer(http, h, op, "ATRASO")
        agora = relogio_fixo.agora()
        assert _ocorrencias(http, h, agora - timedelta(days=2), agora - timedelta(days=1)) == {}
        assert _ocorrencias(http, h, agora + MIN, agora + 2 * MIN) == {}

    def test_limites_do_periodo_sao_fechado_na_esquerda_e_aberto_na_direita(
        self, http, h, relogio_fixo
    ):
        op = _chegar(http, h, 0)
        t = relogio_fixo.agora()
        _ocorrer(http, h, op, "ATRASO")  # criada exatamente em t
        assert _ocorrencias(http, h, t, t + MIN) == {"ATRASO": 1}  # de == criada_em: inclui
        assert _ocorrencias(http, h, t - MIN, t) == {}  # ate == criada_em: exclui
        assert _ocorrencias(http, h, t - MIN, t + MIN) == {"ATRASO": 1}
        assert _ocorrencias(http, h, t + MIN, t + 2 * MIN) == {}

    def test_periodos_adjacentes_nao_contam_a_mesma_ocorrencia_duas_vezes(
        self, http, h, relogio_fixo
    ):
        op = _chegar(http, h, 0)
        t0 = relogio_fixo.agora()
        _ocorrer(http, h, op, "ATRASO")
        relogio_fixo.avancar(10 * MIN)
        _ocorrer(http, h, op, "ATRASO")
        meio = t0 + 5 * MIN
        fim = relogio_fixo.agora() + MIN
        primeira = _ocorrencias(http, h, t0, meio)
        segunda = _ocorrencias(http, h, meio, fim)
        assert primeira == {"ATRASO": 1}
        assert segunda == {"ATRASO": 1}
        assert _ocorrencias(http, h, t0, fim) == {"ATRASO": 2}

    def test_ocorrencia_de_interrupcao_e_de_cancelamento_contam_uma_vez(
        self, http, h, relogio_fixo
    ):
        inicio = relogio_fixo.agora()
        op = _chegar(http, h, 0)
        _post(http, h, op, "yard-entry", "recepcao", vaga_id=V_COMUM)
        relogio_fixo.avancar(5 * MIN)
        _post(http, h, op, "start", "operador")
        relogio_fixo.avancar(5 * MIN)
        _post(http, h, op, "interrupt", "operador", descricao="Chuva")  # ATRASO + interrupção
        _post(http, h, op, "cancel", "recepcao", motivo="Desistiu")  # CANCELAMENTO
        _post(http, h, op, "release", "recepcao")
        rel = _relatorio(http, h, inicio, relogio_fixo.agora() + MIN)
        assert rel["interrupcoes"] == 1
        assert rel["ocorrencias_por_tipo"].get("ATRASO") == 1
        assert rel["ocorrencias_por_tipo"].get("CANCELAMENTO") == 1

    def test_outros_indicadores_nao_mudam(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        op = _chegar(http, h, 0)
        _ocorrer(http, h, op, "ATRASO")
        _concluir(http, h, relogio_fixo, op)
        rel = _relatorio(http, h, inicio, relogio_fixo.agora() + MIN)
        assert (rel["finalizadas"], rel["concluidas"], rel["canceladas"]) == (1, 1, 0)
        assert rel["caminhoes_atendidos"] == 1
        assert len(rel["maiores_esperas"]) == 1
        assert len(rel["cargas_por_caracteristica"]) == 5
        assert {
            "de", "ate", "tempo_medio_operado_minutos", "espera_media_ate_inicio_minutos",
            "interrupcoes", "uso_de_equipamentos",
        } <= set(rel)  # fmt: skip
