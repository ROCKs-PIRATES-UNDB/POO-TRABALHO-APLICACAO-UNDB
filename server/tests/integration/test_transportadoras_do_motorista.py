"""Melhoria 2 · ``GET /drivers/{id}/carriers``: transportadoras do histórico do motorista.

Cobre: ranking por frequência, desempate por recência e depois por nome, limite fixo de 5,
operações canceladas fora da conta, agrupamento pela identidade da transportadora (D3-T), motorista
sem histórico ou inexistente (200 e lista vazia), 401/403 (a permissão vem antes da consulta), id
inválido (422), o formato mínimo da resposta, e que a consulta é uma agregação só, sem N+1 e sem
gravar nada.
"""

from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from tests.integration.apoio_b5 import (
    LOGINS,
    app_com_acesso,
    contar,
    credenciar,
    entrar,
    preparar,
    relogio,
)

BASE = "/api/v1/operations"
MOTORISTAS = "/api/v1/drivers"
DOC_MARIA = "123.456.789-09"
DOC_JOAO = "987.654.321-00"
CHEGADA = {
    "descricao_carga": "Soja a granel",
    "caracteristicas": ["comum"],
    "tipo": "descarga",
    "documentacao_regular": True,
    "exige_inspecao": False,
}
TABELAS = (
    "motorista",
    "operacao",
    "transportadora",
    "caminhao",
    "historico_evento",
    "ocorrencia",
    "alocacao",
    "funcionario",
    "credencial",
)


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


class Cenario:
    """Monta histórico pela API: cada chegada usa uma placa nova (uma operação ativa por caminhão),
    então o mesmo motorista acumula várias operações sem precisar liberá-las."""

    def __init__(self, http, h, relogio_fixo):
        self.http, self.h, self.relogio = http, h, relogio_fixo
        self._placas = 0

    def chegar(self, transportadora: str, documento: str = DOC_MARIA, nome: str = "Maria da Silva"):
        self._placas += 1
        placa = f"TST{self._placas:04d}"
        corpo = CHEGADA | {
            "placa": placa,
            "transportadora": transportadora,
            "motorista": {"nome": nome, "documento": documento},
        }
        r = self.http.post(BASE, json=corpo, headers=self.h["recepcao"])
        assert r.status_code == 201, r.text
        return r.json()

    def cancelar(self, operacao: dict) -> None:
        r = self.http.post(
            f"{BASE}/{operacao['id']}/cancel",
            json={"motivo": "Desistiu da carga"},
            headers=self.h["recepcao"],
        )
        assert r.status_code in (200, 201), r.text

    def depois(self, minutos: int = 10) -> None:
        self.relogio.avancar(timedelta(minutes=minutos))


@pytest.fixture
def cenario(http, h, relogio_fixo) -> Cenario:
    return Cenario(http, h, relogio_fixo)


def _carriers(http, h, motorista_id, papel: str = "recepcao", **consulta):
    return http.get(f"{MOTORISTAS}/{motorista_id}/carriers", params=consulta, headers=h[papel])


def _nomes(r) -> list[str]:
    assert r.status_code == 200, r.text
    return [t["nome"] for t in r.json()["transportadoras"]]


def _resumo(r) -> list[tuple[str, int]]:
    assert r.status_code == 200, r.text
    return [(t["nome"], t["ocorrencias"]) for t in r.json()["transportadoras"]]


class TestRanking:
    def test_mais_frequente_primeiro(self, http, h, cenario):
        for nome, vezes in (("Beta", 1), ("Alfa", 3), ("Gama", 2)):
            for _ in range(vezes):
                cenario.chegar(nome)
                cenario.depois()
        motorista_id = cenario.chegar("Alfa")["motorista"]["id"]
        r = _carriers(http, h, motorista_id)
        assert _resumo(r) == [("Alfa", 4), ("Gama", 2), ("Beta", 1)]

    def test_empate_na_frequencia_vence_a_operacao_mais_recente(self, http, h, cenario):
        cenario.chegar("Antiga")
        cenario.depois()
        cenario.chegar("Meio")
        cenario.depois()
        motorista_id = cenario.chegar("Recente")["motorista"]["id"]
        assert _nomes(_carriers(http, h, motorista_id)) == ["Recente", "Meio", "Antiga"]

    def test_a_recencia_e_da_ultima_operacao_da_transportadora_nao_da_primeira(
        self, http, h, cenario
    ):
        cenario.chegar("Velha")  # t0
        cenario.depois()
        cenario.chegar("Nova")  # t1
        cenario.depois()
        motorista_id = cenario.chegar("Velha")["motorista"]["id"]  # t2: Velha volta a ser a última
        r = _carriers(http, h, motorista_id)
        assert _resumo(r) == [("Velha", 2), ("Nova", 1)]

    def test_empate_total_ordena_por_nome_sem_diferenciar_caixa(self, http, h, cenario):
        # Mesmo instante de chegada (o relógio não anda): só o nome desempata.
        for nome in ("bravo", "Charlie", "alfa"):
            cenario.chegar(nome)
        motorista_id = cenario.chegar("Delta")["motorista"]["id"]
        assert _nomes(_carriers(http, h, motorista_id)) == ["alfa", "bravo", "Charlie", "Delta"]

    def test_a_ordem_e_estavel_entre_chamadas(self, http, h, cenario):
        for nome in ("bravo", "Charlie", "alfa", "Delta"):
            motorista_id = cenario.chegar(nome)["motorista"]["id"]
        primeira = _nomes(_carriers(http, h, motorista_id))
        for _ in range(3):
            assert _nomes(_carriers(http, h, motorista_id)) == primeira


