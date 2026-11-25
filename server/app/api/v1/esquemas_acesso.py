"""Esquemas HTTP de autenticação e de gestão de funcionários (D5-R).

Senhas entram como ``SecretStr``: nunca aparecem em ``repr``, em log nem em mensagem de erro de
validação. Nenhuma resposta carrega hash, login de outra pessoa além do necessário ou segredo.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

from app.application.autenticacao import SessaoAutenticada, UsuarioAutenticado
from app.domain.cadastro import Funcionario
from app.domain.permissoes import POLITICA_VIGENTE
from app.domain.tipos import FuncaoFuncionario, TipoOperacao

MAXIMO_DA_SENHA_ENVIADA = 256  # limite de entrada; a regra de tamanho da senha é da aplicação


class _Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- entradas ---------------------------------------------------------------------------------
class LoginEntrada(_Entrada):
    login: str = Field(min_length=1, max_length=128)
    senha: SecretStr = Field(min_length=1, max_length=MAXIMO_DA_SENHA_ENVIADA)


class TrocaDeSenhaEntrada(_Entrada):
    senha_atual: SecretStr = Field(min_length=1, max_length=MAXIMO_DA_SENHA_ENVIADA)
    nova_senha: SecretStr = Field(min_length=1, max_length=MAXIMO_DA_SENHA_ENVIADA)


class FuncionarioCriarEntrada(_Entrada):
    nome: str = Field(min_length=1, max_length=120)
    funcao: FuncaoFuncionario
    habilitacoes: list[TipoOperacao] = Field(default_factory=list)
    login: str = Field(min_length=1, max_length=128)
    senha_inicial: SecretStr = Field(min_length=1, max_length=MAXIMO_DA_SENHA_ENVIADA)


class FuncionarioAtualizarEntrada(_Entrada):
    nome: str | None = Field(default=None, min_length=1, max_length=120)
    funcao: FuncaoFuncionario | None = None
    habilitacoes: list[TipoOperacao] | None = None
    ativo: bool | None = None

    @model_validator(mode="after")
    def _ao_menos_um_campo(self) -> FuncionarioAtualizarEntrada:
        if not self.model_fields_set:
            raise ValueError("Informe ao menos um campo para alterar.")
        return self


class AcessoCriarEntrada(_Entrada):
    login: str = Field(min_length=1, max_length=128)
    senha: SecretStr = Field(min_length=1, max_length=MAXIMO_DA_SENHA_ENVIADA)


class RedefinirSenhaEntrada(_Entrada):
    nova_senha: SecretStr = Field(min_length=1, max_length=MAXIMO_DA_SENHA_ENVIADA)


# --- saídas -----------------------------------------------------------------------------------
class UsuarioResposta(BaseModel):
    id: UUID
    nome: str
    funcao: FuncaoFuncionario
    habilitacoes: list[TipoOperacao]
    # As ações que a função pode executar (a mesma matriz que o back-end aplica). O Front usa a
    # lista para mostrar ou esconder botões; a decisão final continua sendo do servidor (403).
    permissoes: list[str]


class SessaoResposta(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int  # segundos até vencer, a partir do momento da resposta
    expires_at: datetime
    usuario: UsuarioResposta


class FuncionarioResposta(BaseModel):
    id: UUID
    nome: str
    funcao: FuncaoFuncionario
    habilitacoes: list[TipoOperacao]
    ativo: bool


# --- domínio -> saída -------------------------------------------------------------------------
def usuario_resposta(usuario: UsuarioAutenticado) -> UsuarioResposta:
    return UsuarioResposta(
        id=usuario.id,
        nome=usuario.nome,
        funcao=usuario.funcao,
        habilitacoes=sorted(usuario.habilitacoes, key=lambda t: t.value),
        permissoes=POLITICA_VIGENTE.acoes_da_funcao(usuario.funcao),
    )


def sessao_resposta(sessao: SessaoAutenticada, agora: datetime) -> SessaoResposta:
    return SessaoResposta(
        access_token=sessao.token.token,
        expires_in=max(0, int((sessao.token.expira_em - agora).total_seconds())),
        expires_at=sessao.token.expira_em,
        usuario=usuario_resposta(UsuarioAutenticado.de(sessao.funcionario)),
    )


def funcionario_resposta(f: Funcionario) -> FuncionarioResposta:
    return FuncionarioResposta(
        id=f.id,
        nome=f.nome,
        funcao=f.funcao,
        habilitacoes=sorted(f.habilitacoes, key=lambda t: t.value),
        ativo=f.ativo,
    )
