"""E6.4 · operações anteriores por placa (`GET /operations/history`) e detalhe liberado."""

from __future__ import annotations

import itertools
from datetime import timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.application.casos_de_uso import registrar_chegada
from app.domain.contexto import Contexto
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
HISTORICO = f"{BASE}/history"
V_COMUM = str(uid(11))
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
def ids_crescentes(monkeypatch):
    """Faz as chegadas gerarem ids estritamente crescentes (a operação mais nova tem o maior id),
    para que a ordem por id contradiga a ordem por chegada. Só o caso de uso da chegada é afetado;
    o código de produção não muda."""
    contador = itertools.count(1)

    def novo_id() -> UUID:
        return UUID(int=(0xC0FFEE << 96) + next(contador))

    monkeypatch.setattr(
        registrar_chegada, "Contexto", lambda instante: Contexto(instante, novo_id=novo_id)
    )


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
def _chegar(http, h, placa: str, n: int = 0, **extra) -> dict:
    corpo = (
        CHEGADA
        | {"placa": placa, "motorista": {"nome": f"M{placa}", "documento": f"d{placa}{n}"}}
        | extra
    )
    r = http.post(BASE, json=corpo, headers=h["recepcao"])
    assert r.status_code == 201, r.text
    return r.json()


def _post(http, h, op: dict, acao: str, papel: str, **corpo) -> dict:
    r = http.post(f"{BASE}/{op['id']}/{acao}", json=corpo or None, headers=h[papel])
    assert r.status_code in (200, 201), (acao, r.text)
    return r.json()


def _no_patio(http, h, placa: str, n: int = 0) -> dict:
    op = _chegar(http, h, placa, n)
    return _post(http, h, op, "yard-entry", "recepcao", vaga_id=V_COMUM)


def _concluida(http, h, relogio_fixo, placa: str, n: int = 0, espera: int = 10) -> dict:
    op = _no_patio(http, h, placa, n)
    relogio_fixo.avancar(timedelta(minutes=espera))
    _post(http, h, op, "start", "operador")
    relogio_fixo.avancar(timedelta(minutes=20))
    _post(http, h, op, "finish", "operador")
    _post(http, h, op, "release", "recepcao")
    return op


def _cancelada_sem_inicio(http, h, relogio_fixo, placa: str, n: int = 0) -> dict:
    op = _no_patio(http, h, placa, n)
    relogio_fixo.avancar(timedelta(minutes=45))
    _post(http, h, op, "cancel", "recepcao", motivo="Desistiu da carga")
    _post(http, h, op, "release", "recepcao")
    return op


def _cancelada_apos_inicio(http, h, relogio_fixo, placa: str, n: int = 0, espera: int = 18) -> dict:
    op = _no_patio(http, h, placa, n)
    relogio_fixo.avancar(timedelta(minutes=espera))
    _post(http, h, op, "start", "operador")
    relogio_fixo.avancar(timedelta(minutes=5))
    _post(http, h, op, "interrupt", "operador", descricao="Chuva")
    relogio_fixo.avancar(timedelta(minutes=60))
    _post(http, h, op, "cancel", "recepcao", motivo="Carga recusada")
    _post(http, h, op, "release", "recepcao")
    return op


def _historico(http, h, placa: str, papel: str = "recepcao", **consulta):
    return http.get(HISTORICO, params={"placa": placa, **consulta}, headers=h[papel])


