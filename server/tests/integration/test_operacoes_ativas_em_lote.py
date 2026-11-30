"""Detalhe em lote das operações ativas (``GET /operations/active-details``).

O Terminal lia ``GET /operations`` (resumo) e depois ``GET /operations/{id}`` de cada operação
ativa (N+1). O endpoint em lote devolve, numa consulta só, o MESMO detalhe do endpoint
individual. Os testes conferem o comportamento (PostgreSQL migrado, sem mock de banco):

* paridade, item a item, com ``GET /operations/{id}``;
* as mesmas operações, na mesma ordem, de ``GET /operations`` (regra de "ativa" reaproveitada);
* lista vazia, autenticação e acesso de todas as funções;
* a quantidade de consultas SQL NÃO cresce com o número de operações (sem N+1).
"""

from __future__ import annotations

import re
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from app.application.casos_de_uso import ConsultarOperacao, ListarDetalhesDasOperacoesAtivas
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
LOTE = f"{BASE}/active-details"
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


def _chegar(http, h, n: int, **extra) -> dict:
    corpo = (
        CHEGADA
        | {"placa": f"LT{n:03d}X", "motorista": {"nome": f"M{n}", "documento": f"doc{n}"}}
        | extra
    )
    r = http.post(BASE, json=corpo, headers=h["recepcao"])
    assert r.status_code == 201, r.text
    return r.json()


def _post(http, h, op: dict, acao: str, papel: str, **corpo) -> dict:
    r = http.post(f"{BASE}/{op['id']}/{acao}", json=corpo or None, headers=h[papel])
    assert r.status_code in (200, 201), (acao, r.text)
    return r.json()


def _lote(http, h, papel: str = "recepcao") -> list[dict]:
    r = http.get(LOTE, headers=h[papel])
    assert r.status_code == 200, r.text
    return r.json()


def _varias_etapas(http, h) -> dict[str, dict]:
    """Uma operação em cada etapa que dá para manter ao mesmo tempo (uma só ocupa a vaga)."""
    doc = _chegar(http, h, 1, documentacao_regular=False)
    inspecao = _chegar(http, h, 2, exige_inspecao=True)
    entrada = _chegar(http, h, 3)
    em_operacao = _chegar(http, h, 4)
    _post(http, h, em_operacao, "yard-entry", "recepcao", vaga_id=V_COMUM)
    _post(http, h, em_operacao, "start", "operador")
    return {"doc": doc, "inspecao": inspecao, "entrada": entrada, "em_operacao": em_operacao}


class TestSemOperacoes:
    def test_lista_vazia_quando_nao_ha_operacao_ativa(self, http, h):
        assert _lote(http, h) == []

    def test_so_finalizadas_tambem_devolve_lista_vazia(self, http, h):
        op = _chegar(http, h, 1)
        _post(http, h, op, "cancel", "recepcao", motivo="Desistiu")
        _post(http, h, op, "release", "recepcao")
        assert _lote(http, h) == []


class TestAcesso:
    def test_exige_autenticacao(self, http):
        assert http.get(LOTE).status_code == 401
        invalido = {"Authorization": "Bearer token.invalido.zzz"}
        assert http.get(LOTE, headers=invalido).status_code == 401

    def test_todas_as_funcoes_autenticadas_leem(self, http, h):
        _varias_etapas(http, h)
        esperado = _lote(http, h, "recepcao")
        assert len(esperado) == 4
        for papel in LOGINS:
            assert _lote(http, h, papel) == esperado, papel

    def test_rota_nao_e_lida_como_identificador(self, http, h):
        # "active-details" não pode cair em /{operacao_id} (UUID): seria 422.
        assert http.get(LOTE, headers=h["recepcao"]).status_code == 200
        assert http.get(f"{BASE}/active-detail", headers=h["recepcao"]).status_code == 422


