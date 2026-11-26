"""E6.2 · gestão global de ocorrências (HTTP -> PostgreSQL, sem mocks de banco).

Cobre a consulta global (``GET /occurrences``) de ocorrências de operações ativas, finalizadas e
canceladas, os filtros, a paginação, a autenticação e a resolução de uma ocorrência de operação já
finalizada pelo mecanismo que já existia (``POST /operations/{id}/occurrences/{oid}/resolve``).
"""

from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.application.casos_de_uso import ListarOcorrencias
from app.application.erros import ErroDeUso
from app.application.repositorios import FiltroDeOcorrencias
from app.domain.erros import ErroDeValidacao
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
GLOBAL = "/api/v1/occurrences"
V_COMUM = str(uid(11))
CHEGADA = {
    "placa": "ABC1D23",
    "transportadora": "Rota Sul",
    "motorista": {"nome": "João Silva", "documento": "123.456.789-00"},
    "descricao_carga": "Soja a granel",
    "caracteristicas": ["comum"],
    "tipo": "descarga",
    "documentacao_regular": True,
    "exige_inspecao": False,
}
PAPEIS = ("recepcao", "inspetor", "operador", "supervisor", "administrador")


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


def _placa(n: int) -> str:
    return f"AAA{n}B1{n}"


def _no_patio(http, h, n: int = 0, **extra) -> dict:
    corpo = CHEGADA | {
        "placa": _placa(n),
        "motorista": {"nome": f"Motorista {n}", "documento": f"doc{n}"},
    }
    op = http.post(BASE, json=corpo | extra, headers=h["recepcao"])
    assert op.status_code == 201, op.text
    r = http.post(
        f"{BASE}/{op.json()['id']}/yard-entry", json={"vaga_id": V_COMUM}, headers=h["recepcao"]
    )
    assert r.status_code == 200, r.text
    return r.json()


def _ocorrer(http, h, op: dict, tipo="ATRASO", descricao="Fila no portão", **extra) -> dict:
    r = http.post(
        f"{BASE}/{op['id']}/occurrences",
        json={"tipo": tipo, "descricao": descricao} | extra,
        headers=h["recepcao"],
    )
    assert r.status_code == 201, r.text
    return r.json()["ocorrencias"][-1]


def _finalizar(http, h, op: dict) -> dict:
    """Início -> término -> liberação: a operação termina FINALIZADA e libera os recursos."""
    for caminho, papel in (("start", "operador"), ("finish", "operador"), ("release", "recepcao")):
        r = http.post(f"{BASE}/{op['id']}/{caminho}", headers=h[papel])
        assert r.status_code == 200, (caminho, r.text)
    corpo = http.get(f"{BASE}/{op['id']}", headers=h["recepcao"]).json()
    assert corpo["estado"] == "FINALIZADO"
    return corpo


def _finalizada_com_ocorrencia(http, h, n: int = 0, **extra) -> tuple[dict, dict]:
    """Registra uma ocorrência DURANTE a operação e só então a finaliza."""
    op = _no_patio(http, h, n)
    oc = _ocorrer(http, h, op, **({"tipo": "ACIDENTE", "descricao": f"Avaria {n}"} | extra))
    return _finalizar(http, h, op), oc


def _listar(http, h, papel="supervisor", **params) -> dict:
    r = http.get(GLOBAL, params=params, headers=h[papel])
    assert r.status_code == 200, r.text
    return r.json()


