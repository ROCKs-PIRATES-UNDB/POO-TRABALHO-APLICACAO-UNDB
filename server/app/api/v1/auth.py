"""Autenticação: login, quem sou eu e troca da própria senha (D5-R).

Contrato para o Front (login):

1. ``POST /auth/login`` com ``{login, senha}`` devolve ``access_token`` (use em todas as chamadas:
   ``Authorization: Bearer <token>``), ``expires_in``/``expires_at`` e o ``usuario`` com a função,
   as habilitações e as ``permissoes`` (ações liberadas à função).
2. 401 (``NAO_AUTENTICADO``) em qualquer rota: token ausente, inválido, vencido, de senha trocada
   ou de funcionário desativado. O Front volta para a tela de login.
3. 403 (``PERMISSAO_NEGADA``): autenticado, mas a função não pode a ação.
4. Mensagens de falha de login são genéricas e iguais para login inexistente, senha errada, conta
   bloqueada por tentativas e funcionário inativo.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.api.v1.deps import RelogioDaApi, Usuario, get_autenticar, get_trocar_senha
from app.api.v1.esquemas_acesso import (
    LoginEntrada,
    SessaoResposta,
    TrocaDeSenhaEntrada,
    UsuarioResposta,
    sessao_resposta,
    usuario_resposta,
)
from app.application.acesso import Autenticar, ComandoDeLogin, ComandoTrocarSenha, TrocarSenha

router = APIRouter(prefix="/auth", tags=["Autenticação"])


def _sem_cache(resposta: Response) -> None:
    resposta.headers["Cache-Control"] = "no-store"
    resposta.headers["Pragma"] = "no-cache"


@router.post("/login", response_model=SessaoResposta, summary="Entrar com login e senha")
def entrar(
    dados: LoginEntrada,
    resposta: Response,
    relogio: RelogioDaApi,
    caso: Annotated[Autenticar, Depends(get_autenticar)],
) -> SessaoResposta:
    _sem_cache(resposta)
    sessao = caso.executar(ComandoDeLogin(dados.login, dados.senha.get_secret_value()))
    return sessao_resposta(sessao, relogio.agora())


@router.get("/me", response_model=UsuarioResposta, summary="Quem está autenticado")
def quem_sou_eu(usuario: Usuario, resposta: Response) -> UsuarioResposta:
    _sem_cache(resposta)
    return usuario_resposta(usuario)


@router.post(
    "/change-password",
    response_model=SessaoResposta,
    status_code=status.HTTP_200_OK,
    summary="Trocar a própria senha (invalida os tokens anteriores e devolve um novo)",
)
def trocar_senha(
    dados: TrocaDeSenhaEntrada,
    resposta: Response,
    usuario: Usuario,
    relogio: RelogioDaApi,
    caso: Annotated[TrocarSenha, Depends(get_trocar_senha)],
) -> SessaoResposta:
    _sem_cache(resposta)
    sessao = caso.executar(
        ComandoTrocarSenha(
            usuario.id, dados.senha_atual.get_secret_value(), dados.nova_senha.get_secret_value()
        )
    )
    return sessao_resposta(sessao, relogio.agora())