class TestParidadeComODetalheIndividual:
    def test_cada_item_e_identico_ao_get_por_id(self, http, h):
        criadas = _varias_etapas(http, h)
        itens = _lote(http, h)
        assert {i["id"] for i in itens} == {o["id"] for o in criadas.values()}
        for item in itens:
            individual = http.get(f"{BASE}/{item['id']}", headers=h["recepcao"])
            assert individual.status_code == 200
            assert item == individual.json(), item["id"]

    def test_campos_de_detalhe_presentes(self, http, h):
        _varias_etapas(http, h)
        chaves = {
            "id", "caminhao", "transportadora", "motorista", "carga", "tipo", "chegada_em",
            "estado", "documentacao_regular", "exige_inspecao", "responsavel_id", "iniciada_em",
            "finalizada_em", "cancelada", "motivo_cancelamento", "vaga", "doca", "equipamento",
            "acoes_permitidas", "historico", "inspecoes", "ocorrencias",
        }  # fmt: skip
        for item in _lote(http, h):
            assert set(item) == chaves
            assert item["historico"], "o histórico (tempo na etapa) vem junto"
            assert item["carga"]["descricao"] == "Carga de teste"
            assert item["motorista"]["documento"].upper().startswith("DOC")

    def test_recursos_da_operacao_em_execucao(self, http, h):
        criadas = _varias_etapas(http, h)
        por_id = {i["id"]: i for i in _lote(http, h)}
        em_operacao = por_id[criadas["em_operacao"]["id"]]
        assert em_operacao["estado"] == "EM_OPERACAO"
        assert em_operacao["vaga"]["id"] == V_COMUM
        assert em_operacao["doca"] is not None and em_operacao["equipamento"] is not None
        assert em_operacao["iniciada_em"] is not None
        for chave in ("doc", "inspecao", "entrada"):
            outra = por_id[criadas[chave]["id"]]
            assert outra["vaga"] is None and outra["doca"] is None
            assert outra["equipamento"] is None and outra["iniciada_em"] is None

    def test_ocorrencias_e_inspecoes_aparecem(self, http, h):
        criadas = _varias_etapas(http, h)
        _post(http, h, criadas["doc"], "documentation", "recepcao", regular=False)
        _post(
            http, h, criadas["inspecao"], "inspections", "inspetor",
            resultado="Lacre rompido", aprovado=False,
        )  # fmt: skip
        por_id = {i["id"]: i for i in _lote(http, h)}
        doc = por_id[criadas["doc"]["id"]]
        assert any(
            o["tipo"] == "DOCUMENTACAO_IRREGULAR" and o["estado"] == "ABERTA"
            for o in doc["ocorrencias"]
        )
        inspecao = por_id[criadas["inspecao"]["id"]]
        assert [i["aprovado"] for i in inspecao["inspecoes"]] == [False]
        for item in por_id.values():  # e continua idêntico ao detalhe individual
            assert item == http.get(f"{BASE}/{item['id']}", headers=h["recepcao"]).json()

    def test_apos_interrupcao_com_equipamento_quebrado(self, http, h):
        criadas = _varias_etapas(http, h)
        _post(
            http, h, criadas["em_operacao"], "interrupt", "operador",
            descricao="Equipamento parou", equipamento_quebrado=True,
            severidade="alta", impacto="recurso",
        )  # fmt: skip
        por_id = {i["id"]: i for i in _lote(http, h)}
        interrompida = por_id[criadas["em_operacao"]["id"]]
        assert interrompida["estado"] == "AGUARDANDO_RECURSO"
        assert interrompida["doca"] is None and interrompida["vaga"] is not None
        assert any(o["tipo"] == "EQUIPAMENTO_QUEBRADO" for o in interrompida["ocorrencias"])
        assert interrompida == http.get(
            f"{BASE}/{interrompida['id']}", headers=h["recepcao"]
        ).json()


class TestMesmaRegraDeAtivaDaListagem:
    def test_mesmas_operacoes_e_mesma_ordem_de_get_operations(self, http, h):
        _varias_etapas(http, h)
        resumo = http.get(BASE, headers=h["recepcao"]).json()
        assert [i["id"] for i in _lote(http, h)] == [o["id"] for o in resumo]

    def test_inclui_aguardando_liberacao_e_exclui_finalizadas(self, http, h):
        criadas = _varias_etapas(http, h)
        cancelada = criadas["entrada"]
        _post(http, h, cancelada, "cancel", "recepcao", motivo="Desistiu")  # AGUARDANDO_LIBERACAO
        liberada = criadas["doc"]
        _post(http, h, liberada, "cancel", "recepcao", motivo="Desistiu")
        _post(http, h, liberada, "release", "recepcao")  # FINALIZADO
        por_id = {i["id"]: i for i in _lote(http, h)}
        assert por_id[cancelada["id"]]["estado"] == "AGUARDANDO_LIBERACAO"
        assert por_id[cancelada["id"]]["cancelada"] is True
        assert liberada["id"] not in por_id
        assert {i["estado"] for i in por_id.values()} == {
            "AGUARDANDO_INSPECAO", "AGUARDANDO_LIBERACAO", "EM_OPERACAO",
        }  # fmt: skip
        assert "FINALIZADO" not in {i["estado"] for i in por_id.values()}


def _capturar(engine, acao) -> list[str]:
    """SQL (normalizado, minúsculo) emitido por ``acao()``."""
    instrucoes: list[str] = []

    def capturar(_conexao, _cursor, instrucao, *_resto):
        instrucoes.append(" ".join(instrucao.lower().split()))

    event.listen(engine, "before_cursor_execute", capturar)
    try:
        acao()
    finally:
        event.remove(engine, "before_cursor_execute", capturar)
    return instrucoes


def _leituras_da_tabela_operacao(instrucoes: list[str]) -> list[str]:
    return [i for i in instrucoes if re.search(r"\bfrom operacao\b", i)]


