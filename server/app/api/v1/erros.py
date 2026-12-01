"""Tradução dos erros da aplicação e do domínio em respostas HTTP.

Corpo padrão: ``{"codigo": "...", "detail": "mensagem para pessoas"}`` (``detail`` é o mesmo nome
que o FastAPI usa nos 422 de validação de campos). Nada de SQL, nome de tabela, coluna ou restrição
chega ao cliente: as mensagens dos erros de persistência já são para pessoas e os erros que
indicam defeito (invariante violada, dado inconsistente, uso incorreto) viram 500 genéricos, com o
detalhe só no log.

=============================  ======  ==========================================================
Origem                         Status  Significado
=============================  ======  ==========================================================
``ErroDeValidacao``            422     dado inválido (campo em branco, carga comum combinada...)
``NaoEncontrado``              404     operação, funcionário, vaga... inexistente
``ErroDeAutenticacao``         401     sem token, token inválido/vencido, login ou senha errados
``ErroDePermissao``            403     função sem permissão (matriz D4-P) ou funcionário inativo
``ErroDeDominio`` (demais)     409     a regra de negócio recusou no estado atual
``ConflitoDeConcorrencia``     409     outra pessoa mexeu ao mesmo tempo; reler e tentar de novo
``RegistroDuplicado`` e afins  409     placa repetida, operação ativa já existe, recurso ocupado
``ReferenciaInexistente``      422     aponta para registro que não existe
``ViolacaoDeIntegridade``      422     o banco recusou o dado
demais ``ErroDePersistencia``  500     dado inconsistente, histórico imutável
``ErroDeInvariante``           500     defeito: transação desfeita, violações no log
``ErroDeUso``                  500     defeito de programação
``BancoNaoConfigurado``        503     ``DATABASE_URL`` não definida
banco inacessível              503     ``DATABASE_URL`` definida, mas o PostgreSQL não responde
``AutenticacaoNaoConfigurada`` 503     ``AUTH_SECRET_KEY`` não definida (nada é autenticado)
=============================  ======  ==========================================================
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError

from app.application.erros import (
    AutenticacaoNaoConfigurada,
    ConflitoDeConcorrencia,
    ErroDeAutenticacao,
    ErroDeInvariante,
    ErroDePersistencia,
    ErroDeUso,
    RecursoEmManutencao,
    RecursoOcupado,
    ReferenciaInexistente,
    RegistroDuplicado,
    ViolacaoDeIntegridade,
)
from app.domain.erros import ErroDeDominio, ErroDePermissao, ErroDeValidacao, NaoEncontrado
from app.infrastructure.db.traducao_de_erros import banco_indisponivel

log = logging.getLogger("app.api")

# Literal: o nome da constante mudou entre versões do Starlette (e a antiga emite aviso).
HTTP_422 = 422
ERRO_INTERNO = "Erro interno. Tente novamente; se persistir, avise o suporte."


class BancoNaoConfigurado(Exception):
    """A API subiu sem ``DATABASE_URL``: as rotas que usam o banco ficam indisponíveis."""


def _resposta(codigo_http: int, codigo: str, mensagem: str) -> JSONResponse:
    return JSONResponse(status_code=codigo_http, content={"codigo": codigo, "detail": mensagem})


def status_do_erro_de_dominio(erro: ErroDeDominio) -> int:
    if isinstance(erro, ErroDeValidacao):
        return HTTP_422
    if isinstance(erro, NaoEncontrado):
        return status.HTTP_404_NOT_FOUND
    if isinstance(erro, ErroDePermissao):
        return status.HTTP_403_FORBIDDEN
    return status.HTTP_409_CONFLICT  # TransicaoInvalida e as demais recusas de regra


def status_do_erro_de_persistencia(erro: ErroDePersistencia) -> int:
    if isinstance(
        erro, (ConflitoDeConcorrencia, RegistroDuplicado, RecursoEmManutencao, RecursoOcupado)
    ):
        return status.HTTP_409_CONFLICT
    if isinstance(erro, (ReferenciaInexistente, ViolacaoDeIntegridade)):
        return HTTP_422
    return status.HTTP_500_INTERNAL_SERVER_ERROR


def registrar_tratadores(app: FastAPI) -> None:
    @app.exception_handler(ErroDeDominio)
    async def _dominio(_: Request, erro: ErroDeDominio) -> JSONResponse:
        return _resposta(status_do_erro_de_dominio(erro), erro.codigo, erro.mensagem)

    @app.exception_handler(ErroDePersistencia)
    async def _persistencia(_: Request, erro: ErroDePersistencia) -> JSONResponse:
        codigo_http = status_do_erro_de_persistencia(erro)
        if codigo_http >= 500:
            log.error("Erro de persistência %s (%s)", erro.codigo, erro.restricao, exc_info=erro)
            return _resposta(codigo_http, "ERRO_INTERNO", ERRO_INTERNO)
        return _resposta(codigo_http, erro.codigo, erro.mensagem)

    @app.exception_handler(RequestValidationError)
    async def _corpo_invalido(_: Request, erro: RequestValidationError) -> JSONResponse:
        # Mesmo formato do FastAPI (``detail`` = lista de problemas), mas SEM devolver o valor
        # enviado (``input``) nem o contexto: senhas e tokens nunca ecoam em resposta de erro.
        problemas = [
            {"type": e["type"], "loc": list(e["loc"]), "msg": e["msg"]} for e in erro.errors()
        ]
        return JSONResponse(
            status_code=HTTP_422,
            content={"detail": problemas},
        )

    @app.exception_handler(ErroDeAutenticacao)
    async def _autenticacao(_: Request, erro: ErroDeAutenticacao) -> JSONResponse:
        resposta = _resposta(status.HTTP_401_UNAUTHORIZED, erro.codigo, erro.mensagem)
        resposta.headers["WWW-Authenticate"] = "Bearer"
        return resposta

    @app.exception_handler(AutenticacaoNaoConfigurada)
    async def _sem_autenticacao(_: Request, __: AutenticacaoNaoConfigurada) -> JSONResponse:
        return _resposta(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "AUTENTICACAO_NAO_CONFIGURADA",
            "Autenticação não configurada neste servidor.",
        )

    @app.exception_handler(ErroDeInvariante)
    async def _invariante(_: Request, erro: ErroDeInvariante) -> JSONResponse:
        log.error("%s", erro, exc_info=erro)
        return _resposta(status.HTTP_500_INTERNAL_SERVER_ERROR, "ERRO_INTERNO", ERRO_INTERNO)

    @app.exception_handler(ErroDeUso)
    async def _uso(_: Request, erro: ErroDeUso) -> JSONResponse:
        log.error("Uso incorreto da camada de persistência: %s", erro, exc_info=erro)
        return _resposta(status.HTTP_500_INTERNAL_SERVER_ERROR, "ERRO_INTERNO", ERRO_INTERNO)

    @app.exception_handler(DBAPIError)
    async def _banco_inacessivel(_: Request, erro: DBAPIError) -> JSONResponse:
        # Só a falta de conexão com o banco vira 503. Qualquer outro erro do driver continua
        # subindo exatamente como antes (defeito: 500 e traceback no log), sem ser mascarado.
        if not banco_indisponivel(erro):
            raise erro
        # O diagnóstico fica no log (a mensagem do driver não traz a senha); o cliente não vê
        # host, porta, usuário nem texto do driver.
        log.error("Banco de dados indisponível (%s)", type(erro.orig).__name__, exc_info=erro)
        return _resposta(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "BANCO_INDISPONIVEL",
            "Banco de dados indisponível no momento. Tente novamente em instantes.",
        )

    @app.exception_handler(BancoNaoConfigurado)
    async def _sem_banco(_: Request, __: BancoNaoConfigurado) -> JSONResponse:
        return _resposta(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "BANCO_NAO_CONFIGURADO",
            "Banco de dados não configurado neste servidor.",
        )
