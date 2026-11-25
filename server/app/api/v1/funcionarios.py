"""Gestão de funcionários e acessos (D5-R). Só a administração (matriz da D4-P).

A permissão é conferida no caso de uso (``gerenciar_funcionarios``): quem não é administrador ativo
recebe 403, mesmo autenticado.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status

from app.api.v1.deps import Usuario, get_gerenciar_funcionarios, usuario_autenticado
from app.api.v1.esquemas_acesso import (
    AcessoCriarEntrada,
    FuncionarioAtualizarEntrada,
    FuncionarioCriarEntrada,
    FuncionarioResposta,
    RedefinirSenhaEntrada,
    funcionario_resposta,
)
from app.application.acesso import (
    ComandoAtualizarFuncionario,
    ComandoCriarFuncionario,
    GerenciarFuncionarios,
)

router = APIRouter(
    prefix="/employees",
    tags=["Funcionários"],
    dependencies=[Depends(usuario_autenticado)],
)

Caso = Annotated[GerenciarFuncionarios, Depends(get_gerenciar_funcionarios)]


@router.get("", response_model=list[FuncionarioResposta], summary="Listar funcionários")
def listar(usuario: Usuario, caso: Caso) -> list[FuncionarioResposta]:
    return [funcionario_resposta(f) for f in caso.listar(usuario.id)]


@router.post(
    "",
    response_model=FuncionarioResposta,
    status_code=status.HTTP_201_CREATED,
    summary="Cadastrar funcionário com acesso",
)
def criar(dados: FuncionarioCriarEntrada, usuario: Usuario, caso: Caso) -> FuncionarioResposta:
    funcionario = caso.criar(
        usuario.id,
        ComandoCriarFuncionario(
            nome=dados.nome,
            funcao=dados.funcao,
            habilitacoes=dados.habilitacoes,
            login=dados.login,
            senha_inicial=dados.senha_inicial.get_secret_value(),
        ),
    )
    return funcionario_resposta(funcionario)


@router.get("/{funcionario_id}", response_model=FuncionarioResposta, summary="Consultar")
def consultar(funcionario_id: UUID, usuario: Usuario, caso: Caso) -> FuncionarioResposta:
    return funcionario_resposta(caso.obter(usuario.id, funcionario_id))


@router.patch(
    "/{funcionario_id}",
    response_model=FuncionarioResposta,
    summary="Alterar nome, função, habilitações ou situação (ativo)",
)
def atualizar(
    funcionario_id: UUID, dados: FuncionarioAtualizarEntrada, usuario: Usuario, caso: Caso
) -> FuncionarioResposta:
    campos = dados.model_fields_set
    funcionario = caso.atualizar(
        usuario.id,
        ComandoAtualizarFuncionario(
            funcionario_id=funcionario_id,
            nome=dados.nome if "nome" in campos else None,
            funcao=dados.funcao if "funcao" in campos else None,
            habilitacoes=dados.habilitacoes if "habilitacoes" in campos else None,
            ativo=dados.ativo if "ativo" in campos else None,
        ),
    )
    return funcionario_resposta(funcionario)


@router.post(
    "/{funcionario_id}/access",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Dar acesso (login e senha) a um funcionário que ainda não tem",
)
def criar_acesso(
    funcionario_id: UUID, dados: AcessoCriarEntrada, usuario: Usuario, caso: Caso
) -> Response:
    caso.criar_acesso(usuario.id, funcionario_id, dados.login, dados.senha.get_secret_value())
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{funcionario_id}/reset-password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Redefinir a senha (invalida os tokens do funcionário e limpa o bloqueio)",
)
def redefinir_senha(
    funcionario_id: UUID, dados: RedefinirSenhaEntrada, usuario: Usuario, caso: Caso
) -> Response:
    caso.redefinir_senha(usuario.id, funcionario_id, dados.nova_senha.get_secret_value())
    return Response(status_code=status.HTTP_204_NO_CONTENT)
