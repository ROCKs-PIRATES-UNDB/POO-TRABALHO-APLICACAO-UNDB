"""F4.4 · relatório: chegadas por hora do dia, no fuso do terminal (HTTP -> PostgreSQL).

A métrica é a DEMANDA de chegada (``chegada_em``): uma por operação, agrupada pela hora do dia em
``America/Sao_Paulo`` e somada entre os dias do período ``[de, ate)``. Início, término e liberação
não entram. Sempre as 24 horas, com zero onde não houve chegada.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.application.casos_de_uso import ObterRelatorio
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
SP = ZoneInfo("America/Sao_Paulo")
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
def dia0(relogio_fixo) -> datetime:
    """Meia-noite local (São Paulo) do dia seguinte ao relógio: tudo acontece depois de agora."""
    amanha = relogio_fixo.agora().astimezone(SP).date() + timedelta(days=1)
    return datetime.combine(amanha, time(0), tzinfo=SP)


def _a(dia: datetime, d: int, hora: int, minuto: int = 0, segundo: int = 0) -> datetime:
    """Instante local: ``d`` dias depois de ``dia`` às ``hora:minuto:segundo`` (São Paulo)."""
    base = (dia + timedelta(days=d)).date()
    return datetime.combine(base, time(hora, minuto, segundo), tzinfo=SP)


class Cenario:
    """Cria operações em instantes de chegada controlados (o relógio só anda para frente)."""

    def __init__(self, http: TestClient, relogio_fixo) -> None:
        self.http, self.relogio, self.n = http, relogio_fixo, 0

    def ir_para(self, instante: datetime) -> dict[str, str]:
        delta = instante - self.relogio.agora()
        assert delta >= timedelta(0), "o relógio do teste só anda para frente"
        self.relogio.avancar(delta)
        return {p: entrar(self.http, LOGINS[p]) for p in ("recepcao", "operador", "supervisor")}

    def chegar(self, instante: datetime) -> tuple[dict, dict[str, str]]:
        h = self.ir_para(instante)
        self.n += 1
        corpo = CHEGADA | {
            "placa": f"HR{self.n:03d}X",
            "motorista": {"nome": f"M{self.n}", "documento": f"doc{self.n}"},
        }
        r = self.http.post(BASE, json=corpo, headers=h["recepcao"])
        assert r.status_code == 201, r.text
        return r.json(), h

    def acao(self, op: dict, acao: str, papel: str, instante: datetime, **corpo) -> None:
        h = self.ir_para(instante)
        r = self.http.post(f"{BASE}/{op['id']}/{acao}", json=corpo or None, headers=h[papel])
        assert r.status_code in (200, 201), (acao, r.text)

    def relatorio(self, de: datetime, ate: datetime) -> dict:
        h = {"supervisor": entrar(self.http, LOGINS["supervisor"])}
        r = self.http.get(
            RELATORIO,
            params={"de": de.isoformat(), "ate": ate.isoformat()},
            headers=h["supervisor"],
        )
        assert r.status_code == 200, r.text
        return r.json()


@pytest.fixture
def c(http, relogio_fixo) -> Cenario:
    return Cenario(http, relogio_fixo)


def _por_hora(rel: dict) -> dict[int, int]:
    return {i["hora"]: i["chegadas"] for i in rel["chegadas_por_hora"]}


def _dia(dia0: datetime, d: int = 0) -> tuple[datetime, datetime]:
    return _a(dia0, d, 0), _a(dia0, d + 1, 0)


class TestChegadasPorHora:
    def test_chegadas_em_horas_diferentes(self, c, dia0):
        for h, m in [(8, 10), (9, 50), (14, 0)]:
            c.chegar(_a(dia0, 0, h, m))
        rel = c.relatorio(*_dia(dia0))
        assert {h: n for h, n in _por_hora(rel).items() if n} == {8: 1, 9: 1, 14: 1}

    def test_varias_chegadas_na_mesma_hora_somam(self, c, dia0):
        for m in (5, 20, 59):
            c.chegar(_a(dia0, 0, 10, m))
        rel = c.relatorio(*_dia(dia0))
        assert _por_hora(rel)[10] == 3
        assert sum(_por_hora(rel).values()) == 3

    def test_sempre_24_horas_em_ordem_com_zero_nas_sem_chegada(self, c, dia0):
        c.chegar(_a(dia0, 0, 7, 30))
        rel = c.relatorio(*_dia(dia0))
        assert [i["hora"] for i in rel["chegadas_por_hora"]] == list(range(24))
        assert [i["chegadas"] for i in rel["chegadas_por_hora"]] == [
            1 if h == 7 else 0 for h in range(24)
        ]

    def test_pico_unico(self, c, dia0):
        for h, m in [(8, 0), (8, 30), (8, 45), (12, 0), (12, 10)]:
            c.chegar(_a(dia0, 0, h, m))
        assert c.relatorio(*_dia(dia0))["horas_de_pico"] == [8]

    def test_empate_no_pico_traz_todas_as_horas_empatadas_em_ordem(self, c, dia0):
        for h, m in [(9, 0), (9, 40), (11, 0), (15, 5), (15, 6)]:
            c.chegar(_a(dia0, 0, h, m))
        rel = c.relatorio(*_dia(dia0))
        assert rel["horas_de_pico"] == [9, 15]
        assert _por_hora(rel)[11] == 1

    def test_periodo_de_um_unico_dia_ignora_chegadas_de_outros_dias(self, c, dia0):
        c.chegar(_a(dia0, 0, 8, 0))
        c.chegar(_a(dia0, 1, 8, 0))  # dia seguinte: fora do período consultado
        rel = c.relatorio(*_dia(dia0, 0))
        assert sum(_por_hora(rel).values()) == 1

    def test_periodo_de_varios_dias_soma_a_mesma_hora_dos_dias(self, c, dia0):
        c.chegar(_a(dia0, 0, 8, 10))
        c.chegar(_a(dia0, 0, 8, 50))
        c.chegar(_a(dia0, 1, 8, 5))
        c.chegar(_a(dia0, 1, 17, 0))
        c.chegar(_a(dia0, 2, 17, 30))
        rel = c.relatorio(_a(dia0, 0, 0), _a(dia0, 3, 0))
        assert {h: n for h, n in _por_hora(rel).items() if n} == {8: 3, 17: 2}
        assert rel["horas_de_pico"] == [8]

    def test_periodo_sem_chegadas_devolve_24_zeros_sem_pico(self, c, dia0):
        c.chegar(_a(dia0, 0, 8, 0))
        rel = c.relatorio(_a(dia0, 5, 0), _a(dia0, 6, 0))
        assert [i["chegadas"] for i in rel["chegadas_por_hora"]] == [0] * 24
        assert rel["horas_de_pico"] == []
        assert rel["fuso_horario"] == "America/Sao_Paulo"

    def test_limites_de_inclusivo_e_ate_exclusivo(self, c, dia0):
        c.chegar(_a(dia0, 0, 10, 0))  # exatamente em ``de``: entra
        c.chegar(_a(dia0, 0, 11, 0))  # exatamente em ``ate``: fica de fora
        rel = c.relatorio(_a(dia0, 0, 10, 0), _a(dia0, 0, 11, 0))
        assert {h: n for h, n in _por_hora(rel).items() if n} == {10: 1}
        # e o período seguinte, que começa em 11:00, pega a segunda e só ela
        rel2 = c.relatorio(_a(dia0, 0, 11, 0), _a(dia0, 0, 12, 0))
        assert {h: n for h, n in _por_hora(rel2).items() if n} == {11: 1}

    def test_hora_e_a_local_de_sao_paulo_nao_a_utc(self, c, dia0):
        # 23:30 em São Paulo = 02:30 UTC do dia seguinte; 00:00 local = 03:00 UTC.
        c.chegar(_a(dia0, 0, 23, 30))
        c.chegar(_a(dia0, 1, 0, 0))
        c.chegar(_a(dia0, 1, 0, 59, 59))
        rel = c.relatorio(_a(dia0, 0, 0), _a(dia0, 2, 0))
        assert {h: n for h, n in _por_hora(rel).items() if n} == {23: 1, 0: 2}
        assert _por_hora(rel)[2] == 0  # não é a hora UTC

    def test_virada_do_dia_local_respeita_o_periodo_em_sao_paulo(self, c, dia0):
        c.chegar(_a(dia0, 0, 23, 59, 59))
        c.chegar(_a(dia0, 1, 0, 0))
        so_primeiro_dia = c.relatorio(*_dia(dia0, 0))
        so_segundo_dia = c.relatorio(*_dia(dia0, 1))
        assert {h: n for h, n in _por_hora(so_primeiro_dia).items() if n} == {23: 1}
        assert {h: n for h, n in _por_hora(so_segundo_dia).items() if n} == {0: 1}

    def test_fuso_do_terminal_e_aplicado_uma_vez_no_banco(self, c, dia0, fabrica, relogio_fixo):
        instante = _a(dia0, 0, 23, 30)  # 02:30 UTC do dia seguinte
        c.chegar(instante)
        de, ate = _a(dia0, 0, 0), _a(dia0, 2, 0)
        em_sp = ObterRelatorio(fabrica, relogio_fixo, "America/Sao_Paulo").executar(de, ate)
        em_utc = ObterRelatorio(fabrica, relogio_fixo, "UTC").executar(de, ate)
        assert [i.hora for i in em_sp.chegadas_por_hora if i.chegadas] == [23]
        assert [i.hora for i in em_utc.chegadas_por_hora if i.chegadas] == [2]
        assert em_utc.fuso_horario == "UTC"
        # um terceiro fuso, com a hora esperada calculada pela mesma base de fusos (sem fixar data)
        em_ny = ObterRelatorio(fabrica, relogio_fixo, "America/New_York").executar(de, ate)
        esperada = instante.astimezone(ZoneInfo("America/New_York")).hour
        assert [i.hora for i in em_ny.chegadas_por_hora if i.chegadas] == [esperada]
        assert instante.astimezone(timezone.utc).hour == 2

    def test_inicio_e_liberacao_em_outra_hora_nao_distorcem_a_demanda(self, c, dia0):
        op, _ = c.chegar(_a(dia0, 0, 8, 15))
        c.acao(op, "yard-entry", "recepcao", _a(dia0, 0, 8, 20), vaga_id=V_COMUM)
        c.acao(op, "start", "operador", _a(dia0, 0, 11, 0))
        c.acao(op, "finish", "operador", _a(dia0, 0, 13, 0))
        c.acao(op, "release", "recepcao", _a(dia0, 0, 15, 0))
        rel = c.relatorio(*_dia(dia0))
        assert {h: n for h, n in _por_hora(rel).items() if n} == {8: 1}
        assert rel["finalizadas"] == 1  # liberada às 15h, mas a demanda é só a chegada das 8h

    def test_chegada_conta_mesmo_sem_liberacao_e_para_cancelada(self, c, dia0):
        ativa, _ = c.chegar(_a(dia0, 0, 9, 0))  # nunca avança
        cancelada, _ = c.chegar(_a(dia0, 0, 9, 30))
        c.acao(cancelada, "cancel", "recepcao", _a(dia0, 0, 10, 0), motivo="Desistiu")
        c.acao(cancelada, "release", "recepcao", _a(dia0, 0, 10, 5))
        rel = c.relatorio(*_dia(dia0))
        assert _por_hora(rel)[9] == 2 and ativa["id"] != cancelada["id"]
        assert rel["finalizadas"] == 1

    def test_outros_indicadores_continuam_na_resposta(self, c, dia0):
        c.chegar(_a(dia0, 0, 8, 0))
        rel = c.relatorio(*_dia(dia0))
        assert {
            "finalizadas", "concluidas", "canceladas", "caminhoes_atendidos", "interrupcoes",
            "ocorrencias_por_tipo", "maiores_esperas", "uso_de_equipamentos",
            "cargas_por_caracteristica",
        } <= set(rel)  # fmt: skip
