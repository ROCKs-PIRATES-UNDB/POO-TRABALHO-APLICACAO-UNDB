"""RF09 · contagem leve de liberadas (``GET /reports/finalized-count``) em paridade com o relatório.

A contagem tem de ser IGUAL a ``finalizadas`` de ``GET /reports/summary`` para o mesmo período:
operações ``FINALIZADO`` (concluídas e canceladas) com a liberação, o evento que levou a
``FINALIZADO``, em ``[de, ate)`` (início inclusivo, fim exclusivo). Cada cenário confere o número
exato esperado E a igualdade com o relatório (PostgreSQL).
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from app.application.casos_de_uso import ObterFinalizadasNoPeriodo, ObterRelatorio
from app.application.casos_de_uso.consultas import liberada_em, placa_canonica
from app.domain.fluxo import TRANSICOES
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
CONTAGEM = "/api/v1/reports/finalized-count"
RELATORIO = "/api/v1/reports/summary"
V_COMUM = str(uid(11))
MICRO = timedelta(microseconds=1)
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


def _chegar(http, h, n: int) -> dict:
    corpo = CHEGADA | {
        "placa": f"FN{n:03d}X",
        "motorista": {"nome": f"M{n}", "documento": f"doc{n}"},
    }
    r = http.post(BASE, json=corpo, headers=h["recepcao"])
    assert r.status_code == 201, r.text
    return r.json()


def _post(http, h, op: dict, acao: str, papel: str, **corpo) -> None:
    r = http.post(f"{BASE}/{op['id']}/{acao}", json=corpo or None, headers=h[papel])
    assert r.status_code in (200, 201), (acao, r.text)


def _ativa(http, h, n: int) -> dict:
    """Só a chegada: segue ativa (não liberada) e não ocupa a vaga dos demais cenários."""
    return _chegar(http, h, n)


def _concluida(http, h, relogio_fixo, n: int) -> dict:
    """Chegada -> pátio -> início -> fim -> liberação (concluída normalmente)."""
    op = _chegar(http, h, n)
    _post(http, h, op, "yard-entry", "recepcao", vaga_id=V_COMUM)
    relogio_fixo.avancar(timedelta(minutes=5))
    _post(http, h, op, "start", "operador")
    relogio_fixo.avancar(timedelta(minutes=10))
    _post(http, h, op, "finish", "operador")
    _post(http, h, op, "release", "recepcao")
    return op


def _cancelada_antes_do_inicio(http, h, n: int) -> dict:
    op = _chegar(http, h, n)
    _post(http, h, op, "cancel", "recepcao", motivo="Desistiu")
    _post(http, h, op, "release", "recepcao")
    return op


def _cancelada_apos_o_inicio(http, h, relogio_fixo, n: int) -> dict:
    op = _chegar(http, h, n)
    _post(http, h, op, "yard-entry", "recepcao", vaga_id=V_COMUM)
    relogio_fixo.avancar(timedelta(minutes=5))
    _post(http, h, op, "start", "operador")
    relogio_fixo.avancar(timedelta(minutes=5))
    _post(http, h, op, "interrupt", "operador", descricao="Chuva")
    _post(http, h, op, "cancel", "recepcao", motivo="Desistiu")
    _post(http, h, op, "release", "recepcao")
    return op


def _instante(texto: str) -> datetime:
    return datetime.fromisoformat(texto.replace("Z", "+00:00"))


def _eventos_de_finalizacao(http, h, op: dict) -> list[dict]:
    r = http.get(f"{BASE}/{op['id']}", headers=h["supervisor"])
    assert r.status_code == 200, r.text
    return [e for e in r.json()["historico"] if e["estado_novo"] == "FINALIZADO"]


def _liberada_em(http, h, op: dict) -> datetime:
    """O instante da liberação lido da própria API (o único evento que levou a FINALIZADO)."""
    eventos = _eventos_de_finalizacao(http, h, op)
    assert len(eventos) == 1, eventos
    return _instante(eventos[0]["ocorrido_em"])


def _params(de: datetime, ate: datetime) -> dict:
    return {"de": de.isoformat(), "ate": ate.isoformat()}


def _contagem(http, h, de: datetime, ate: datetime, papel: str = "supervisor") -> dict:
    r = http.get(CONTAGEM, params=_params(de, ate), headers=h[papel])
    assert r.status_code == 200, r.text
    return r.json()


def _relatorio(http, h, de: datetime, ate: datetime) -> dict:
    r = http.get(RELATORIO, params=_params(de, ate), headers=h["supervisor"])
    assert r.status_code == 200, r.text
    return r.json()


def _conferir(http, h, de: datetime, ate: datetime, esperado: int) -> None:
    """O número exato esperado, igual ao do relatório, e o período devolvido como foi pedido."""
    contagem = _contagem(http, h, de, ate)
    assert contagem["finalizadas"] == esperado
    assert contagem["finalizadas"] == _relatorio(http, h, de, ate)["finalizadas"]
    assert (_instante(contagem["de"]), _instante(contagem["ate"])) == (de, ate)


class TestContagemEmParidadeComORelatorio:
    def test_conta_concluidas_e_canceladas_liberadas_no_periodo(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        _concluida(http, h, relogio_fixo, 0)
        _cancelada_antes_do_inicio(http, h, 1)
        _cancelada_apos_o_inicio(http, h, relogio_fixo, 2)
        fim = relogio_fixo.agora() + timedelta(minutes=1)
        _conferir(http, h, inicio, fim, 3)
        rel = _relatorio(http, h, inicio, fim)  # a regra do relatório: canceladas também contam
        assert (rel["concluidas"], rel["canceladas"]) == (1, 2)

    def test_operacao_ativa_nao_conta(self, http, h, relogio_fixo):
        inicio = relogio_fixo.agora()
        _ativa(http, h, 0)
        _concluida(http, h, relogio_fixo, 1)
        _conferir(http, h, inicio, relogio_fixo.agora() + timedelta(minutes=1), 1)

    def test_liberadas_fora_do_periodo_nao_contam(self, http, h, relogio_fixo):
        antes = relogio_fixo.agora()
        _concluida(http, h, relogio_fixo, 0)  # liberada antes do período
        relogio_fixo.avancar(timedelta(minutes=5))
        inicio = relogio_fixo.agora()
        _concluida(http, h, relogio_fixo, 1)
        fim = relogio_fixo.agora() + timedelta(minutes=1)
        _concluida(http, h, relogio_fixo, 2)  # liberada depois do período
        _conferir(http, h, inicio, fim, 1)
        _conferir(http, h, antes - timedelta(days=2), antes - timedelta(days=1), 0)  # só passado
        _conferir(
            http,
            h,
            relogio_fixo.agora() + timedelta(days=1),
            relogio_fixo.agora() + timedelta(days=2),
            0,
        )  # só futuro

    def test_sem_nenhuma_operacao_a_contagem_e_zero(self, http, h, relogio_fixo):
        agora = relogio_fixo.agora()
        _conferir(http, h, agora - timedelta(days=1), agora, 0)

    def test_limite_inicial_e_inclusivo(self, http, h, relogio_fixo):
        op = _concluida(http, h, relogio_fixo, 0)
        t = _liberada_em(http, h, op)
        _conferir(http, h, t, t + timedelta(hours=1), 1)  # liberada exatamente em `de`: conta
        _conferir(http, h, t + MICRO, t + timedelta(hours=1), 0)  # um instante depois: não

    def test_limite_final_e_exclusivo(self, http, h, relogio_fixo):
        op = _concluida(http, h, relogio_fixo, 0)
        t = _liberada_em(http, h, op)
        _conferir(http, h, t - timedelta(hours=1), t, 0)  # liberada exatamente em `ate`: não conta
        _conferir(http, h, t - timedelta(hours=1), t + MICRO, 1)  # um instante depois: conta

    def test_recorte_entre_tres_liberacoes_respeita_os_dois_limites(self, http, h, relogio_fixo):
        instantes = []
        for n in range(3):
            instantes.append(_liberada_em(http, h, _concluida(http, h, relogio_fixo, n)))
            relogio_fixo.avancar(timedelta(hours=1))
        t0, t1, t2 = instantes
        assert t0 < t1 < t2
        _conferir(http, h, t1, t2, 1)  # [t1, t2): só a do meio
        _conferir(http, h, t0, t2, 2)  # [t0, t2): t0 entra, t2 não
        _conferir(http, h, t0, t2 + MICRO, 3)  # inclui a última
        _conferir(http, h, t0 + MICRO, t2, 1)  # sem a primeira nem a última

    def test_mesmo_resultado_do_caso_de_uso_e_do_relatorio_direto(
        self, fabrica, http, h, relogio_fixo
    ):
        inicio = relogio_fixo.agora()
        _concluida(http, h, relogio_fixo, 0)
        _cancelada_antes_do_inicio(http, h, 1)
        _ativa(http, h, 2)
        fim = relogio_fixo.agora() + timedelta(minutes=1)
        contagem = ObterFinalizadasNoPeriodo(fabrica).executar(inicio, fim)
        relatorio = ObterRelatorio(fabrica, relogio_fixo).executar(inicio, fim)
        assert contagem.finalizadas == relatorio.finalizadas == 2
        assert (contagem.de, contagem.ate) == (inicio, fim)


class TestRegraDaLiberacaoEmSqlEPython:
    def test_toda_operacao_liberada_tem_um_unico_evento_de_finalizacao(
        self, http, h, relogio_fixo
    ):
        operacoes = [
            _concluida(http, h, relogio_fixo, 0),
            _cancelada_antes_do_inicio(http, h, 1),
            _cancelada_apos_o_inicio(http, h, relogio_fixo, 2),
        ]
        for op in operacoes:
            assert len(_eventos_de_finalizacao(http, h, op)) == 1

    def test_o_fluxo_nao_sai_de_finalizado(self):
        """Premissa da equivalência: sem saída de FINALIZADO, não há segundo evento de finalização
        (o domínio não permite o cenário "mais de uma finalização")."""
        assert TRANSICOES[EstadoCaminhao.FINALIZADO].destinos == frozenset()

    def test_liberada_em_python_e_a_do_sql_para_cada_operacao(self, fabrica, http, h, relogio_fixo):
        _concluida(http, h, relogio_fixo, 0)
        _cancelada_antes_do_inicio(http, h, 1)
        _cancelada_apos_o_inicio(http, h, relogio_fixo, 2)
        with fabrica() as uow:
            finalizadas = uow.operacoes.listar_por_estados([EstadoCaminhao.FINALIZADO])
            assert len(finalizadas) == 3
            for op in finalizadas:
                pagina = uow.operacoes.listar_anteriores_da_placa(placa_canonica(op), limite=20)
                do_sql = next(i for i in pagina.itens if i.operacao_id == op.id)
                assert liberada_em(op) is not None
                assert do_sql.liberada_em == liberada_em(op)


class TestPeriodoEAcesso:
    @pytest.mark.parametrize(
        "de, ate",
        [
            ("2026-11-13T10:00:00", "2026-11-13T12:00:00"),  # sem fuso
            ("2026-11-13T12:00:00+00:00", "2026-11-13T12:00:00+00:00"),  # fim igual ao início
            ("2026-11-13T12:00:00+00:00", "2026-11-13T11:00:00+00:00"),  # fim antes do início
            ("2025-01-01T00:00:00+00:00", "2026-01-01T00:00:01+00:00"),  # 365 dias + 1 s (ok)...
        ],
        ids=["sem-fuso", "fim-igual", "fim-antes", "um-ano"],
    )
    def test_periodo_invalido_e_recusado_como_no_relatorio(self, http, h, de, ate):
        em_contagem = http.get(CONTAGEM, params={"de": de, "ate": ate}, headers=h["supervisor"])
        no_relatorio = http.get(RELATORIO, params={"de": de, "ate": ate}, headers=h["supervisor"])
        assert em_contagem.status_code == no_relatorio.status_code
        if no_relatorio.status_code != 200:
            assert em_contagem.status_code == 422
            assert em_contagem.json() == no_relatorio.json()  # mesmo código e mesma mensagem
        else:
            assert em_contagem.json()["finalizadas"] == no_relatorio.json()["finalizadas"]

    def test_limite_de_366_dias(self, http, h):
        de = datetime.fromisoformat("2025-01-01T00:00:00+00:00")
        ate_ok = de + timedelta(days=366)
        assert _contagem(http, h, de, ate_ok)["finalizadas"] == 0  # 366 dias exatos: aceito
        assert _relatorio(http, h, de, ate_ok)["finalizadas"] == 0
        passou = http.get(
            CONTAGEM, params=_params(de, ate_ok + timedelta(seconds=1)), headers=h["supervisor"]
        )
        relatorio = http.get(
            RELATORIO, params=_params(de, ate_ok + timedelta(seconds=1)), headers=h["supervisor"]
        )
        assert (passou.status_code, passou.json()) == (relatorio.status_code, relatorio.json())
        assert passou.status_code == 422

    @pytest.mark.parametrize("faltando", ["de", "ate"])
    def test_parametro_ausente_e_422(self, http, h, relogio_fixo, faltando):
        agora = relogio_fixo.agora()
        params = _params(agora - timedelta(hours=1), agora)
        params.pop(faltando)
        assert http.get(CONTAGEM, params=params, headers=h["supervisor"]).status_code == 422

    def test_exige_autenticacao_como_o_relatorio(self, http, relogio_fixo):
        agora = relogio_fixo.agora()
        params = _params(agora - timedelta(hours=1), agora)
        assert http.get(CONTAGEM, params=params).status_code == 401
        assert http.get(RELATORIO, params=params).status_code == 401

    @pytest.mark.parametrize("papel", list(LOGINS))
    def test_qualquer_funcionario_autenticado_le(self, http, h, relogio_fixo, papel):
        inicio = relogio_fixo.agora()
        _concluida(http, h, relogio_fixo, 0)
        fim = relogio_fixo.agora() + timedelta(minutes=1)
        assert _contagem(http, h, inicio, fim, papel)["finalizadas"] == 1

    def test_resposta_so_traz_de_ate_e_finalizadas(self, http, h, relogio_fixo):
        agora = relogio_fixo.agora()
        corpo = _contagem(http, h, agora - timedelta(hours=1), agora)
        assert set(corpo) == {"de", "ate", "finalizadas"}
        assert isinstance(corpo["finalizadas"], int)


class TestConsultaLeve:
    def test_uma_contagem_no_banco_sem_carregar_agregados(
        self, engine, fabrica, http, h, relogio_fixo
    ):
        inicio = relogio_fixo.agora()
        _concluida(http, h, relogio_fixo, 0)
        _cancelada_antes_do_inicio(http, h, 1)
        fim = relogio_fixo.agora() + timedelta(minutes=1)
        instrucoes: list[str] = []

        def capturar(_conexao, _cursor, instrucao, *_resto):
            instrucoes.append(instrucao.lower())

        event.listen(engine, "before_cursor_execute", capturar)
        try:
            resultado = ObterFinalizadasNoPeriodo(fabrica).executar(inicio, fim)
        finally:
            event.remove(engine, "before_cursor_execute", capturar)

        assert resultado.finalizadas == 2
        sobre_operacao = [i for i in instrucoes if "operacao" in i]
        assert len(sobre_operacao) == 1 and "count(" in sobre_operacao[0]
        carregados = ("caminhao", "motorista", "transportadora", "inspecao", "ocorrencia")
        for instrucao in instrucoes:
            for tabela in (*carregados, "interrupcao"):
                assert f"from {tabela}" not in instrucao and f"join {tabela}" not in instrucao