def _buscas_de_uma_operacao_por_id(instrucoes: list[str]) -> list[str]:
    """Consultas do tipo ``... FROM operacao WHERE operacao.id = :id`` (uma operação por vez).

    ``ORDER BY operacao.id`` (desempate da listagem) e ``operacao.id IN (...)`` (carga em lote
    das relações) NÃO contam: só a igualdade, que é a busca individual do ``obter(id)``.
    """
    leituras = _leituras_da_tabela_operacao(instrucoes)
    return [i for i in leituras if re.search(r"operacao\.id\s*=", i)]


class TestSemNMaisUm:
    @staticmethod
    def _consultas(engine, fabrica) -> list[str]:
        return _capturar(engine, lambda: ListarDetalhesDasOperacoesAtivas(fabrica).executar())

    def test_numero_de_consultas_nao_cresce_com_as_operacoes(self, engine, fabrica, http, h):
        for n in range(1, 3):
            _chegar(http, h, n)
        poucas = self._consultas(engine, fabrica)
        for n in range(3, 9):
            _chegar(http, h, n)
        muitas = self._consultas(engine, fabrica)

        assert len(_lote(http, h)) == 8
        assert len(muitas) == len(poucas), "mais operações não podem gerar mais consultas"

    def test_nenhuma_busca_individual_de_operacao_por_id(self, engine, fabrica, http, h):
        for n in range(1, 6):
            _chegar(http, h, n)
        instrucoes = self._consultas(engine, fabrica)
        # Uma única leitura da tabela de operações (a lista), por estado, e nenhuma por id.
        da_operacao = _leituras_da_tabela_operacao(instrucoes)
        assert len(da_operacao) == 1, da_operacao
        assert "operacao.estado" in da_operacao[0]
        assert not _buscas_de_uma_operacao_por_id(instrucoes), (
            "nenhuma busca de uma operação por identificador"
        )

    def test_nao_grava_nada(self, engine, fabrica, http, h):
        _chegar(http, h, 1)
        instrucoes = self._consultas(engine, fabrica)
        escritas = ("insert ", "update ", "delete ")
        assert not [i for i in instrucoes if i.startswith(escritas)]


class TestDetectorDeNMaisUm:
    """Prova que os detectores acima FALHAM quando existe consulta individual por id.

    Sem isto, um detector com regex errada passaria sempre (falso verde). Aqui o SQL é o REAL,
    emitido pelo ``GET /operations/{id}`` (``ConsultarOperacao``) e por uma versão N+1 do lote.
    """

    @staticmethod
    def _n_mais_um(fabrica, ids):
        """Implementação ingênua e proibida: um ``ConsultarOperacao`` por operação."""
        return [ConsultarOperacao(fabrica).executar(i) for i in ids]

    def test_detector_reconhece_a_consulta_individual_real(self, engine, fabrica, http, h):
        op = _chegar(http, h, 1)
        instrucoes = _capturar(
            engine, lambda: ConsultarOperacao(fabrica).executar(UUID(op["id"]))
        )
        achadas = _buscas_de_uma_operacao_por_id(instrucoes)
        assert len(achadas) == 1, instrucoes
        assert "where operacao.id =" in achadas[0]

    def test_detector_nao_confunde_ordenacao_nem_in(self):
        sql_lote = (
            "select operacao.id from operacao where operacao.estado in (%(a)s, %(b)s) "
            "order by operacao.chegada_em, operacao.id"
        )
        em_lote = "select operacao.id from operacao where operacao.id in (%(a)s, %(b)s)"
        outra_tabela = "select historico_evento.id from historico_evento where operacao_id = %(i)s"
        assert _buscas_de_uma_operacao_por_id([sql_lote, em_lote, outra_tabela]) == []

    def test_detector_pega_busca_individual_sintetica(self):
        sql = "select operacao.id from operacao where operacao.id = %(id_1)s::uuid"
        assert _buscas_de_uma_operacao_por_id([sql]) == [sql]

    def test_versao_n_mais_um_e_reprovada_pelos_dois_criterios(self, engine, fabrica, http, h):
        ids = [UUID(_chegar(http, h, n)["id"]) for n in range(1, 6)]
        instrucoes = _capturar(engine, lambda: self._n_mais_um(fabrica, ids))
        # critério 1: nenhuma busca por id -> aqui há uma por operação
        assert len(_buscas_de_uma_operacao_por_id(instrucoes)) == len(ids)
        # critério 2: contagem de consultas cresce com o nº de operações
        mais = [UUID(_chegar(http, h, n)["id"]) for n in range(6, 9)]
        mais_instrucoes = _capturar(engine, lambda: self._n_mais_um(fabrica, ids + mais))
        assert len(mais_instrucoes) > len(instrucoes)
        assert len(_leituras_da_tabela_operacao(instrucoes)) > 1  # viola "uma única leitura"