class TestLimite:
    def test_no_maximo_cinco_e_sai_a_menos_frequente(self, http, h, cenario):
        # Seis transportadoras com 6, 5, 4, 3, 2 e 1 operações: a sexta (1) fica de fora.
        for posicao, nome in enumerate(("T1", "T2", "T3", "T4", "T5", "T6")):
            for _ in range(6 - posicao):
                motorista_id = cenario.chegar(nome)["motorista"]["id"]
                cenario.depois(1)
        r = _carriers(http, h, motorista_id)
        assert _resumo(r) == [("T1", 6), ("T2", 5), ("T3", 4), ("T4", 3), ("T5", 2)]

    def test_o_limite_nao_e_parametro_da_consulta(self, http, h, cenario):
        for n in range(7):
            motorista_id = cenario.chegar(f"Transp {n}")["motorista"]["id"]
        for param in ({"limite": 100}, {"limit": 100}, {"limite": 1}):
            assert len(_carriers(http, h, motorista_id, **param).json()["transportadoras"]) == 5

    def test_menos_de_cinco_devolve_so_as_que_existem(self, http, h, cenario):
        cenario.chegar("Unica")
        motorista_id = cenario.chegar("Unica")["motorista"]["id"]
        assert _resumo(_carriers(http, h, motorista_id)) == [("Unica", 2)]


class TestCanceladas:
    def test_operacao_cancelada_nao_conta_na_frequencia(self, http, h, cenario):
        # Alfa: 1 válida + 3 canceladas. Beta: 2 válidas. Com as canceladas, Alfa ganharia (4 a 2).
        cenario.chegar("Alfa")
        for _ in range(3):
            cenario.cancelar(cenario.chegar("Alfa"))
        cenario.chegar("Beta")
        motorista_id = cenario.chegar("Beta")["motorista"]["id"]
        assert _resumo(_carriers(http, h, motorista_id)) == [("Beta", 2), ("Alfa", 1)]

    def test_so_canceladas_a_transportadora_nem_aparece(self, http, h, cenario):
        cenario.cancelar(cenario.chegar("Fantasma"))
        motorista_id = cenario.chegar("Real")["motorista"]["id"]
        assert _nomes(_carriers(http, h, motorista_id)) == ["Real"]

    def test_cancelada_mais_recente_nao_vence_o_desempate(self, http, h, cenario):
        cenario.chegar("Alfa")  # válida, mais antiga
        cenario.depois()
        cenario.chegar("Beta")  # válida, mais nova que a de Alfa
        cenario.depois()
        # Alfa tem a chegada MAIS recente de todas, mas cancelada: não pode puxá-la para a frente.
        cenario.cancelar(cenario.chegar("Alfa"))
        motorista_id = cenario.chegar("Gama")["motorista"]["id"]
        assert _nomes(_carriers(http, h, motorista_id)) == ["Gama", "Beta", "Alfa"]

    def test_motorista_so_com_canceladas_fica_sem_sugestoes(self, http, h, cenario):
        operacao = cenario.chegar("Alfa")
        cenario.cancelar(operacao)
        r = _carriers(http, h, operacao["motorista"]["id"])
        assert r.status_code == 200
        assert r.json() == {"transportadoras": []}

    def test_operacao_ativa_e_valida_e_conta(self, http, h, cenario):
        # Nenhuma operação liberada: todas seguem ativas, e valem.
        cenario.chegar("Alfa")
        motorista_id = cenario.chegar("Alfa")["motorista"]["id"]
        assert _resumo(_carriers(http, h, motorista_id)) == [("Alfa", 2)]


