"""Melhoria 1 · ``GET /drivers/lookup``: motorista já cadastrado, pelo documento (busca exata).

Cobre: achado/não achado (200 nos dois), documentos em grafias equivalentes, nenhuma correspondência
parcial, 401 sem token, 403 para quem não registra chegada, 422 para documento inválido (sem ecoar o
valor), e que a consulta nunca grava nada nem muda a regra D4-M da chegada.
"""

from __future__ import annotations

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
BUSCA = "/api/v1/drivers/lookup"
CHEGADA = {
    "transportadora": "Rota Sul",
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


def _chegar(http, h, placa: str, nome: str, documento: str):
    corpo = CHEGADA | {"placa": placa, "motorista": {"nome": nome, "documento": documento}}
    return http.post(BASE, json=corpo, headers=h["recepcao"])


def _buscar(http, h, documento: str, papel: str = "recepcao"):
    return http.get(BUSCA, params={"documento": documento}, headers=h[papel])


@pytest.fixture
def cadastrado(http, h) -> dict:
    """Um motorista que já chegou antes (cadastro criado pela própria chegada)."""
    r = _chegar(http, h, "ABC1D23", "Maria da Silva", "123.456.789-09")
    assert r.status_code == 201, r.text
    return r.json()["motorista"]


class TestEncontrado:
    def test_devolve_o_motorista_cadastrado(self, http, h, cadastrado):
        r = _buscar(http, h, "12345678909")
        assert r.status_code == 200, r.text
        assert r.json() == {
            "motorista": {
                "id": cadastrado["id"],
                "nome": "Maria da Silva",
                "documento": "12345678909",
            }
        }

    def test_so_expoe_id_nome_e_documento(self, http, h, cadastrado):
        r = _buscar(http, h, "12345678909")
        assert set(r.json()["motorista"]) == {"id", "nome", "documento"}

    @pytest.mark.parametrize(
        "grafia",
        ["12345678909", "123.456.789-09", " 123 456 789 09 ", "123.456.789/09", "123456789-09"],
    )
    def test_grafias_equivalentes_do_mesmo_documento(self, http, h, cadastrado, grafia):
        r = _buscar(http, h, grafia)
        assert r.status_code == 200
        assert r.json()["motorista"]["id"] == cadastrado["id"]

    def test_documento_com_letras_ignora_a_caixa(self, http, h):
        # RG/CNH estrangeira com letras: a forma canônica é em maiúsculas (D4-M).
        _chegar(http, h, "XYZ9A87", "João Pereira", "ab-12345")
        r = _buscar(http, h, "AB12345")
        assert r.json()["motorista"]["nome"] == "João Pereira"
        assert _buscar(http, h, "ab 12345").json()["motorista"]["nome"] == "João Pereira"

    def test_o_nome_devolvido_e_o_do_cadastro_mesmo_apos_chegada_com_outro_nome(
        self, http, h, cadastrado
    ):
        # D4-M: com o mesmo documento o cadastro é reaproveitado e o nome gravado permanece.
        r = _chegar(http, h, "DEF2G34", "Maria S. Silva", "12345678909")
        assert r.status_code == 201
        assert _buscar(http, h, "12345678909").json()["motorista"]["nome"] == "Maria da Silva"


class TestNaoEncontrado:
    def test_documento_inexistente_e_200_com_motorista_nulo(self, http, h, cadastrado):
        r = _buscar(http, h, "99999999999")
        assert r.status_code == 200
        assert r.json() == {"motorista": None}

    def test_banco_sem_motoristas(self, http, h):
        r = _buscar(http, h, "12345678909")
        assert r.status_code == 200
        assert r.json() == {"motorista": None}

    @pytest.mark.parametrize(
        "parcial",
        ["123", "12345", "1234567890", "123456789091", "2345678909", "456.789-09", "1%", "12%"],
    )
    def test_nao_ha_busca_parcial(self, http, h, cadastrado, parcial):
        r = _buscar(http, h, parcial)
        assert r.status_code == 200, r.text
        assert r.json() == {"motorista": None}


class TestAcesso:
    def test_sem_token_responde_401(self, http, cadastrado):
        r = http.get(BUSCA, params={"documento": "12345678909"})
        assert r.status_code == 401
        assert r.json()["codigo"] == "NAO_AUTENTICADO"

    def test_token_invalido_responde_401(self, http, cadastrado):
        r = http.get(
            BUSCA, params={"documento": "12345678909"}, headers={"Authorization": "Bearer x"}
        )
        assert r.status_code == 401

    @pytest.mark.parametrize("papel", ["recepcao", "supervisor", "administrador"])
    def test_quem_registra_chegada_consulta(self, http, h, cadastrado, papel):
        assert _buscar(http, h, "12345678909", papel).status_code == 200

    @pytest.mark.parametrize("papel", ["inspetor", "operador", "operador_so_carga"])
    def test_quem_nao_registra_chegada_recebe_403(self, http, h, cadastrado, papel):
        r = _buscar(http, h, "12345678909", papel)
        assert r.status_code == 403
        assert "12345678909" not in r.text
        assert "Maria" not in r.text

    def test_a_permissao_vem_antes_do_cadastro(self, http, h, cadastrado):
        # 403 mesmo para documento que não existe: o papel nunca descobre se o documento existe.
        assert _buscar(http, h, "99999999999", "operador").status_code == 403


class TestValidacao:
    def test_sem_o_parametro_documento(self, http, h):
        r = http.get(BUSCA, headers=h["recepcao"])
        assert r.status_code == 422

    def test_documento_vazio(self, http, h):
        assert _buscar(http, h, "").status_code == 422

    # "%" e "_" (curingas de LIKE) não são letra nem dígito: documento inválido, nunca um padrão.
    @pytest.mark.parametrize("so_pontuacao", ["...", "---", " - . ", "/", "%", "_", "%%"])
    def test_documento_sem_letras_nem_digitos(self, http, h, so_pontuacao):
        r = _buscar(http, h, so_pontuacao)
        assert r.status_code == 422
        assert r.json()["codigo"] == "DADO_INVALIDO"

    def test_o_erro_nao_ecoa_o_valor_enviado(self, http, h):
        r = _buscar(http, h, "###SEGREDO###")  # vira "SEGREDO": válido, sem ecoar a grafia original
        assert r.status_code == 200
        assert "###" not in r.text
        invalido = _buscar(http, h, "  ###  ")
        assert invalido.status_code == 422
        assert "###" not in invalido.text

    def test_campo_desconhecido_na_query_e_ignorado_sem_efeito(self, http, h, cadastrado):
        r = http.get(BUSCA, params={"documento": "12345678909", "nome": "X"}, headers=h["recepcao"])
        assert r.status_code == 200
        assert r.json()["motorista"]["nome"] == "Maria da Silva"


class TestSoLeitura:
    def test_nao_emite_nenhum_comando_de_escrita(self, http, h, cadastrado, engine):
        instrucoes: list[str] = []

        def capturar(_conexao, _cursor, instrucao, *_resto):
            instrucoes.append(" ".join(instrucao.lower().split()))

        event.listen(engine, "before_cursor_execute", capturar)
        try:
            for doc in ("12345678909", "99999999999"):
                assert _buscar(http, h, doc).status_code == 200
        finally:
            event.remove(engine, "before_cursor_execute", capturar)
        escritas = [
            i for i in instrucoes if i.startswith(("insert", "update", "delete", "truncate"))
        ]
        assert escritas == []
        assert any("from motorista" in i for i in instrucoes), "a consulta não chegou ao banco"

    def test_as_tabelas_nao_mudam(self, http, h, cadastrado, engine):
        antes = {t: contar(engine, t) for t in TABELAS}
        for doc in ("12345678909", "99999999999", "123.456.789-09"):
            _buscar(http, h, doc)
        assert {t: contar(engine, t) for t in TABELAS} == antes

    def test_consultar_antes_nao_cria_motorista_na_chegada_seguinte(self, http, h, engine):
        assert _buscar(http, h, "55566677788").json() == {"motorista": None}
        assert contar(engine, "motorista") == 0
        # A chegada decide sozinha (D4-M): cria o cadastro uma única vez.
        assert _chegar(http, h, "AAA1B11", "Carlos Lima", "555.666.777-88").status_code == 201
        assert _chegar(http, h, "BBB2C22", "Carlos Lima", "55566677788").status_code == 201
        assert contar(engine, "motorista") == 1
        assert _buscar(http, h, "555.666.777-88").json()["motorista"]["nome"] == "Carlos Lima"