# --- a consulta --------------------------------------------------------------------------------
class TestConsultaPorPlaca:
    def test_sem_historico_devolve_pagina_vazia(self, http, h):
        r = _historico(http, h, "ZZZ9Z99")
        assert r.status_code == 200
        assert r.json() == {"itens": [], "total": 0, "limite": 20, "deslocamento": 0}

    def test_mais_recentes_primeiro_e_dados_da_linha(self, http, h, relogio_fixo):
        a = _concluida(http, h, relogio_fixo, "ABC1D23", 0, espera=10)
        relogio_fixo.avancar(timedelta(minutes=30))
        b = _cancelada_sem_inicio(http, h, relogio_fixo, "ABC1D23", 1)
        relogio_fixo.avancar(timedelta(minutes=30))
        c = _cancelada_apos_inicio(http, h, relogio_fixo, "ABC1D23", 2, espera=18)
        corpo = _historico(http, h, "ABC1D23").json()
        assert [i["id"] for i in corpo["itens"]] == [c["id"], b["id"], a["id"]]
        assert corpo["total"] == 3
        concluida, cancelada_nunca, cancelada_depois = (
            corpo["itens"][2],
            corpo["itens"][1],
            corpo["itens"][0],
        )
        for i in corpo["itens"]:
            assert i["placa"] == "ABC1D23" and i["transportadora"] == "Rota Sul"
            assert i["estado"] == "FINALIZADO" and i["liberada_em"] is not None
        # concluída: espera = primeiro início - chegada; sem motivo
        assert (concluida["cancelada"], concluida["motivo_cancelamento"]) == (False, None)
        assert concluida["espera_minutos"] == 10.0 and concluida["iniciada_em"] is not None
        # cancelada antes de iniciar: sem espera calculável (nulo, nunca zero)
        assert cancelada_nunca["cancelada"] is True
        assert cancelada_nunca["motivo_cancelamento"] == "Desistiu da carga"
        assert cancelada_nunca["iniciada_em"] is None and cancelada_nunca["espera_minutos"] is None
        # iniciada, interrompida e cancelada depois: espera só até o PRIMEIRO início (18, não 83)
        assert cancelada_depois["cancelada"] is True
        assert cancelada_depois["motivo_cancelamento"] == "Carga recusada"
        assert cancelada_depois["espera_minutos"] == 18.0

    def test_operacao_ativa_nao_entra(self, http, h, relogio_fixo):
        anterior = _concluida(http, h, relogio_fixo, "ABC1D23", 0)
        ativa = _no_patio(http, h, "ABC1D23", 1)
        corpo = _historico(http, h, "ABC1D23").json()
        assert [i["id"] for i in corpo["itens"]] == [anterior["id"]]
        # operação em andamento (EM_OPERACAO) e aguardando liberação também ficam de fora
        _post(http, h, ativa, "start", "operador")
        assert [i["id"] for i in _historico(http, h, "ABC1D23").json()["itens"]] == [anterior["id"]]
        _post(http, h, ativa, "finish", "operador")  # AGUARDANDO_LIBERACAO
        assert _historico(http, h, "ABC1D23").json()["total"] == 1
        # a fila ativa não mudou
        assert [o["id"] for o in http.get(BASE, headers=h["recepcao"]).json()] == [ativa["id"]]

    def test_so_ativas_devolve_vazio_e_so_anteriores_funciona_sem_ativa(
        self, http, h, relogio_fixo
    ):
        _chegar(http, h, "ATV1A11", 0)  # ativa, ainda na portaria
        assert _historico(http, h, "ATV1A11").json()["total"] == 0
        op = _concluida(http, h, relogio_fixo, "ANT1A11", 0)
        assert http.get(BASE, headers=h["recepcao"]).json()[0]["placa"] == "ATV1A11"
        assert [i["id"] for i in _historico(http, h, "ANT1A11").json()["itens"]] == [op["id"]]

    def test_placa_exata_normalizada_e_sem_correspondencia_parcial(self, http, h, relogio_fixo):
        mercosul = _concluida(http, h, relogio_fixo, "ABC1D23", 0)
        antiga = _concluida(http, h, relogio_fixo, "XYZ-1234", 0)  # padrão antigo, com hífen
        _concluida(http, h, relogio_fixo, "ABC1D234", 0)  # contém ABC1D23, mas é outra placa
        ids = lambda placa: [i["id"] for i in _historico(http, h, placa).json()["itens"]]  # noqa: E731
        assert ids("abc-1d23") == ids(" ABC 1D23 ") == ids("abc1d23") == [mercosul["id"]]
        assert ids("xyz1234") == ids("XYZ-1234") == [antiga["id"]]
        assert ids("ABC1D2") == [] and ids("BC1D23") == []  # prefixo e sufixo não casam
        assert _historico(http, h, "ABC1D234").json()["total"] == 1

    def test_placa_invalida_e_422_e_placa_e_obrigatoria(self, http, h):
        assert _historico(http, h, "!!").status_code == 422
        assert _historico(http, h, "   ").status_code == 422
        assert http.get(HISTORICO, headers=h["recepcao"]).status_code == 422

    def test_nao_mistura_placas_diferentes(self, http, h, relogio_fixo):
        a = _concluida(http, h, relogio_fixo, "AAA1A11", 0)
        b = _concluida(http, h, relogio_fixo, "BBB2B22", 0)
        assert [i["id"] for i in _historico(http, h, "AAA1A11").json()["itens"]] == [a["id"]]
        assert [i["id"] for i in _historico(http, h, "BBB2B22").json()["itens"]] == [b["id"]]


