"""E6.3 · relatório: maiores esperas até o primeiro início e uso de equipamentos (PostgreSQL).

Os dois indicadores têm regras de período DIFERENTES de propósito:

- ``maiores_esperas`` segue a regra das médias: operações liberadas em ``[de, ate)``;
- ``uso_de_equipamentos`` soma a interseção das alocações com o período, não importa quando a
  operação foi liberada.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.application.casos_de_uso import ObterRelatorio
from app.core.tempo import RelogioFixo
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

BASE = "/api/v1/operations"
RELATORIO = "/api/v1/reports/summary"
V_COMUM = str(uid(11))
EQUIP_1, EQUIP_2 = uid(31), uid(32)  # "Empilhadeira 1", "Empilhadeira 2"
CHEGADA = {
    "transportadora": "Rota Sul",
    "descricao_carga": "Soja a granel",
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


# --- cenário ----------------------------------------------------------------------------------
def _placa(n: int) -> str:
    return f"TE{n:03d}X"


def _chegar(http, h, n: int, **extra) -> dict:
    corpo = (
        CHEGADA
        | {"placa": _placa(n), "motorista": {"nome": f"M{n}", "documento": f"doc{n}"}}
        | extra
    )
    r = http.post(BASE, json=corpo, headers=h["recepcao"])
    assert r.status_code == 201, r.text
    return r.json()


def _no_patio(http, h, n: int) -> dict:
    op = _chegar(http, h, n)
    r = http.post(f"{BASE}/{op['id']}/yard-entry", json={"vaga_id": V_COMUM}, headers=h["recepcao"])
    assert r.status_code == 200, r.text
    return r.json()


def _post(http, h, op: dict, acao: str, papel: str, **corpo) -> dict:
    r = http.post(f"{BASE}/{op['id']}/{acao}", json=corpo or None, headers=h[papel])
    assert r.status_code in (200, 201), (acao, r.text)
    return r.json()


def _ciclo(http, h, relogio_fixo, n: int, espera: int, operado: int = 10) -> dict:
    """Chegada -> pátio -> ``espera`` min -> início -> ``operado`` min -> fim -> liberação."""
    op = _no_patio(http, h, n)
    relogio_fixo.avancar(timedelta(minutes=espera))
    _post(http, h, op, "start", "operador")
    relogio_fixo.avancar(timedelta(minutes=operado))
    _post(http, h, op, "finish", "operador")
    _post(http, h, op, "release", "recepcao")
    return op


def _relatorio(http, h, de: datetime, ate: datetime) -> dict:
    r = http.get(
        RELATORIO, params={"de": de.isoformat(), "ate": ate.isoformat()}, headers=h["supervisor"]
    )
    assert r.status_code == 200, r.text
    return r.json()


def _uso(rel: dict) -> dict[str, dict]:
    return {u["nome"]: u for u in rel["uso_de_equipamentos"]}


# --- maiores esperas ---------------------------------------------------------------------------
class TestMaioresEsperas:
    def test_calculo_ordem_decrescente_e_dados_da_linha(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        for n, espera in enumerate((5, 30, 12)):
            _ciclo(http, h, relogio_fixo, n, espera)
        rel = _relatorio(http, h, inicio, relogio_fixo.agora() + timedelta(minutes=1))
        esperas = rel["maiores_esperas"]
        assert [e["espera_minutos"] for e in esperas] == [30.0, 12.0, 5.0]
        assert [e["placa"] for e in esperas] == [_placa(1), _placa(2), _placa(0)]
        primeira = esperas[0]
        assert set(primeira) == {
            "operacao_id", "placa", "transportadora", "chegada_em", "espera_minutos",
        }  # fmt: skip
        assert primeira["transportadora"] == "Rota Sul"
        UUID(primeira["operacao_id"])
        # a média existente continua a mesma e coerente com as linhas
        assert rel["espera_media_ate_inicio_minutos"] == pytest.approx((5 + 30 + 12) / 3, abs=0.1)

    def test_limite_de_dez(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        for n in range(12):
            _ciclo(http, h, relogio_fixo, n, espera=n + 1)
        rel = _relatorio(http, h, inicio, relogio_fixo.agora() + timedelta(minutes=1))
        assert rel["finalizadas"] == 12
        assert [e["espera_minutos"] for e in rel["maiores_esperas"]] == [
            float(m) for m in range(12, 2, -1)
        ]  # 12..3: as duas menores (1 e 2 min) ficam de fora

    def test_empate_prioriza_a_chegada_mais_antiga(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        antiga = _ciclo(http, h, relogio_fixo, 0, espera=20)
        mais_nova = _ciclo(http, h, relogio_fixo, 1, espera=20)
        rel = _relatorio(http, h, inicio, relogio_fixo.agora() + timedelta(minutes=1))
        assert [e["operacao_id"] for e in rel["maiores_esperas"]] == [antiga["id"], mais_nova["id"]]

    def test_mesma_placa_em_duas_operacoes_aparece_duas_vezes(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        a = _ciclo(http, h, relogio_fixo, 7, espera=15)
        b = _ciclo(http, h, relogio_fixo, 7, espera=25)
        rel = _relatorio(http, h, inicio, relogio_fixo.agora() + timedelta(minutes=1))
        assert [(e["operacao_id"], e["placa"]) for e in rel["maiores_esperas"]] == [
            (b["id"], _placa(7)),
            (a["id"], _placa(7)),
        ]

    def test_operacao_liberada_fora_do_periodo_nao_entra(self, http, h, relogio_fixo):
        _ciclo(http, h, relogio_fixo, 0, espera=40)  # liberada antes do período
        relogio_fixo.avancar(timedelta(minutes=5))
        inicio = relogio_fixo.agora()
        _ciclo(http, h, relogio_fixo, 1, espera=8)
        fim = relogio_fixo.agora() + timedelta(minutes=1)
        rel = _relatorio(http, h, inicio, fim)
        assert [e["placa"] for e in rel["maiores_esperas"]] == [_placa(1)]
        # e uma operação liberada DEPOIS do período também fica de fora
        _ciclo(http, h, relogio_fixo, 2, espera=50)
        rel = _relatorio(http, h, inicio, fim)
        assert [e["placa"] for e in rel["maiores_esperas"]] == [_placa(1)]

    def test_cancelada_que_nunca_iniciou_nao_entra_mas_conta_como_cancelada(
        self, http, h, relogio_fixo
    ):
        inicio = relogio_fixo.agora()
        nunca = _no_patio(http, h, 0)
        relogio_fixo.avancar(timedelta(minutes=45))
        _post(http, h, nunca, "cancel", "recepcao", motivo="Desistiu")
        _post(http, h, nunca, "release", "recepcao")
        rel = _relatorio(http, h, inicio, relogio_fixo.agora() + timedelta(minutes=1))
        assert (rel["finalizadas"], rel["canceladas"]) == (1, 1)
        assert rel["maiores_esperas"] == []
        assert rel["espera_media_ate_inicio_minutos"] is None

    def test_iniciou_foi_interrompida_e_cancelada_depois_entra_pelo_primeiro_inicio(
        self, http, h, relogio_fixo
    ):
        inicio = relogio_fixo.agora()
        op = _no_patio(http, h, 0)
        relogio_fixo.avancar(timedelta(minutes=18))
        _post(http, h, op, "start", "operador")
        relogio_fixo.avancar(timedelta(minutes=5))
        _post(http, h, op, "interrupt", "operador", descricao="Chuva")
        relogio_fixo.avancar(timedelta(minutes=60))  # espera depois da interrupção: não conta
        _post(http, h, op, "cancel", "recepcao", motivo="Desistiu")
        _post(http, h, op, "release", "recepcao")
        rel = _relatorio(http, h, inicio, relogio_fixo.agora() + timedelta(minutes=1))
        assert (rel["finalizadas"], rel["canceladas"]) == (1, 1)
        assert [(e["operacao_id"], e["espera_minutos"]) for e in rel["maiores_esperas"]] == [
            (op["id"], 18.0)
        ]

    def test_ainda_nao_iniciada_ou_nao_liberada_nao_entra(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        _ciclo(http, h, relogio_fixo, 0, espera=9)  # a única liberada
        aguardando = _chegar(http, h, 1)  # chegou, ainda sem iniciar
        relogio_fixo.avancar(timedelta(minutes=90))
        em_andamento = _no_patio(http, h, 2)
        relogio_fixo.avancar(timedelta(minutes=40))
        _post(http, h, em_andamento, "start", "operador")  # iniciou, não foi liberada
        assert aguardando["id"] != em_andamento["id"]
        rel = _relatorio(http, h, inicio, relogio_fixo.agora() + timedelta(minutes=1))
        assert [e["placa"] for e in rel["maiores_esperas"]] == [_placa(0)]

    def test_interrupcoes_e_reinicios_nao_somam_espera(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        op = _no_patio(http, h, 0)
        relogio_fixo.avancar(timedelta(minutes=12))
        _post(http, h, op, "start", "operador")
        relogio_fixo.avancar(timedelta(minutes=5))
        _post(http, h, op, "interrupt", "operador", descricao="Chuva")
        relogio_fixo.avancar(timedelta(minutes=30))  # espera depois da interrupção: não conta
        _post(http, h, op, "start", "operador")  # reinício: não é novo "primeiro início"
        relogio_fixo.avancar(timedelta(minutes=10))
        _post(http, h, op, "finish", "operador")
        _post(http, h, op, "release", "recepcao")
        rel = _relatorio(http, h, inicio, relogio_fixo.agora() + timedelta(minutes=1))
        assert [(e["operacao_id"], e["espera_minutos"]) for e in rel["maiores_esperas"]] == [
            (op["id"], 12.0)
        ]

    def test_periodo_pela_liberacao_de_inclusivo_e_ate_exclusivo(self, http, h, relogio_fixo):
        _ciclo(http, h, relogio_fixo, 0, espera=7)
        liberada_em = relogio_fixo.agora()  # o relógio é fixo: este é o instante da liberação
        hora = timedelta(hours=1)
        com_de_igual = _relatorio(http, h, liberada_em, liberada_em + hora)
        assert [e["espera_minutos"] for e in com_de_igual["maiores_esperas"]] == [7.0]
        com_ate_igual = _relatorio(http, h, liberada_em - hora, liberada_em)
        assert com_ate_igual["maiores_esperas"] == [] and com_ate_igual["finalizadas"] == 0

    def test_sem_operacoes_a_lista_e_vazia(self, http, h, relogio_fixo):
        agora = relogio_fixo.agora()
        rel = _relatorio(http, h, agora - timedelta(days=1), agora)
        assert rel["maiores_esperas"] == []
        assert rel["finalizadas"] == 0 and rel["espera_media_ate_inicio_minutos"] is None


# --- uso de equipamentos -----------------------------------------------------------------------
class TestUsoDeEquipamentosPeloFluxo:
    def test_alocacao_encerrada_e_equipamento_sem_uso_na_lista(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        _ciclo(http, h, relogio_fixo, 0, espera=3, operado=30)
        rel = _relatorio(http, h, inicio, relogio_fixo.agora() + timedelta(minutes=1))
        assert {u["nome"] for u in rel["uso_de_equipamentos"]} == {
            "Empilhadeira 1",
            "Empilhadeira 2",
        }
        u1, u2 = rel["uso_de_equipamentos"]  # o usado vem primeiro (mais tempo)
        assert (u1["tempo_de_uso_minutos"], u1["operacoes_atendidas"]) == (30.0, 1)
        assert (u2["tempo_de_uso_minutos"], u2["operacoes_atendidas"]) == (0.0, 0)
        assert set(u1) == {"equipamento_id", "nome", "tempo_de_uso_minutos", "operacoes_atendidas"}

    def test_interrupcao_e_retomada_somam_os_trechos_e_contam_uma_operacao(
        self, http, h, relogio_fixo, engine
    ):
        inicio = relogio_fixo.agora()
        op = _no_patio(http, h, 0)
        usado = _post(http, h, op, "start", "operador")["equipamento"]["nome"]
        relogio_fixo.avancar(timedelta(minutes=10))
        _post(http, h, op, "interrupt", "operador", descricao="Pausa")
        relogio_fixo.avancar(timedelta(minutes=5))  # parada: o equipamento está liberado
        _post(http, h, op, "start", "operador")
        relogio_fixo.avancar(timedelta(minutes=20))
        _post(http, h, op, "finish", "operador")
        assert consultar(
            engine, "SELECT count(*) FROM alocacao WHERE equipamento_id IS NOT NULL"
        ) == [(2,)]
        rel = _relatorio(http, h, inicio, relogio_fixo.agora() + timedelta(minutes=1))
        uso = _uso(rel)[usado]
        assert (uso["tempo_de_uso_minutos"], uso["operacoes_atendidas"]) == (30.0, 1)

    def test_equipamento_quebrado_encerra_a_alocacao_e_continua_listado(
        self, http, h, relogio_fixo
    ):
        inicio = relogio_fixo.agora()
        op = _no_patio(http, h, 0)
        quebrado = _post(http, h, op, "start", "operador")["equipamento"]["nome"]
        relogio_fixo.avancar(timedelta(minutes=10))
        _post(http, h, op, "interrupt", "operador", descricao="Quebrou", equipamento_quebrado=True)
        relogio_fixo.avancar(timedelta(minutes=5))
        outro = _post(http, h, op, "start", "operador")["equipamento"]["nome"]  # retoma com o outro
        assert outro != quebrado
        relogio_fixo.avancar(timedelta(minutes=20))
        _post(http, h, op, "finish", "operador")
        rel = _relatorio(http, h, inicio, relogio_fixo.agora() + timedelta(minutes=1))
        uso = _uso(rel)
        assert uso[quebrado]["tempo_de_uso_minutos"] == 10.0  # até a quebra
        assert uso[outro]["tempo_de_uso_minutos"] == 20.0
        assert uso[quebrado]["operacoes_atendidas"] == uso[outro]["operacoes_atendidas"] == 1
        assert [u["nome"] for u in rel["uso_de_equipamentos"]] == [outro, quebrado]
        # o equipamento em manutenção segue na lista

    def test_alocacao_aberta_conta_ate_agora_e_nunca_alem_do_fim_do_periodo(
        self, http, h, relogio_fixo
    ):
        inicio = relogio_fixo.agora()
        op = _no_patio(http, h, 0)
        usado = _post(http, h, op, "start", "operador")["equipamento"]["nome"]
        relogio_fixo.avancar(timedelta(minutes=15))  # segue em operação
        rel = _relatorio(http, h, inicio - timedelta(hours=1), inicio + timedelta(hours=1))
        assert _uso(rel)[usado]["tempo_de_uso_minutos"] == 15.0
        corte = _relatorio(http, h, inicio, inicio + timedelta(minutes=5))
        assert _uso(corte)[usado]["tempo_de_uso_minutos"] == 5.0

    def test_periodo_sem_alocacoes_lista_todos_com_zero(self, http, h, relogio_fixo):
        _ciclo(http, h, relogio_fixo, 0, espera=3, operado=30)
        depois = relogio_fixo.agora() + timedelta(days=1)
        rel = _relatorio(http, h, depois, depois + timedelta(hours=1))
        linhas = [
            (u["nome"], u["tempo_de_uso_minutos"], u["operacoes_atendidas"])
            for u in rel["uso_de_equipamentos"]
        ]
        assert linhas == [("Empilhadeira 1", 0.0, 0), ("Empilhadeira 2", 0.0, 0)]

    def test_criterio_de_periodo_difere_do_das_operacoes_liberadas(self, http, h, relogio_fixo):
        """Equipamento usado no período, operação liberada só depois: uso conta, operação não."""
        inicio = relogio_fixo.agora()
        op = _no_patio(http, h, 0)
        usado = _post(http, h, op, "start", "operador")["equipamento"]["nome"]
        relogio_fixo.avancar(timedelta(minutes=30))
        _post(http, h, op, "finish", "operador")
        fim_do_periodo = relogio_fixo.agora() + timedelta(minutes=1)
        relogio_fixo.avancar(timedelta(hours=2))
        _post(http, h, op, "release", "recepcao")
        rel = _relatorio(http, h, inicio, fim_do_periodo)
        assert rel["finalizadas"] == 0 and rel["maiores_esperas"] == []
        assert _uso(rel)[usado]["tempo_de_uso_minutos"] == 30.0


class TestUsoDeEquipamentosPorIntervalo:
    """Interseção exata com o período, com alocações gravadas em instantes escolhidos."""

    # (início, fim) da alocação, em minutos a partir do início do período, e "agora" do relatório.
    # O período tem 120 min. ``fim=None`` é alocação ainda aberta.
    CASOS = {
        "dentro": (10, 40, 500, 30.0, 1),
        "comeca antes e termina dentro": (-20, 15, 500, 15.0, 1),
        "comeca dentro e termina depois": (100, 150, 500, 20.0, 1),
        "atravessa o periodo": (-60, 180, 500, 120.0, 1),
        "totalmente antes": (-120, -60, 500, 0.0, 0),
        "totalmente depois": (130, 160, 500, 0.0, 0),
        "termina exatamente em de": (-30, 0, 500, 0.0, 0),
        "comeca exatamente em ate": (120, 140, 500, 0.0, 0),
        "instante dentro": (50, 50, 500, 0.0, 1),
        "instante em de": (0, 0, 500, 0.0, 1),
        "instante em ate": (120, 120, 500, 0.0, 0),
        "aberta ate agora": (30, None, 50, 20.0, 1),
        "aberta limitada pelo fim": (100, None, 500, 20.0, 1),
        "aberta comecou antes": (-60, None, 30, 30.0, 1),
        "aberta depois do periodo": (130, None, 500, 0.0, 0),
    }

    @pytest.fixture
    def periodo(self, relogio_fixo) -> tuple[datetime, datetime]:
        de = relogio_fixo.agora() + timedelta(hours=1)
        return de, de + timedelta(minutes=120)

    @staticmethod
    def _alocar(engine: Engine, operacao_id: str, equip: UUID, ini: datetime, fim: datetime | None):
        with engine.begin() as c:
            c.execute(
                text(
                    "INSERT INTO alocacao (id, operacao_id, equipamento_id,"
                    " alocada_em, liberada_em)"
                    " VALUES (:id, :o, :e, :a, :l)"
                ),
                {"id": uuid4(), "o": operacao_id, "e": equip, "a": ini, "l": fim},
            )

    @pytest.mark.parametrize("nome", list(CASOS))
    def test_interseccao(self, nome, http, h, fabrica, engine, periodo):
        ini_m, fim_m, agora_m, minutos, operacoes = self.CASOS[nome]
        de, ate = periodo
        op = _chegar(http, h, 0)
        self._alocar(
            engine,
            op["id"],
            EQUIP_1,
            de + timedelta(minutes=ini_m),
            None if fim_m is None else de + timedelta(minutes=fim_m),
        )
        rel = ObterRelatorio(fabrica, RelogioFixo(de + timedelta(minutes=agora_m))).executar(
            de, ate
        )
        uso = {u.nome: u for u in rel.uso_de_equipamentos}
        assert uso["Empilhadeira 1"].tempo_de_uso_minutos == minutos
        assert uso["Empilhadeira 1"].operacoes_atendidas == operacoes
        assert uso["Empilhadeira 2"].tempo_de_uso_minutos == 0.0  # sem uso, mas listado

    def test_varias_alocacoes_da_mesma_operacao_contam_uma_so_vez(
        self, http, h, fabrica, engine, periodo
    ):
        de, ate = periodo
        a, b = _chegar(http, h, 0), _chegar(http, h, 1)
        trechos = [(a, 0, 10), (a, 20, 35), (b, 40, 45)]
        for op, ini, fim in trechos:
            self._alocar(
                engine, op["id"], EQUIP_1, de + timedelta(minutes=ini), de + timedelta(minutes=fim)
            )
        rel = ObterRelatorio(fabrica, RelogioFixo(ate + timedelta(hours=1))).executar(de, ate)
        uso = {u.nome: u for u in rel.uso_de_equipamentos}["Empilhadeira 1"]
        assert (uso.tempo_de_uso_minutos, uso.operacoes_atendidas) == (30.0, 2)

    def test_ordena_pelo_tempo_e_desempata_pelo_nome(self, http, h, fabrica, engine, periodo):
        de, ate = periodo
        op = _chegar(http, h, 0)
        agora = RelogioFixo(ate + timedelta(hours=1))
        vazio = ObterRelatorio(fabrica, agora).executar(de, ate)
        assert [u.nome for u in vazio.uso_de_equipamentos] == ["Empilhadeira 1", "Empilhadeira 2"]
        self._alocar(
            engine, op["id"], EQUIP_2, de + timedelta(minutes=5), de + timedelta(minutes=25)
        )
        rel = ObterRelatorio(fabrica, agora).executar(de, ate)
        assert [(u.nome, u.tempo_de_uso_minutos) for u in rel.uso_de_equipamentos] == [
            ("Empilhadeira 2", 20.0),
            ("Empilhadeira 1", 0.0),
        ]


# --- contrato da resposta ----------------------------------------------------------------------
class TestRespostaDoRelatorio:
    def test_campos_antigos_preservados_e_novos_presentes(self, http, h, relogio_fixo):
        agora = relogio_fixo.agora()
        rel = _relatorio(http, h, agora - timedelta(days=1), agora)
        assert {
            "de", "ate", "finalizadas", "concluidas", "canceladas", "tempo_medio_operado_minutos",
            "espera_media_ate_inicio_minutos", "ocorrencias_por_tipo", "interrupcoes",
            "maiores_esperas", "uso_de_equipamentos",
        } <= set(rel)  # fmt: skip
        assert len(rel["uso_de_equipamentos"]) == 2  # todos os equipamentos, mesmo sem uso
        assert all(u["tempo_de_uso_minutos"] == 0 for u in rel["uso_de_equipamentos"])

    def test_continua_exigindo_login(self, http):
        assert http.get(RELATORIO).status_code == 401
