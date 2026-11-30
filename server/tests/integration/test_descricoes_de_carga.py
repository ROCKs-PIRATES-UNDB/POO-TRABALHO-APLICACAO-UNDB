"""Melhoria 3 · ``GET /operations/cargo-descriptions``: descrições de carga já usadas.

Cobre: retorno e formato, agrupamento ignorando caixa e espaços (sem normalizar acentos), grafia
ORIGINAL mais recente, ranking por frequência, desempate por recência e depois determinístico,
canceladas fora da conta, descrições com mais de 120 caracteres fora, limite de 50, histórico vazio,
401/403 (a permissão vem antes da consulta), a rota não ser lida como ``/{operacao_id}``, e que a
consulta é uma agregação só, sem N+1 e sem gravar nada.
"""

from __future__ import annotations

from datetime import timedelta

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
ROTA = f"{BASE}/cargo-descriptions"
CHEGADA = {
    "caracteristicas": ["comum"],
    "tipo": "descarga",
    "documentacao_regular": True,
    "exige_inspecao": False,
    "transportadora": "Transportes Alfa",
    "motorista": {"nome": "Maria da Silva", "documento": "123.456.789-09"},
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
    """Cada chegada usa uma placa nova (uma operação ativa por caminhão)."""

    def __init__(self, http, h, relogio_fixo):
        self.http, self.h, self.relogio = http, h, relogio_fixo
        self._placas = 0

    def chegar(self, descricao: str) -> dict:
        self._placas += 1
        corpo = CHEGADA | {"placa": f"TST{self._placas:04d}", "descricao_carga": descricao}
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


def _descricoes(http, h, papel: str = "recepcao", **consulta) -> list[str]:
    r = http.get(ROTA, params=consulta, headers=h[papel])
    assert r.status_code == 200, r.text
    return r.json()["descricoes"]


class TestRetornoERanking:
    def test_historico_vazio_e_200_com_lista_vazia(self, http, h, engine):
        assert contar(engine, "operacao") == 0
        r = http.get(ROTA, headers=h["recepcao"])
        assert r.status_code == 200
        assert r.json() == {"descricoes": []}

    def test_formato_so_a_lista_de_textos(self, http, h, cenario):
        cenario.chegar("Soja a granel")
        r = http.get(ROTA, headers=h["recepcao"])
        assert r.json() == {"descricoes": ["Soja a granel"]}

    def test_mais_frequente_primeiro(self, http, h, cenario):
        for texto, vezes in (("Beta", 1), ("Alfa", 3), ("Gama", 2)):
            for _ in range(vezes):
                cenario.chegar(texto)
                cenario.depois()
        assert _descricoes(http, h) == ["Alfa", "Gama", "Beta"]

    def test_empate_na_frequencia_vence_a_mais_recente(self, http, h, cenario):
        for texto in ("Antiga", "Meio", "Recente"):
            cenario.chegar(texto)
            cenario.depois()
        assert _descricoes(http, h) == ["Recente", "Meio", "Antiga"]

    def test_empate_total_e_deterministico(self, http, h, cenario):
        # Mesma chegada_em (relógio parado): a ordem cai na chave normalizada e é estável.
        for texto in ("Cebola", "abacaxi", "Banana"):
            cenario.chegar(texto)
        primeira = _descricoes(http, h)
        assert primeira == ["abacaxi", "Banana", "Cebola"]
        assert all(_descricoes(http, h) == primeira for _ in range(3))

    def test_o_limite_e_50_e_nao_e_parametro(self, http, h, cenario):
        for n in range(55):
            cenario.chegar(f"Carga {n:02d}")
            cenario.depois(1)
        assert len(_descricoes(http, h)) == 50
        assert len(_descricoes(http, h, limite=3, limit=3)) == 50
        # as 5 mais antigas (menos recentes no empate) ficam de fora
        assert "Carga 00" not in _descricoes(http, h)
        assert "Carga 54" in _descricoes(http, h)


class TestAgrupamento:
    def test_caixa_e_espacos_nao_distinguem(self, http, h, cenario):
        cenario.chegar("Soja a granel")
        cenario.depois()
        cenario.chegar("  SOJA   A  GRANEL ")
        cenario.depois()
        cenario.chegar("outra coisa")
        # "Soja a granel" (2x; a mais recente é a variante em caixa alta) vem antes de "outra coisa"
        assert _descricoes(http, h) == ["  SOJA   A  GRANEL ".strip(), "outra coisa"]

    def test_devolve_a_variante_original_mais_recente_sem_reconstruir(self, http, h, cenario):
        cenario.chegar("soja a granel")
        cenario.depois()
        cenario.chegar("Soja A Granel")
        cenario.depois()
        # a mais recente é a que sai, exatamente como foi armazenada
        assert _descricoes(http, h) == ["Soja A Granel"]
        cenario.depois()
        cenario.chegar("SOJA A GRANEL")
        assert _descricoes(http, h) == ["SOJA A GRANEL"]

    def test_o_grupo_soma_as_variantes_na_frequencia(self, http, h, cenario):
        cenario.chegar("Milho")
        cenario.depois()
        cenario.chegar("milho")
        cenario.depois()
        cenario.chegar("Trigo")
        cenario.depois()
        cenario.chegar("Trigo")  # 2 x 2: desempata pela recência
        assert _descricoes(http, h)[0] == "Trigo"
        cenario.depois()
        cenario.chegar("MILHO")
        assert _descricoes(http, h) == ["MILHO", "Trigo"]

    def test_acentos_nao_sao_normalizados(self, http, h, cenario):
        cenario.chegar("Café")
        cenario.depois()
        cenario.chegar("Cafe")
        assert sorted(_descricoes(http, h)) == ["Cafe", "Café"]


class TestExclusoes:
    def test_cancelada_nao_conta_na_frequencia(self, http, h, cenario):
        cenario.chegar("Alfa")
        cenario.depois()
        canceladas = [cenario.chegar("Beta") for _ in range(3)]
        for op in canceladas:
            cenario.cancelar(op)
        cenario.depois()
        cenario.chegar("Beta")
        # Beta válida 1x e Alfa 1x: Beta é a mais recente; as 3 canceladas não contam
        assert _descricoes(http, h) == ["Beta", "Alfa"]

    def test_so_canceladas_a_descricao_nem_aparece(self, http, h, cenario):
        cenario.cancelar(cenario.chegar("Fantasma"))
        cenario.chegar("Real")
        assert _descricoes(http, h) == ["Real"]

    def test_cancelada_mais_recente_nao_define_a_variante(self, http, h, cenario):
        cenario.chegar("soja")
        cenario.depois()
        cenario.cancelar(cenario.chegar("SOJA"))
        assert _descricoes(http, h) == ["soja"]

    def test_mais_de_120_caracteres_fica_de_fora(self, http, h, cenario):
        cenario.chegar("x" * 121)
        cenario.chegar("y" * 120)
        assert _descricoes(http, h) == ["y" * 120]

    def test_120_com_espacos_nas_pontas_conta_pelo_texto_sem_eles(self, http, h, cenario):
        cenario.chegar("  " + "z" * 120 + "  ")
        assert len(_descricoes(http, h)) == 1


class TestAcesso:
    def test_sem_token_responde_401(self, http):
        assert http.get(ROTA).status_code == 401

    def test_token_invalido_responde_401(self, http):
        assert http.get(ROTA, headers={"Authorization": "Bearer x"}).status_code == 401

    @pytest.mark.parametrize("papel", ["recepcao", "supervisor", "administrador"])
    def test_quem_registra_chegada_consulta(self, http, h, cenario, papel):
        cenario.chegar("Alfa")
        assert _descricoes(http, h, papel) == ["Alfa"]

    @pytest.mark.parametrize("papel", ["inspetor", "operador", "operador_so_carga"])
    def test_quem_nao_registra_chegada_recebe_403_sem_vazar_nada(self, http, h, cenario, papel):
        cenario.chegar("Carga Secreta")
        r = http.get(ROTA, headers=h[papel])
        assert r.status_code == 403
        assert "Secreta" not in r.text
        assert "descricoes" not in r.text


class TestRota:
    def test_nao_e_lida_como_id_de_operacao(self, http, h):
        r = http.get(ROTA, headers=h["recepcao"])
        assert r.status_code == 200  # e não 422 de UUID inválido

    def test_a_consulta_de_operacao_por_id_continua_a_funcionar(self, http, h, cenario):
        op = cenario.chegar("Alfa")
        r = http.get(f"{BASE}/{op['id']}", headers=h["recepcao"])
        assert r.status_code == 200

    def test_id_malformado_continua_422(self, http, h):
        assert http.get(f"{BASE}/nao-e-uuid", headers=h["recepcao"]).status_code == 422

    def test_so_aceita_get(self, http, h):
        assert http.post(ROTA, json={}, headers=h["recepcao"]).status_code == 405

    def test_o_contrato_openapi_descreve_a_rota(self, http):
        spec = http.app.openapi()
        assert "get" in spec["paths"]["/api/v1/operations/cargo-descriptions"]
        assert "post" not in spec["paths"]["/api/v1/operations/cargo-descriptions"]
        assert "DescricoesDeCargaResposta" in spec["components"]["schemas"]


class TestSoLeituraEUmaConsulta:
    @staticmethod
    def _capturar(engine):
        instrucoes: list[str] = []

        def capturar(_conexao, _cursor, instrucao, *_resto):
            instrucoes.append(" ".join(instrucao.lower().split()))

        event.listen(engine, "before_cursor_execute", capturar)
        return instrucoes, lambda: event.remove(engine, "before_cursor_execute", capturar)

    def test_nao_emite_nenhum_comando_de_escrita(self, http, h, cenario, engine):
        cenario.chegar("Alfa")
        instrucoes, parar = self._capturar(engine)
        try:
            assert _descricoes(http, h) == ["Alfa"]
        finally:
            parar()
        escritas = [
            i for i in instrucoes if i.startswith(("insert", "update", "delete", "truncate"))
        ]
        assert escritas == []
        assert any("from operacao" in i for i in instrucoes), "a consulta não chegou ao banco"

    def test_as_tabelas_nao_mudam(self, http, h, cenario, engine):
        cenario.chegar("Alfa")
        antes = {t: contar(engine, t) for t in TABELAS}
        for _ in range(3):
            _descricoes(http, h)
        assert {t: contar(engine, t) for t in TABELAS} == antes

    def test_agregacao_e_limite_no_banco_em_uma_consulta(self, http, h, cenario, engine):
        for n in range(60):
            cenario.chegar(f"Carga {n:02d}")
        instrucoes, parar = self._capturar(engine)
        try:
            assert len(_descricoes(http, h)) == 50
        finally:
            parar()
        consultas = [i for i in instrucoes if "from operacao" in i]
        assert len(consultas) == 1
        sql = consultas[0]
        for trecho in ("group by", "count(", "order by", "limit", "cancelada"):
            assert trecho in sql, trecho

    def test_a_quantidade_de_consultas_nao_cresce_com_o_historico(self, http, h, cenario, engine):
        def emitidas() -> int:
            instrucoes, parar = self._capturar(engine)
            try:
                assert http.get(ROTA, headers=h["recepcao"]).status_code == 200
            finally:
                parar()
            return len(instrucoes)

        cenario.chegar("Uma")
        poucas = emitidas()
        for n in range(20):
            cenario.chegar(f"Outra {n}")
        assert emitidas() == poucas
