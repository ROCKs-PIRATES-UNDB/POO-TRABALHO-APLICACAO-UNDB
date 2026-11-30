"""F4.5 · relatório: caminhões que mais esperaram (ranking por placa; HTTP -> PostgreSQL).

Período por CHEGADA (``[de, ate)``), qualquer estado atual. Espera de cada operação = chegada até o
PRIMEIRO início (cancelada antes de iniciar: até o cancelamento; ainda sem iniciar: até agora); a
do caminhão é a soma das suas operações do período. Ordem: total desc., empate pela placa; Top 10.
O ranking por operação (``maiores_esperas``) é outro indicador e não muda.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.application.casos_de_uso.consultas import (
    ObterRelatorio,
    espera_ate_o_primeiro_inicio,
    instante_do_cancelamento,
)
from app.domain.tipos import EstadoCaminhao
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
MIN = timedelta(minutes=1)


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
    amanha = relogio_fixo.agora().astimezone(SP).date() + timedelta(days=1)
    return datetime.combine(amanha, time(0), tzinfo=SP)


class Cenario:
    """Monta operações em instantes controlados (o relógio só anda para frente)."""

    def __init__(self, http: TestClient, relogio_fixo, dia0: datetime) -> None:
        self.http, self.relogio, self.dia0, self.n = http, relogio_fixo, dia0, 0

    def em(self, minutos: float) -> datetime:
        """Instante ``minutos`` depois da meia-noite local do dia 0."""
        return self.dia0 + timedelta(minutes=minutos)

    def ir_para(self, instante: datetime) -> dict[str, str]:
        delta = instante - self.relogio.agora()
        assert delta >= timedelta(0), "o relógio do teste só anda para frente"
        self.relogio.avancar(delta)
        return {p: entrar(self.http, LOGINS[p]) for p in ("recepcao", "operador", "supervisor")}

    def chegar(self, minuto: float, placa: str | None = None) -> dict:
        h = self.ir_para(self.em(minuto))
        self.n += 1
        corpo = CHEGADA | {
            "placa": placa or f"ES{self.n:03d}X",
            "motorista": {"nome": f"M{self.n}", "documento": f"doc{self.n}"},
        }
        r = self.http.post(BASE, json=corpo, headers=h["recepcao"])
        assert r.status_code == 201, r.text
        return r.json()

    def acao(self, op: dict, acao: str, papel: str, minuto: float, **corpo) -> None:
        h = self.ir_para(self.em(minuto))
        r = self.http.post(f"{BASE}/{op['id']}/{acao}", json=corpo or None, headers=h[papel])
        assert r.status_code in (200, 201), (acao, r.text)

    def concluida(self, placa: str | None, chegada: float, espera: float) -> dict:
        """Chega em ``chegada`` e inicia ``espera`` min depois; termina e é liberada."""
        op = self.chegar(chegada, placa)
        self.acao(op, "yard-entry", "recepcao", chegada + 0.5, vaga_id=V_COMUM)
        self.acao(op, "start", "operador", chegada + espera)
        self.acao(op, "finish", "operador", chegada + espera + 10)
        self.acao(op, "release", "recepcao", chegada + espera + 11)
        return op

    def relatorio(self, de: datetime, ate: datetime) -> dict:
        h = entrar(self.http, LOGINS["supervisor"])
        r = self.http.get(
            RELATORIO, params={"de": de.isoformat(), "ate": ate.isoformat()}, headers=h
        )
        assert r.status_code == 200, r.text
        return r.json()

    def dia(self) -> dict:
        return self.relatorio(self.em(0), self.em(24 * 60))


@pytest.fixture
def c(http, relogio_fixo, dia0) -> Cenario:
    return Cenario(http, relogio_fixo, dia0)


def _linhas(rel: dict) -> list[tuple[str, float, int, float]]:
    return [
        (i["placa"], i["espera_total_minutos"], i["operacoes"], i["maior_espera_minutos"])
        for i in rel["caminhoes_que_mais_esperaram"]
    ]


H = 60  # uma hora, em minutos; separa as operações do cenário


class TestAgregacaoPorPlaca:
    def test_uma_placa_com_uma_operacao(self, c):
        c.concluida("AAA1A11", 8 * H, 20)
        assert _linhas(c.dia()) == [("AAA1A11", 20.0, 1, 20.0)]

    def test_uma_placa_com_varias_operacoes_soma_as_esperas(self, c):
        for i, espera in enumerate((20, 30, 10)):
            c.concluida("BBB1B22", (8 + 2 * i) * H, espera)
        assert _linhas(c.dia()) == [("BBB1B22", 60.0, 3, 30.0)]

    def test_placas_distintas_nao_se_consolidam(self, c):
        c.concluida("CCC1C11", 8 * H, 15)
        c.concluida("DDD1D22", 10 * H, 25)
        assert _linhas(c.dia()) == [("DDD1D22", 25.0, 1, 25.0), ("CCC1C11", 15.0, 1, 15.0)]

    def test_placas_equivalentes_viram_uma_so_linha(self, c):
        c.concluida("abc-1d23", 8 * H, 10)
        c.concluida(" ABC 1D23 ", 10 * H, 5)
        assert _linhas(c.dia()) == [("ABC1D23", 15.0, 2, 10.0)]

    def test_ordem_decrescente_pela_espera_total(self, c):
        for i, (placa, espera) in enumerate([("EEE1E11", 10), ("FFF1F22", 50), ("GGG1G33", 30)]):
            c.concluida(placa, (8 + 2 * i) * H, espera)
        assert [p for p, *_ in _linhas(c.dia())] == ["FFF1F22", "GGG1G33", "EEE1E11"]

    def test_limita_ao_top_10(self, c):
        for i in range(12):
            c.concluida(f"TOP{i:02d}A1", (1 + i) * H, i + 1)  # esperas 1..12
        linhas = _linhas(c.dia())
        assert len(linhas) == 10
        assert [t for _, t, *_ in linhas] == [float(n) for n in range(12, 2, -1)]
        assert len({p for p, *_ in linhas}) == 10  # sem placa duplicada

    def test_menos_de_10_caminhoes_elegiveis(self, c):
        for i in range(3):
            c.concluida(f"FEW{i}A1A", (1 + i) * H, 5 + i)
        assert len(_linhas(c.dia())) == 3

    def test_empate_no_total_desempata_pela_placa_sem_distorcer_a_classificacao(self, c):
        c.concluida("ZZZ1Z99", 1 * H, 30)  # total 30 (uma operação)
        c.concluida("AAA2A11", 3 * H, 15)  # total 30 (duas de 15)
        c.concluida("AAA2A11", 5 * H, 15)
        c.concluida("MMM1M11", 7 * H, 31)  # total maior: vem primeiro
        c.concluida("BBB2B11", 9 * H, 29)  # menor total, ainda que...
        c.concluida("CCC2C11", 11 * H, 1)
        c.concluida("CCC2C11", 13 * H, 1)
        c.concluida("CCC2C11", 15 * H, 1)  # ...mais operações não ajudam
        assert [p for p, *_ in _linhas(c.dia())] == [
            "MMM1M11", "AAA2A11", "ZZZ1Z99", "BBB2B11", "CCC2C11",
        ]  # fmt: skip


class TestEsperaPorSituacao:
    def test_operacao_finalizada(self, c):
        op = c.concluida("FIN1A11", 8 * H, 12)
        assert c.dia()["caminhoes_que_mais_esperaram"][0]["espera_total_minutos"] == 12.0
        assert op["id"]

    def test_cancelada_depois_do_primeiro_inicio_espera_termina_no_inicio(self, c):
        op = c.chegar(8 * H, "CAN1A11")
        c.acao(op, "yard-entry", "recepcao", 8 * H + 1, vaga_id=V_COMUM)
        c.acao(op, "start", "operador", 8 * H + 15)
        c.acao(op, "interrupt", "operador", 9 * H, descricao="Chuva")
        c.acao(op, "cancel", "recepcao", 10 * H, motivo="Desistiu")  # 105 min após o início
        c.acao(op, "release", "recepcao", 10 * H + 5)
        assert _linhas(c.dia()) == [("CAN1A11", 15.0, 1, 15.0)]

    def test_cancelada_antes_de_iniciar_vai_ate_o_cancelamento(self, c):
        op = c.chegar(9 * H, "CAN2B22")
        c.acao(op, "cancel", "recepcao", 9 * H + 40, motivo="Desistiu")
        c.acao(op, "release", "recepcao", 9 * H + 45)
        rel = c.dia()
        assert _linhas(rel) == [("CAN2B22", 40.0, 1, 40.0)]
        assert rel["maiores_esperas"] == []  # o ranking por operação continua a excluí-la
        assert rel["operacoes_sem_espera_medida"] == 0
        assert rel["operacoes_sem_placa_valida"] == 0

    def test_ativa_que_ainda_nao_iniciou_espera_ate_agora(self, c):
        c.chegar(9 * H, "ATV1A11")
        c.ir_para(c.em(10 * H + 30))
        assert _linhas(c.dia()) == [("ATV1A11", 90.0, 1, 90.0)]

    def test_interrupcoes_e_reinicios_nao_acumulam_espera(self, c):
        op = c.chegar(8 * H, "INT1A11")
        c.acao(op, "yard-entry", "recepcao", 8 * H + 1, vaga_id=V_COMUM)
        c.acao(op, "start", "operador", 8 * H + 20)
        c.acao(op, "interrupt", "operador", 9 * H, descricao="Chuva")
        c.acao(op, "start", "operador", 11 * H)  # retomada
        c.acao(op, "finish", "operador", 12 * H)
        c.acao(op, "release", "recepcao", 12 * H + 5)
        assert _linhas(c.dia()) == [("INT1A11", 20.0, 1, 20.0)]


class TestPeriodo:
    def test_periodo_sem_caminhoes_elegiveis(self, c):
        c.concluida("VAZ1A11", 8 * H, 10)
        rel = c.relatorio(c.em(48 * H), c.em(49 * H))
        assert rel["caminhoes_que_mais_esperaram"] == []
        assert rel["operacoes_sem_espera_medida"] == 0

    def test_de_inclusivo_e_ate_exclusivo(self, c):
        c.concluida("LIM1A11", 10 * H, 5)  # chega exatamente em ``de``
        c.concluida("LIM2B22", 11 * H, 7)  # chega exatamente em ``ate``
        rel = c.relatorio(c.em(10 * H), c.em(11 * H))
        assert [p for p, *_ in _linhas(rel)] == ["LIM1A11"]
        seguinte = c.relatorio(c.em(11 * H), c.em(12 * H))
        assert [p for p, *_ in _linhas(seguinte)] == ["LIM2B22"]

    def test_operacoes_de_fora_do_periodo_nao_entram_na_soma(self, c):
        c.concluida("SOM1A11", 8 * H, 10)  # fora (antes)
        c.concluida("SOM1A11", 12 * H, 20)  # dentro
        c.concluida("SOM1A11", 16 * H, 40)  # fora (depois)
        rel = c.relatorio(c.em(11 * H), c.em(14 * H))
        assert _linhas(rel) == [("SOM1A11", 20.0, 1, 20.0)]

    def test_o_periodo_e_o_da_chegada_nao_o_da_liberacao(self, c):
        c.concluida("CHE1A11", 22 * H, 10)  # chega no dia 0, é liberada só às 22:21
        c.relatorio(c.em(0), c.em(24 * H))
        op = c.chegar(23 * H + 30, "CHE2B22")
        c.acao(op, "yard-entry", "recepcao", 23 * H + 31, vaga_id=V_COMUM)
        c.acao(op, "start", "operador", 23 * H + 50)
        c.acao(op, "finish", "operador", 24 * H + 30)
        c.acao(op, "release", "recepcao", 24 * H + 40)  # liberada no dia seguinte
        assert [p for p, *_ in _linhas(c.dia())] == ["CHE2B22", "CHE1A11"]


class TestRankingPorOperacaoIntacto:
    def test_maiores_esperas_segue_por_operacao_e_so_das_liberadas_que_iniciaram(self, c):
        c.concluida("OPE1A11", 8 * H, 10)
        c.concluida("OPE1A11", 10 * H, 30)
        c.concluida("OPE2B22", 12 * H, 20)
        rel = c.dia()
        assert [(i["placa"], i["espera_minutos"]) for i in rel["maiores_esperas"]] == [
            ("OPE1A11", 30.0),
            ("OPE2B22", 20.0),
            ("OPE1A11", 10.0),
        ]
        assert _linhas(rel)[0] == ("OPE1A11", 40.0, 2, 30.0)  # e o novo ranking soma por placa


def _op(**campos) -> SimpleNamespace:
    base = {
        "chegada_em": datetime(2030, 1, 1, 8, 0, tzinfo=SP),
        "iniciada_em": None,
        "cancelada": False,
        "estado": EstadoCaminhao.AGUARDANDO_ENTRADA,
        "historico": [],
        "caminhao": SimpleNamespace(placa="UNI1A11"),
    }
    return SimpleNamespace(**(base | campos))


class TestSemDadoConfiavel:
    AGORA = datetime(2030, 1, 1, 20, 0, tzinfo=SP)

    def test_cancelamento_sem_evento_temporal_nao_inventa_duracao_nem_usa_agora(self):
        op = _op(cancelada=True, estado=EstadoCaminhao.FINALIZADO, historico=[])
        assert instante_do_cancelamento(op) is None
        assert espera_ate_o_primeiro_inicio(op, self.AGORA) is None
        caminhoes, sem_medida, sem_placa = ObterRelatorio._caminhoes_que_mais_esperaram(
            [op], self.AGORA
        )
        assert caminhoes == () and (sem_medida, sem_placa) == (1, 0)

    def test_dado_incoerente_conta_como_espera_nao_medida(self):
        op = _op(estado=EstadoCaminhao.FINALIZADO)  # liberada sem iniciar nem cancelar
        _, sem_medida, sem_placa = ObterRelatorio._caminhoes_que_mais_esperaram([op], self.AGORA)
        assert (sem_medida, sem_placa) == (1, 0)

    def test_espera_nao_medida_com_placa_invalida_conta_so_como_espera_nao_medida(self):
        op = _op(
            cancelada=True,
            estado=EstadoCaminhao.FINALIZADO,
            caminhao=SimpleNamespace(placa="!!"),
        )
        _, sem_medida, sem_placa = ObterRelatorio._caminhoes_que_mais_esperaram([op], self.AGORA)
        assert (sem_medida, sem_placa) == (1, 0)  # contagens exclusivas

    def test_cancelamento_com_evento_usa_o_ultimo_para_aguardando_liberacao(self):
        evento = SimpleNamespace(
            estado_novo=EstadoCaminhao.AGUARDANDO_LIBERACAO,
            ocorrido_em=datetime(2030, 1, 1, 8, 25, tzinfo=SP),
        )
        op = _op(cancelada=True, estado=EstadoCaminhao.FINALIZADO, historico=[evento])
        assert espera_ate_o_primeiro_inicio(op, self.AGORA) == 25 * MIN

    @pytest.mark.parametrize("placa", ["", "   ", "!!", "ABCDEFGH1", "1234567"])
    def test_placa_ausente_ou_invalida_nao_e_espera_nao_medida(self, placa):
        validas = [_op(iniciada_em=datetime(2030, 1, 1, 8, 10, tzinfo=SP))]
        invalida = _op(
            iniciada_em=datetime(2030, 1, 1, 8, 30, tzinfo=SP),
            caminhao=SimpleNamespace(placa=placa),
        )
        caminhoes, sem_medida, sem_placa = ObterRelatorio._caminhoes_que_mais_esperaram(
            [*validas, invalida], self.AGORA
        )
        assert [(x.placa, x.espera_total_minutos) for x in caminhoes] == [("UNI1A11", 10.0)]
        # a espera da operação É mensurável: não entra em "sem espera medida", só em "sem placa"
        assert (sem_medida, sem_placa) == (0, 1)