class TestConsultaGlobal:
    def test_sem_ocorrencias_devolve_pagina_vazia(self, http, h):
        assert _listar(http, h) == {
            "itens": [],
            "total": 0,
            "abertas": 0,
            "resolvidas": 0,
            "limite": 100,
            "deslocamento": 0,
        }

    def test_ocorrencia_de_operacao_ativa_traz_placa_e_estado_da_operacao(self, http, h):
        op = _no_patio(http, h, 1)
        oc = _ocorrer(http, h, op, "CARGA_DIVERGENTE", "Peso não confere", severidade="alta")
        pagina = _listar(http, h)
        assert pagina["total"] == pagina["abertas"] == 1 and pagina["resolvidas"] == 0
        (item,) = pagina["itens"]
        assert item["ocorrencia"] == oc
        assert item["ocorrencia"]["tipo"] == "CARGA_DIVERGENTE"
        assert item["ocorrencia"]["severidade"] == "alta"
        assert item["ocorrencia"]["estado"] == "ABERTA"
        assert item["operacao"] == {
            "id": op["id"],
            "placa": _placa(1),
            "transportadora": "Rota Sul",
            "tipo": "descarga",
            "estado": "NO_PATIO",
            "cancelada": False,
        }

    def test_ocorrencia_de_operacao_finalizada_continua_consultavel(self, http, h):
        op, oc = _finalizada_com_ocorrencia(http, h, 2)
        # a operação saiu das listas operacionais...
        assert http.get(f"{BASE}", headers=h["supervisor"]).json() == []
        # ...mas a ocorrência continua na consulta global, ligada à operação e ao caminhão.
        (item,) = _listar(http, h)["itens"]
        assert item["ocorrencia"]["id"] == oc["id"] and item["ocorrencia"]["estado"] == "ABERTA"
        assert item["operacao"]["id"] == op["id"]
        assert item["operacao"]["placa"] == _placa(2)
        assert item["operacao"]["estado"] == "FINALIZADO" and item["operacao"]["cancelada"] is False

    def test_cancelamento_gera_ocorrencia_de_operacao_finalizada_e_cancelada(self, http, h):
        op = _no_patio(http, h, 3)
        r = http.post(
            f"{BASE}/{op['id']}/cancel", json={"motivo": "Desistiu"}, headers=h["recepcao"]
        )
        assert r.status_code == 200, r.text
        assert http.post(f"{BASE}/{op['id']}/release", headers=h["recepcao"]).status_code == 200
        (item,) = _listar(http, h)["itens"]
        assert item["ocorrencia"]["tipo"] == "CANCELAMENTO"
        assert item["operacao"]["estado"] == "FINALIZADO" and item["operacao"]["cancelada"] is True

    def test_identifica_cada_operacao_e_caminhao_sem_misturar(self, http, h):
        a = _no_patio(http, h, 1)
        _ocorrer(http, h, a, descricao="da A")
        a = _finalizar(http, h, a)
        b = _no_patio(http, h, 2)
        _ocorrer(http, h, b, descricao="da B")
        itens = {i["ocorrencia"]["descricao"]: i["operacao"] for i in _listar(http, h)["itens"]}
        assert itens["da A"]["id"] == a["id"] and itens["da A"]["placa"] == _placa(1)
        assert itens["da A"]["estado"] == "FINALIZADO"
        assert itens["da B"]["id"] == b["id"] and itens["da B"]["placa"] == _placa(2)
        assert itens["da B"]["estado"] == "NO_PATIO"

    def test_ocorrencia_de_documentacao_aberta_na_triagem_tambem_aparece(self, http, h):
        op = http.post(
            BASE,
            json=CHEGADA | {"placa": _placa(4), "documentacao_regular": False},
            headers=h["recepcao"],
        ).json()
        r = http.post(
            f"{BASE}/{op['id']}/documentation",
            json={"regular": False, "observacao": "CRLV vencido"},
            headers=h["recepcao"],
        )
        assert r.status_code == 200, r.text
        (item,) = _listar(http, h)["itens"]
        assert item["ocorrencia"]["tipo"] == "DOCUMENTACAO_IRREGULAR"
        assert item["operacao"]["id"] == op["id"]

    def test_a_consulta_nao_grava_nada(self, http, h, engine):
        _finalizada_com_ocorrencia(http, h, 5)
        antes = [
            consultar(engine, f"SELECT count(*) FROM {t}")[0][0]
            for t in ("ocorrencia", "historico_evento", "alocacao")
        ] + [consultar(engine, "SELECT sum(versao) FROM operacao")[0][0]]
        for papel in PAPEIS:
            _listar(http, h, papel)
        depois = [
            consultar(engine, f"SELECT count(*) FROM {t}")[0][0]
            for t in ("ocorrencia", "historico_evento", "alocacao")
        ] + [consultar(engine, "SELECT sum(versao) FROM operacao")[0][0]]
        assert antes == depois