class TestAgrupamento:
    def test_mesma_transportadora_em_grafias_diferentes_e_uma_so(self, http, h, cenario):
        primeira = cenario.chegar("Rota Sul")
        cenario.chegar("ROTA SUL")
        motorista_id = cenario.chegar("rota   sul")["motorista"]["id"]
        r = _carriers(http, h, motorista_id)
        itens = r.json()["transportadoras"]
        assert len(itens) == 1
        assert itens[0]["ocorrencias"] == 3
        # O nome e o id são os da transportadora gravada primeiro (D3-T).
        assert itens[0]["nome"] == "Rota Sul"
        assert itens[0]["id"] == primeira["transportadora"]["id"]

    def test_o_historico_e_do_motorista_nao_de_outro(self, http, h, cenario):
        cenario.chegar("Da Maria", DOC_MARIA, "Maria da Silva")
        cenario.chegar("Da Maria", DOC_MARIA, "Maria da Silva")
        joao = cenario.chegar("Do Joao", DOC_JOAO, "Joao Souza")
        maria = cenario.chegar("Da Maria", DOC_MARIA, "Maria da Silva")
        assert _resumo(_carriers(http, h, joao["motorista"]["id"])) == [("Do Joao", 1)]
        assert _resumo(_carriers(http, h, maria["motorista"]["id"])) == [("Da Maria", 3)]

    def test_a_consulta_e_pelo_id_o_nome_do_motorista_nao_importa(self, http, h, cenario):
        cenario.chegar("Alfa", DOC_MARIA, "Maria da Silva")
        # O mesmo documento com outro nome é o mesmo motorista (D4-M): mesmo histórico.
        outra = cenario.chegar("Alfa", "12345678909", "Maria S.")
        assert _resumo(_carriers(http, h, outra["motorista"]["id"])) == [("Alfa", 2)]

    def test_o_mesmo_nome_com_outro_documento_e_outro_motorista(self, http, h, cenario):
        cenario.chegar("Alfa", DOC_MARIA, "Maria da Silva")
        homonima = cenario.chegar("Beta", DOC_JOAO, "Maria da Silva")
        assert _nomes(_carriers(http, h, homonima["motorista"]["id"])) == ["Beta"]


class TestSemHistorico:
    def test_motorista_inexistente_e_200_com_lista_vazia(self, http, h):
        r = _carriers(http, h, uuid4())
        assert r.status_code == 200
        assert r.json() == {"transportadoras": []}

    def test_banco_sem_nenhuma_operacao(self, http, h, engine):
        assert contar(engine, "operacao") == 0
        assert _carriers(http, h, uuid4()).json() == {"transportadoras": []}


class TestResposta:
    def test_so_expoe_id_nome_e_ocorrencias(self, http, h, cenario):
        motorista_id = cenario.chegar("Alfa")["motorista"]["id"]
        corpo = _carriers(http, h, motorista_id).json()
        assert set(corpo) == {"transportadoras"}
        assert set(corpo["transportadoras"][0]) == {"id", "nome", "ocorrencias"}

    def test_nada_do_motorista_nem_datas_na_resposta(self, http, h, cenario):
        motorista_id = cenario.chegar("Alfa")["motorista"]["id"]
        texto = _carriers(http, h, motorista_id).text
        for proibido in ("Maria", "12345678909", "chegada", "documento", "placa"):
            assert proibido not in texto

    def test_o_contrato_openapi_descreve_a_rota(self, http):
        caminho = http.app.openapi()["paths"]["/api/v1/drivers/{motorista_id}/carriers"]["get"]
        resposta = caminho["responses"]["200"]["content"]["application/json"]["schema"]
        assert resposta["$ref"].endswith("/TransportadorasDoMotoristaResposta")
        esquemas = http.app.openapi()["components"]["schemas"]
        item = esquemas["TransportadoraSugeridaResposta"]["properties"]
        assert set(item) == {"id", "nome", "ocorrencias"}
        assert "limite" not in str(caminho.get("parameters"))