class TestEsperaEOrdemDoHistorico:
    def test_interrupcoes_e_reinicios_nao_alteram_a_espera_ate_o_primeiro_inicio(
        self, http, h, relogio_fixo
    ):
        op = _no_patio(http, h, "INT1A11")
        relogio_fixo.avancar(timedelta(minutes=14))
        _post(http, h, op, "start", "operador")
        relogio_fixo.avancar(timedelta(minutes=6))
        _post(http, h, op, "interrupt", "operador", descricao="Chuva")
        relogio_fixo.avancar(timedelta(minutes=40))  # parada: não é espera até o início
        _post(http, h, op, "start", "operador")  # reinício
        relogio_fixo.avancar(timedelta(minutes=10))
        _post(http, h, op, "finish", "operador")
        _post(http, h, op, "release", "recepcao")
        item = _historico(http, h, "INT1A11").json()["itens"][0]
        assert (item["id"], item["cancelada"], item["espera_minutos"]) == (op["id"], False, 14.0)

    def test_empate_total_na_liberacao_e_na_chegada_desempata_pelo_id(self, http, h, relogio_fixo):
        # relógio parado: chegada e liberação idênticas nas duas operações; só o id as separa
        ops = []
        for n in range(2):
            op = _chegar(http, h, "EMP1A11", n)
            _post(http, h, op, "cancel", "recepcao", motivo="Desistiu")
            _post(http, h, op, "release", "recepcao")
            ops.append(op["id"])
        pagina = _historico(http, h, "EMP1A11").json()["itens"]
        assert pagina[0]["liberada_em"] == pagina[1]["liberada_em"]
        assert pagina[0]["chegada_em"] == pagina[1]["chegada_em"]
        ordem = [i["id"] for i in pagina]
        assert ordem == sorted(ops)
        assert [i["id"] for i in _historico(http, h, "EMP1A11").json()["itens"]] == ordem  # estável
        # e a ordem é a mesma ao paginar de um em um
        um = [
            _historico(http, h, "EMP1A11", limite=1, deslocamento=d).json()["itens"][0]["id"]
            for d in (0, 1)
        ]
        assert um == ordem

    def test_empate_na_liberacao_ordena_pela_chegada_mais_recente_antes_do_id(
        self, http, h, relogio_fixo, ids_crescentes
    ):
        # Operações históricas da mesma placa podem coincidir na liberação sem coexistirem ativas:
        # a antiga chega, é liberada no instante T; a nova chega em T e é liberada no mesmo T.
        # Os ids das chegadas são crescentes (``ids_crescentes``): a nova tem o MAIOR id, então a
        # ordem por id seria [antiga, nova] e só a ordenação por chegada produz [nova, antiga].
        antiga = _chegar(http, h, "CHG1A11", 0)
        relogio_fixo.avancar(timedelta(minutes=10))
        _post(http, h, antiga, "cancel", "recepcao", motivo="Desistiu")
        _post(http, h, antiga, "release", "recepcao")
        nova = _chegar(http, h, "CHG1A11", 1)  # chega no instante da liberação da antiga
        _post(http, h, nova, "cancel", "recepcao", motivo="Desistiu")
        _post(http, h, nova, "release", "recepcao")
        assert nova["id"] > antiga["id"]  # a premissa: o id contradiz a ordem esperada
        itens = _historico(http, h, "CHG1A11").json()["itens"]
        assert itens[0]["liberada_em"] == itens[1]["liberada_em"]
        assert itens[0]["chegada_em"] > itens[1]["chegada_em"]
        assert [i["id"] for i in itens] == [nova["id"], antiga["id"]]


class TestHistoricoGrande:
    def test_mais_de_cem_registros_paginam_no_banco_com_total_correto(self, http, h, relogio_fixo):
        ids = []
        for n in range(105):
            op = _chegar(http, h, "BIG1A11", n)
            relogio_fixo.avancar(timedelta(seconds=30))
            _post(http, h, op, "cancel", "recepcao", motivo="Teste de volume")
            _post(http, h, op, "release", "recepcao")
            ids.append(op["id"])
        mais_recente_primeiro = ids[::-1]
        p1 = _historico(http, h, "BIG1A11", limite=100).json()
        assert (len(p1["itens"]), p1["total"], p1["limite"]) == (100, 105, 100)
        assert [i["id"] for i in p1["itens"]] == mais_recente_primeiro[:100]
        p2 = _historico(http, h, "BIG1A11", limite=100, deslocamento=100).json()
        assert (len(p2["itens"]), p2["total"]) == (5, 105)
        assert [i["id"] for i in p2["itens"]] == mais_recente_primeiro[100:]
        padrao = _historico(http, h, "BIG1A11").json()  # limite padrão: 20 de 105
        assert (len(padrao["itens"]), padrao["total"], padrao["limite"]) == (20, 105, 20)
        assert _historico(http, h, "BIG1A11", deslocamento=105).json()["itens"] == []


