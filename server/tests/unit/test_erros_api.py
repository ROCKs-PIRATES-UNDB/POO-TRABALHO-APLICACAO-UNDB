"""Tradução de erros em HTTP (B5): status e corpo por tipo de erro, sem vazar detalhe interno."""

from __future__ import annotations

import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.erros import BancoNaoConfigurado, registrar_tratadores
from app.application.erros import (
    CodigoDeRecursoJaCadastrado,
    ConflitoDeVersao,
    DadosInconsistentes,
    ErroDeInvariante,
    ErroDeUso,
    HistoricoImutavel,
    InterrupcaoJaAberta,
    LoginJaCadastrado,
    MotoristaJaCadastrado,
    OcorrenciaAbertaDuplicada,
    OperacaoAtivaJaExiste,
    OperacaoJaPossuiRecurso,
    PlacaJaCadastrada,
    RecursoEmManutencao,
    RecursoJaAlocado,
    RecursoOcupado,
    ReferenciaInexistente,
    TransportadoraJaCadastrada,
    ViolacaoDeIntegridade,
)
from app.domain.erros import (
    ErroDeDominio,
    ErroDePermissao,
    ErroDeValidacao,
    NaoEncontrado,
    TransicaoInvalida,
)
from app.domain.invariantes import Violacao

SEGREDO = "uq_operacao_ativa_por_caminhao SELECT * FROM operacao"

CASOS = [
    (ErroDeValidacao("campo em branco"), 422, "DADO_INVALIDO"),
    (NaoEncontrado("não existe"), 404, "NAO_ENCONTRADO"),
    (ErroDePermissao("sem permissão"), 403, ErroDePermissao.codigo),
    (TransicaoInvalida("etapa errada"), 409, "TRANSICAO_INVALIDA"),
    (ErroDeDominio("regra recusou"), 409, "REGRA_VIOLADA"),
    (ConflitoDeVersao("mudou"), 409, "CONFLITO_DE_VERSAO"),
    (
        PlacaJaCadastrada("placa repetida", restricao="uq_caminhao_placa"),
        409,
        "PLACA_JA_CADASTRADA",
    ),
    (TransportadoraJaCadastrada("transportadora repetida"), 409, "TRANSPORTADORA_JA_CADASTRADA"),
    (MotoristaJaCadastrado("motorista repetido"), 409, "MOTORISTA_JA_CADASTRADO"),
    (CodigoDeRecursoJaCadastrado("código repetido"), 409, "CODIGO_DE_RECURSO_JA_CADASTRADO"),
    (LoginJaCadastrado("login repetido"), 409, "LOGIN_JA_CADASTRADO"),
    (OcorrenciaAbertaDuplicada("já há aberta"), 409, "OCORRENCIA_ABERTA_DUPLICADA"),
    (OperacaoAtivaJaExiste("já há operação", restricao="uq_x"), 409, "OPERACAO_ATIVA_JA_EXISTE"),
    (RecursoJaAlocado("alocado"), 409, "RECURSO_JA_ALOCADO"),
    (OperacaoJaPossuiRecurso("já tem"), 409, "OPERACAO_JA_POSSUI_RECURSO"),
    (InterrupcaoJaAberta("já aberta"), 409, "INTERRUPCAO_JA_ABERTA"),
    (RecursoOcupado("ocupado"), 409, "RECURSO_OCUPADO"),
    (RecursoEmManutencao("manutenção"), 409, "RECURSO_EM_MANUTENCAO"),
    (ReferenciaInexistente("referência"), 422, "REFERENCIA_INEXISTENTE"),
    (ViolacaoDeIntegridade("integridade"), 422, "VIOLACAO_DE_INTEGRIDADE"),
    (BancoNaoConfigurado(), 503, "BANCO_NAO_CONFIGURADO"),
]

DEFEITOS = [
    DadosInconsistentes(SEGREDO, restricao="ck_secreta"),
    HistoricoImutavel(SEGREDO),
    ErroDeUso(SEGREDO),
    ErroDeInvariante([Violacao("VAGA_AUSENTE", SEGREDO)]),
]


def _cliente(erro: BaseException) -> TestClient:
    app = FastAPI()
    registrar_tratadores(app)

    @app.get("/x")
    def _levantar() -> None:
        raise erro

    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize(
    ("erro", "status", "codigo"),
    CASOS,
    ids=lambda v: type(v).__name__ if isinstance(v, BaseException) else str(v),
)
def test_status_e_codigo_por_erro(erro, status, codigo):
    r = _cliente(erro).get("/x")
    assert r.status_code == status
    corpo = r.json()
    assert corpo["codigo"] == codigo
    assert isinstance(corpo["detail"], str) and corpo["detail"]


@pytest.mark.parametrize("erro", DEFEITOS, ids=lambda e: type(e).__name__)
def test_defeitos_viram_500_genericos_sem_vazar_nada(erro, caplog):
    with caplog.at_level(logging.ERROR, logger="app.api"):
        r = _cliente(erro).get("/x")
    assert r.status_code == 500
    assert r.json()["codigo"] == "ERRO_INTERNO"
    assert "SELECT" not in r.text and "uq_" not in r.text and "ck_" not in r.text
    assert "SELECT" in caplog.text  # o detalhe fica no log, para quem opera o sistema


def test_o_mapeamento_cobre_toda_subclasse_de_erro_de_persistencia():
    """Um erro novo de persistência não pode cair num status por acaso: se surgir, este teste
    obriga a decidir (adicione-o a ``CASOS`` ou a ``DEFEITOS``)."""
    from app.application import erros

    conhecidas = {type(e) for e, *_ in CASOS} | {type(e) for e in DEFEITOS}
    todas = {
        c
        for c in vars(erros).values()
        if isinstance(c, type) and issubclass(c, erros.ErroDePersistencia)
    }
    # classes-base abstratas do módulo, tratadas pelos grupos acima
    base = {erros.ErroDePersistencia, erros.ConflitoDeConcorrencia, erros.RegistroDuplicado}
    sem_caso = {c.__name__ for c in todas - conhecidas - base}
    assert not sem_caso, f"sem caso de teste de status HTTP: {sorted(sem_caso)}"