class TestFiltrosOrdemEPaginacao:
    @pytest.fixture
    def massa(self, http, h):
        """Três operações: 1 finalizada (ocorrência aberta), 2 no pátio (uma aberta e uma que
        será resolvida)."""
        a, oa = _finalizada_com_ocorrencia(http, h, 1, severidade="critica")
        b = _no_patio(http, h, 2)
        ob1 = _ocorrer(http, h, b, "ATRASO", "Atraso na doca", severidade="baixa")
        ob2 = _ocorrer(http, h, b, "CARGA_DIVERGENTE", "Lacre rompido", severidade="alta")
        r = http.post(f"{BASE}/{b['id']}/occurrences/{ob1['id']}/resolve", headers=h["supervisor"])
        assert r.status_code == 200, r.text
        return {"a": a, "oa": oa, "b": b, "ob1": ob1, "ob2": ob2}

    def test_filtro_por_estado_e_contadores_das_abas(self, http, h, massa):
        todas = _listar(http, h)
        assert (todas["total"], todas["abertas"], todas["resolvidas"]) == (3, 2, 1)
        abertas = _listar(http, h, estado="ABERTA")
        assert abertas["total"] == 2 and len(abertas["itens"]) == 2
        assert {i["ocorrencia"]["estado"] for i in abertas["itens"]} == {"ABERTA"}
        resolvidas = _listar(http, h, estado="RESOLVIDA")
        assert resolvidas["total"] == 1
        assert [i["ocorrencia"]["id"] for i in resolvidas["itens"]] == [massa["ob1"]["id"]]
        # os contadores das abas ignoram o filtro de estado
        assert (abertas["abertas"], abertas["resolvidas"]) == (2, 1)
        assert (resolvidas["abertas"], resolvidas["resolvidas"]) == (2, 1)

    def test_filtros_de_tipo_severidade_operacao_e_placa(self, http, h, massa):
        assert [i["ocorrencia"]["id"] for i in _listar(http, h, tipo="ATRASO")["itens"]] == [
            massa["ob1"]["id"]
        ]
        crit = _listar(http, h, severidade="critica")["itens"]
        assert [i["ocorrencia"]["id"] for i in crit] == [massa["oa"]["id"]]
        da_a = _listar(http, h, operacao_id=massa["a"]["id"])["itens"]
        assert [i["operacao"]["id"] for i in da_a] == [massa["a"]["id"]]
        # placa em qualquer grafia: minúsculas, hífen e espaço são ignorados, como no cadastro
        placa = _placa(2).lower()
        grafada = f"{placa[:3]}-{placa[3:5]} {placa[5:]}"
        da_b = _listar(http, h, placa=grafada)
        assert da_b["total"] == 2
        assert {i["operacao"]["id"] for i in da_b["itens"]} == {massa["b"]["id"]}

    def test_filtros_combinam_com_e_e_o_contador_respeita_os_outros_filtros(self, http, h, massa):
        r = _listar(http, h, placa=_placa(2), estado="ABERTA")
        assert [i["ocorrencia"]["id"] for i in r["itens"]] == [massa["ob2"]["id"]]
        assert (r["total"], r["abertas"], r["resolvidas"]) == (1, 1, 1)
        vazio = _listar(http, h, tipo="ACIDENTE", estado="RESOLVIDA")
        assert vazio["itens"] == [] and vazio["total"] == 0 and vazio["abertas"] == 1

    def test_nenhuma_correspondencia_devolve_lista_vazia(self, http, h, massa):
        assert _listar(http, h, operacao_id=str(uuid4()))["itens"] == []
        assert _listar(http, h, placa="ZZZ9Z99")["total"] == 0

    def test_abertas_primeiro_e_depois_as_mais_recentes(self, http, h, massa):
        ordem = [i["ocorrencia"]["id"] for i in _listar(http, h)["itens"]]
        abertas = {massa["oa"]["id"], massa["ob2"]["id"]}
        assert set(ordem[:2]) == abertas and ordem[2] == massa["ob1"]["id"]
        # entre as abertas, a mais recente (criada_em) vem antes; o relógio é fixo no teste,
        # então o desempate é o id: a ordem tem de ser estável entre duas chamadas.
        assert ordem == [i["ocorrencia"]["id"] for i in _listar(http, h)["itens"]]

    def test_paginacao_cobre_tudo_sem_repetir_e_o_total_nao_muda(self, http, h, massa):
        paginas = [_listar(http, h, limite=2, deslocamento=d) for d in (0, 2, 4)]
        assert [len(p["itens"]) for p in paginas] == [2, 1, 0]
        assert {p["total"] for p in paginas} == {3}
        ids = [i["ocorrencia"]["id"] for p in paginas for i in p["itens"]]
        assert len(ids) == len(set(ids)) == 3
        assert paginas[0]["limite"] == 2 and paginas[1]["deslocamento"] == 2

    @pytest.mark.parametrize(
        "params",
        [
            {"limite": 0},
            {"limite": 501},
            {"deslocamento": -1},
            {"estado": "TALVEZ"},
            {"tipo": "NAO_EXISTE"},
            {"severidade": "enorme"},
            {"operacao_id": "nao-e-uuid"},
            {"placa": "!!"},
        ],
    )
    def test_parametros_invalidos_sao_422(self, http, h, params):
        r = http.get(GLOBAL, params=params, headers=h["supervisor"])
        assert r.status_code == 422, (params, r.text)
        assert r.json()["detail"]