class TestPaginacao:
    def _tres(self, http, h, relogio_fixo) -> list[dict]:
        ops = []
        for n in range(3):
            ops.append(_concluida(http, h, relogio_fixo, "PAG1A11", n))
            relogio_fixo.avancar(timedelta(minutes=5))
        return ops[::-1]  # mais recente primeiro

    def test_limite_e_deslocamento(self, http, h, relogio_fixo):
        ids = [o["id"] for o in self._tres(http, h, relogio_fixo)]
        p1 = _historico(http, h, "PAG1A11", limite=2).json()
        assert [i["id"] for i in p1["itens"]] == ids[:2]
        assert (p1["total"], p1["limite"], p1["deslocamento"]) == (3, 2, 0)
        p2 = _historico(http, h, "PAG1A11", limite=2, deslocamento=2).json()
        assert [i["id"] for i in p2["itens"]] == ids[2:]
        assert (p2["total"], p2["deslocamento"]) == (3, 2)
        assert _historico(http, h, "PAG1A11", deslocamento=3).json()["itens"] == []

    def test_limites_padrao_e_maximo(self, http, h):
        assert _historico(http, h, "PAG1A11").json()["limite"] == 20
        assert _historico(http, h, "PAG1A11", limite=100).status_code == 200
        for invalido in (0, 101, -1):
            assert _historico(http, h, "PAG1A11", limite=invalido).status_code == 422
        assert _historico(http, h, "PAG1A11", deslocamento=-1).status_code == 422


class TestPermissoes:
    def test_exige_login(self, http):
        assert http.get(HISTORICO, params={"placa": "ABC1D23"}).status_code == 401

    @pytest.mark.parametrize("papel", list(LOGINS))
    def test_qualquer_funcao_consulta(self, http, h, papel):
        assert _historico(http, h, "ABC1D23", papel=papel).status_code == 200

    def test_rota_nao_captura_o_detalhe_por_id(self, http, h):
        r = http.get(f"{BASE}/00000000-0000-0000-0000-000000000000", headers=h["recepcao"])
        assert r.status_code == 404


# --- detalhe de operação liberada -------------------------------------------------------------
class TestDetalheDeOperacaoAnterior:
    def test_concluida(self, http, h, relogio_fixo):
        op = _concluida(http, h, relogio_fixo, "DET1A11", 0)
        r = http.get(f"{BASE}/{op['id']}", headers=h["recepcao"])
        assert r.status_code == 200
        corpo = r.json()
        assert corpo["id"] == op["id"] and corpo["caminhao"]["placa"] == "DET1A11"
        assert corpo["estado"] == "FINALIZADO" and corpo["cancelada"] is False
        assert corpo["iniciada_em"] is not None and corpo["finalizada_em"] is not None
        # liberada: nenhum recurso preso, e nenhuma ação possível
        assert (corpo["vaga"], corpo["doca"], corpo["equipamento"]) == (None, None, None)
        assert corpo["acoes_permitidas"] == []
        assert corpo["historico"][-1]["estado_novo"] == "FINALIZADO"

    def test_cancelada_com_motivo_e_ocorrencias_da_propria_operacao(self, http, h, relogio_fixo):
        outra = _chegar(http, h, "OUT1A11", 0)  # ativa e de outro caminhão: não pode vazar
        _post(http, h, outra, "occurrences", "recepcao", tipo="ATRASO", descricao="Da outra")
        op = _no_patio(http, h, "DET2B22", 0)
        _post(
            http,
            h,
            op,
            "occurrences",
            "recepcao",
            tipo="CARGA_DIVERGENTE",
            descricao="Da cancelada",
        )
        _post(http, h, op, "cancel", "recepcao", motivo="Sem documentação")
        _post(http, h, op, "release", "recepcao")
        corpo = http.get(f"{BASE}/{op['id']}", headers=h["operador"]).json()
        assert corpo["estado"] == "FINALIZADO" and corpo["cancelada"] is True
        assert corpo["motivo_cancelamento"] == "Sem documentação"
        assert corpo["iniciada_em"] is None
        descricoes = [o["descricao"] for o in corpo["ocorrencias"]]
        assert "Da cancelada" in descricoes and "Da outra" not in descricoes

    def test_exige_login(self, http, h, relogio_fixo):
        op = _concluida(http, h, relogio_fixo, "DET3C33", 0)
        assert http.get(f"{BASE}/{op['id']}").status_code == 401
