"""Autenticação (D5-R): portas, regras de login e senha e o que a aplicação sabe de um acesso.

A aplicação NÃO conhece a tecnologia: o hash de senha e o token entram por portas
(``ServicoDeSenha`` e ``EmissorDeToken``) e a infraestrutura as implementa (Argon2 e JWT, em
``app.infrastructure.seguranca``). Trocar uma delas não toca nos casos de uso.

Decisões:

- **A pessoa autenticada é o responsável.** Nenhuma rota recebe ``responsavel_id`` do cliente: o
  caso de uso recebe o ``UsuarioAutenticado`` que a API resolveu a partir do token.
- **Cada requisição confere o banco** (funcionário ativo, credencial existente, senha não trocada
  depois da emissão do token). Assim desativar alguém ou trocar a senha vale na hora, sem lista de
  tokens revogados.
- **Mensagens de falha são genéricas** (``ErroDeAutenticacao``): nunca revelam se o login existe,
  se a conta está bloqueada ou se o funcionário está inativo.
- **Bloqueio por tentativas:** depois de ``max_falhas`` erros seguidos a conta fica bloqueada por
  ``minutos_de_bloqueio``. Limite conhecido: o bloqueio é por conta, não por origem; quem sabe um
  login consegue bloquear aquela conta por esse tempo (preferido a permitir força bruta).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Protocol
from uuid import UUID

from app.application.erros import ErroDeAutenticacao
from app.domain.cadastro import Funcionario
from app.domain.erros import ErroDeValidacao
from app.domain.tipos import FuncaoFuncionario, TipoOperacao

TAMANHO_MINIMO_DA_SENHA = 12
TAMANHO_MAXIMO_DA_SENHA = 128
_LOGIN = re.compile(r"[a-z0-9._@-]{3,64}")
_EPOCA = datetime(1970, 1, 1, tzinfo=timezone.utc)


# --- o que a aplicação sabe de um acesso ----------------------------------------------------
@dataclass(frozen=True)
class Credencial:
    """Login e hash da senha de um funcionário. Nunca viaja na API nem nos logs."""

    funcionario_id: UUID
    login: str
    senha_hash: str
    senha_alterada_em: datetime
    criada_em: datetime
    falhas_consecutivas: int = 0
    bloqueada_ate: datetime | None = None

    def bloqueada(self, agora: datetime) -> bool:
        return self.bloqueada_ate is not None and self.bloqueada_ate > agora

    def versao_da_senha(self) -> int:
        """Inteiro que muda quando a senha muda (microssegundos desde a época). Vai dentro do
        token: trocar a senha invalida todo token emitido antes, sem janela de tempo."""
        return (self.senha_alterada_em - _EPOCA) // timedelta(microseconds=1)

    def com_falha(self, agora: datetime, max_falhas: int, minutos_de_bloqueio: int) -> Credencial:
        falhas = self.falhas_consecutivas + 1
        if falhas >= max_falhas:
            return replace(
                self,
                falhas_consecutivas=0,
                bloqueada_ate=agora + timedelta(minutes=minutos_de_bloqueio),
            )
        return replace(self, falhas_consecutivas=falhas)

    def sem_falhas(self) -> Credencial:
        return replace(self, falhas_consecutivas=0, bloqueada_ate=None)

    def com_nova_senha(self, senha_hash: str, agora: datetime) -> Credencial:
        return replace(
            self,
            senha_hash=senha_hash,
            senha_alterada_em=agora,
            falhas_consecutivas=0,
            bloqueada_ate=None,
        )


@dataclass(frozen=True)
class UsuarioAutenticado:
    """Quem está agindo, já conferido no banco nesta requisição."""

    id: UUID
    nome: str
    funcao: FuncaoFuncionario
    habilitacoes: frozenset[TipoOperacao]

    @classmethod
    def de(cls, funcionario: Funcionario) -> UsuarioAutenticado:
        return cls(funcionario.id, funcionario.nome, funcionario.funcao, funcionario.habilitacoes)


@dataclass(frozen=True)
class TokenEmitido:
    token: str
    expira_em: datetime


@dataclass(frozen=True)
class ReivindicacoesDoToken:
    funcionario_id: UUID
    emitido_em: datetime
    expira_em: datetime
    versao_da_senha: int


@dataclass(frozen=True)
class SessaoAutenticada:
    token: TokenEmitido
    funcionario: Funcionario


# --- portas ---------------------------------------------------------------------------------
class ServicoDeSenha(Protocol):
    def gerar_hash(self, senha: str) -> str: ...

    def verificar(self, senha_hash: str, senha: str) -> bool:
        """``False`` para senha errada OU hash ilegível; nunca levanta por causa da senha."""
        ...

    def precisa_de_novo_hash(self, senha_hash: str) -> bool:
        """``True`` se o hash foi gerado com parâmetros mais fracos que os atuais."""
        ...


class EmissorDeToken(Protocol):
    def emitir(
        self, funcionario_id: UUID, versao_da_senha: int, emitido_em: datetime
    ) -> TokenEmitido: ...

    def ler(self, token: str) -> ReivindicacoesDoToken:
        """Confere assinatura, algoritmo, emissor e audiência. Levanta ``ErroDeAutenticacao`` se
        algo não bate. A validade (``expira_em``) é conferida por quem chama, com o relógio do
        sistema injetado."""
        ...


# --- regras de login e senha ----------------------------------------------------------------
def normalizar_login(login: str) -> str:
    """Minúsculas, sem espaços nas pontas; de 3 a 64 caracteres entre ``a-z 0-9 . _ @ -``."""
    if not isinstance(login, str):
        raise ErroDeValidacao("Informe o login.")
    candidato = login.strip().lower()
    if not _LOGIN.fullmatch(candidato):
        raise ErroDeValidacao(
            "Login inválido: use de 3 a 64 caracteres entre letras, números, ponto, "
            "sublinhado, arroba e hífen."
        )
    return candidato


def validar_senha_nova(senha: str, login: str | None = None) -> str:
    """Política mínima de senha: 12 a 128 caracteres, não só espaços e diferente do login.

    Não impõe composição (maiúscula, símbolo): comprimento vale mais que complicação. Também não
    tem lista de senhas comuns (não há lista confiável no projeto); fica como melhoria.
    """
    if not isinstance(senha, str) or not senha.strip():
        raise ErroDeValidacao("Informe a senha.")
    if len(senha) < TAMANHO_MINIMO_DA_SENHA:
        raise ErroDeValidacao(f"A senha deve ter ao menos {TAMANHO_MINIMO_DA_SENHA} caracteres.")
    if len(senha) > TAMANHO_MAXIMO_DA_SENHA:
        raise ErroDeValidacao(f"A senha deve ter no máximo {TAMANHO_MAXIMO_DA_SENHA} caracteres.")
    if login is not None and senha.strip().lower() == login.strip().lower():
        raise ErroDeValidacao("A senha não pode ser igual ao login.")
    return senha


def exigir_ativo(funcionario: Funcionario) -> Funcionario:
    if not funcionario.ativo:
        raise ErroDeAutenticacao()
    return funcionario