class TestAutenticacaoEPermissoes:
    def test_sem_token_e_401(self, http):
        assert http.get(GLOBAL).status_code == 401
        assert http.get(GLOBAL, headers={"Authorization": "Bearer lixo"}).status_code == 401

    @pytest.mark.parametrize("papel", PAPEIS)
    def test_qualquer_funcionario_ativo_consulta(self, http, h, papel):
        _finalizada_com_ocorrencia(http, h, 1)
        assert _listar(http, h, papel)["total"] == 1

    def test_funcionario_desativado_nao_consulta(self, http, h, terminal, fabrica):
        _finalizada_com_ocorrencia(http, h, 1)
        with fabrica() as uow:
            uow.funcionarios.salvar(
                replace(uow.funcionarios.obter(terminal.recepcao.id), ativo=False)
            )
            uow.commit()
        assert http.get(GLOBAL, headers=h["recepcao"]).status_code in (401, 403)


class TestResolverOcorrenciaDeOperacaoFinalizada:
    def _url(self, op, oc) -> str:
        return f"{BASE}/{op['id']}/occurrences/{oc['id']}/resolve"

    def test_supervisao_resolve_e_a_ocorrencia_continua_registrada(self, http, h, engine):
        op, oc = _finalizada_com_ocorrencia(http, h, 1)
        versao = consultar(engine, "SELECT versao FROM operacao")[0][0]
        r = http.post(self._url(op, oc), headers=h["supervisor"])
        assert r.status_code == 200, r.text
        # resolver não mexe no estado da operação nem nos recursos
        assert r.json()["estado"] == "FINALIZADO"
        assert consultar(engine, "SELECT count(*) FROM alocacao WHERE liberada_em IS NULL") == [
            (0,)
        ]
        assert consultar(engine, "SELECT versao FROM operacao")[0][0] == versao + 1

        pagina = _listar(http, h)
        assert (pagina["total"], pagina["abertas"], pagina["resolvidas"]) == (1, 0, 1)
        (item,) = pagina["itens"]
        resolvida = item["ocorrencia"]
        assert resolvida["id"] == oc["id"] and resolvida["estado"] == "RESOLVIDA"
        assert resolvida["resolvida_em"] and resolvida["resolvida_por"]
        # os dados de origem não mudaram
        for campo in ("tipo", "descricao", "criada_em", "severidade", "impacto", "responsavel_id"):
            assert resolvida[campo] == oc[campo]
        assert item["operacao"]["estado"] == "FINALIZADO"
        assert _listar(http, h, estado="ABERTA")["itens"] == []
        assert [i["ocorrencia"]["id"] for i in _listar(http, h, estado="RESOLVIDA")["itens"]] == [
            oc["id"]
        ]
        # e o histórico da operação registrou a resolução
        detalhe = http.get(f"{BASE}/{op['id']}", headers=h["supervisor"]).json()
        assert detalhe["historico"][-1]["descricao"].startswith("Ocorrência resolvida")

    def test_administrador_tambem_resolve(self, http, h):
        op, oc = _finalizada_com_ocorrencia(http, h, 1)
        assert http.post(self._url(op, oc), headers=h["administrador"]).status_code == 200
        assert _listar(http, h)["resolvidas"] == 1

    @pytest.mark.parametrize("papel", ["recepcao", "inspetor", "operador", "operador_so_carga"])
    def test_outras_funcoes_recebem_403_e_nada_muda(self, http, h, papel):
        op, oc = _finalizada_com_ocorrencia(http, h, 1)
        r = http.post(self._url(op, oc), headers=h[papel])
        assert r.status_code == 403, r.text
        assert _listar(http, h)["abertas"] == 1

    def test_sem_token_e_401(self, http, h):
        op, oc = _finalizada_com_ocorrencia(http, h, 1)
        assert http.post(self._url(op, oc)).status_code == 401

    def test_resolver_de_novo_e_409_e_nao_regrava(self, http, h, engine):
        op, oc = _finalizada_com_ocorrencia(http, h, 1)
        assert http.post(self._url(op, oc), headers=h["supervisor"]).status_code == 200
        antes = consultar(engine, "SELECT resolvida_em FROM ocorrencia")
        r = http.post(self._url(op, oc), headers=h["administrador"])
        assert r.status_code == 409, r.text
        assert r.json()["codigo"]
        assert consultar(engine, "SELECT resolvida_em FROM ocorrencia") == antes

    def test_ocorrencia_ou_operacao_inexistente_e_404(self, http, h):
        op, oc = _finalizada_com_ocorrencia(http, h, 1)
        r = http.post(f"{BASE}/{op['id']}/occurrences/{uuid4()}/resolve", headers=h["supervisor"])
        assert r.status_code == 404
        r = http.post(f"{BASE}/{uuid4()}/occurrences/{oc['id']}/resolve", headers=h["supervisor"])
        assert r.status_code == 404
        assert _listar(http, h)["abertas"] == 1

    def test_ocorrencia_de_outra_operacao_nao_e_resolvida_pelo_id_trocado(self, http, h):
        a, oa = _finalizada_com_ocorrencia(http, h, 1)
        b, _ = _finalizada_com_ocorrencia(http, h, 2)
        r = http.post(self._url(b, oa), headers=h["supervisor"])
        assert r.status_code == 404
        assert _listar(http, h)["abertas"] == 2