class TestAcesso:
    def test_sem_token_responde_401(self, http):
        r = http.get(f"{MOTORISTAS}/{uuid4()}/carriers")
        assert r.status_code == 401
        assert r.json()["codigo"] == "NAO_AUTENTICADO"

    def test_token_invalido_responde_401(self, http):
        r = http.get(f"{MOTORISTAS}/{uuid4()}/carriers", headers={"Authorization": "Bearer x"})
        assert r.status_code == 401

    @pytest.mark.parametrize("papel", ["recepcao", "supervisor", "administrador"])
    def test_quem_registra_chegada_consulta(self, http, h, cenario, papel):
        motorista_id = cenario.chegar("Alfa")["motorista"]["id"]
        assert _nomes(_carriers(http, h, motorista_id, papel)) == ["Alfa"]

    @pytest.mark.parametrize("papel", ["inspetor", "operador", "operador_so_carga"])
    def test_quem_nao_registra_chegada_recebe_403_sem_vazar_nada(self, http, h, cenario, papel):
        motorista_id = cenario.chegar("Transportadora Secreta")["motorista"]["id"]
        r = _carriers(http, h, motorista_id, papel)
        assert r.status_code == 403
        assert "Secreta" not in r.text
        assert "ocorrencias" not in r.text

    def test_a_permissao_vem_antes_da_consulta(self, http, h):
        # 403 mesmo para um id que não existe: o papel nunca descobre se o motorista existe.
        assert _carriers(http, h, uuid4(), "operador").status_code == 403


class TestValidacao:
    @pytest.mark.parametrize("invalido", ["nao-e-um-uuid", "00000000-0000-0000-0000-00000000000"])
    def test_id_malformado_e_422_no_padrao_da_api(self, http, h, invalido):
        r = http.get(f"{MOTORISTAS}/{invalido}/carriers", headers=h["recepcao"])
        assert r.status_code == 422
        assert invalido not in r.text  # o valor enviado não volta na resposta

    def test_o_caminho_de_lookup_continua_a_funcionar(self, http, h, cenario):
        # "/lookup" e "/{id}/carriers" convivem: nenhum captura o outro.
        cenario.chegar("Alfa")
        r = http.get(f"{MOTORISTAS}/lookup", params={"documento": DOC_MARIA}, headers=h["recepcao"])
        assert r.status_code == 200
        assert r.json()["motorista"]["nome"] == "Maria da Silva"


class TestSoLeituraEUmaConsulta:
    @staticmethod
    def _capturar(engine):
        instrucoes: list[str] = []

        def capturar(_conexao, _cursor, instrucao, *_resto):
            instrucoes.append(" ".join(instrucao.lower().split()))

        event.listen(engine, "before_cursor_execute", capturar)
        return instrucoes, lambda: event.remove(engine, "before_cursor_execute", capturar)

    def test_nao_emite_nenhum_comando_de_escrita(self, http, h, cenario, engine):
        motorista_id = cenario.chegar("Alfa")["motorista"]["id"]
        instrucoes, parar = self._capturar(engine)
        try:
            assert _carriers(http, h, motorista_id).status_code == 200
            assert _carriers(http, h, uuid4()).status_code == 200
        finally:
            parar()
        escritas = [
            i for i in instrucoes if i.startswith(("insert", "update", "delete", "truncate"))
        ]
        assert escritas == []
        assert any("from operacao" in i for i in instrucoes), "a consulta não chegou ao banco"

    def test_as_tabelas_nao_mudam(self, http, h, cenario, engine):
        motorista_id = cenario.chegar("Alfa")["motorista"]["id"]
        antes = {t: contar(engine, t) for t in TABELAS}
        for _ in range(3):
            _carriers(http, h, motorista_id)
            _carriers(http, h, uuid4())
        assert {t: contar(engine, t) for t in TABELAS} == antes

    def test_a_agregacao_e_o_limite_acontecem_no_banco(self, http, h, cenario, engine):
        for n in range(8):
            motorista_id = cenario.chegar(f"Transp {n}")["motorista"]["id"]
        instrucoes, parar = self._capturar(engine)
        try:
            assert len(_carriers(http, h, motorista_id).json()["transportadoras"]) == 5
        finally:
            parar()
        consultas = [i for i in instrucoes if "from operacao" in i]
        assert len(consultas) == 1
        sql = consultas[0]
        for trecho in ("group by", "count(", "order by", "limit", "cancelada"):
            assert trecho in sql, trecho

    def test_a_quantidade_de_consultas_nao_cresce_com_as_transportadoras(
        self, http, h, cenario, engine
    ):
        def emitidas(motorista_id) -> int:
            instrucoes, parar = self._capturar(engine)
            try:
                assert _carriers(http, h, motorista_id).status_code == 200
            finally:
                parar()
            return len(instrucoes)

        um = cenario.chegar("Uma", DOC_JOAO, "Joao Souza")["motorista"]["id"]
        for n in range(5):
            cinco = cenario.chegar(f"Varias {n}")["motorista"]["id"]
        assert emitidas(um) == emitidas(cinco)