class TestRepositorioECasoDeUso:
    def test_limite_fora_da_faixa_e_recusado_pelo_caso_de_uso(self, fabrica):
        caso = ListarOcorrencias(fabrica)
        for limite in (0, ListarOcorrencias.LIMITE_MAXIMO + 1):
            with pytest.raises(ErroDeValidacao):
                caso.executar(limite=limite)
        with pytest.raises(ErroDeValidacao):
            caso.executar(deslocamento=-1)

    def test_repositorio_recusa_paginacao_negativa(self, fabrica):
        with fabrica() as uow, pytest.raises(ErroDeUso):
            uow.operacoes.listar_ocorrencias(FiltroDeOcorrencias(), limite=-1)

    def test_a_consulta_nao_atrapalha_ler_e_salvar_a_mesma_operacao_na_mesma_unidade(
        self, http, h, fabrica, terminal, relogio_fixo
    ):
        """A consulta não rastreia: depois dela, ``obter`` + ``salvar`` seguem normais."""
        from app.application.casos_de_uso import ComandoResolverOcorrencia, ResolverOcorrencia

        op, oc = _finalizada_com_ocorrencia(http, h, 1)
        with fabrica() as uow:
            pagina = uow.operacoes.listar_ocorrencias(FiltroDeOcorrencias(), limite=10)
            assert pagina.total == 1
            operacao = uow.operacoes.obter(pagina.itens[0].operacao_id)
            assert len(operacao.ocorrencias) == 1
            uow.operacoes.salvar(operacao)  # nada mudou: não pode estourar
        ResolverOcorrencia(fabrica, relogio_fixo).executar(
            ComandoResolverOcorrencia(
                operacao_id=pagina.itens[0].operacao_id,
                ocorrencia_id=pagina.itens[0].ocorrencia.id,
                responsavel_id=terminal.supervisor.id,
            )
        )
        assert ListarOcorrencias(fabrica).executar().resolvidas == 1
