"""Erros de persistência: o que a camada de aplicação enxerga quando o banco recusa algo.

Duas famílias, de propósito separadas dos erros de domínio (``app.domain.erros``):

- ``ErroDePersistencia``: situações **esperadas** em um sistema concorrente (placa repetida, recurso
  já ocupado por outra transação, operação alterada por outra pessoa). Têm ``codigo`` estável e uma
  ``mensagem`` em português, sem SQL e sem nomes de tabela, coluna ou restrição. A API (B5) decide
  o status HTTP; a camada de aplicação decide se vale tentar de novo (``ConflitoDeConcorrencia``).
- ``ErroDeUso``: o **código** usou o repositório errado (unidade de trabalho encerrada, entidade que
  não veio deste repositório, ordem de bloqueio invertida). É defeito de programação, nunca de
  dados: não deve ser traduzido para o usuário.

O que não está nas duas famílias (erro de conexão, restrição desconhecida, falha do próprio
PostgreSQL) **não é traduzido**: sobe como veio, para não esconder um problema real.

``restricao`` guarda o nome técnico da restrição que originou o erro, só para registro em log. Ele
não entra na ``mensagem`` e não deve ser enviado ao usuário.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.domain.invariantes import Violacao


class ErroDePersistencia(Exception):
    codigo = "ERRO_DE_PERSISTENCIA"

    def __init__(self, mensagem: str, *, restricao: str | None = None) -> None:
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.restricao = restricao


# --- concorrência ---------------------------------------------------------------------------
class ConflitoDeConcorrencia(ErroDePersistencia):
    """Outra transação mexeu no mesmo dado. Nada foi gravado; reler e tentar de novo é seguro."""

    codigo = "CONFLITO_DE_CONCORRENCIA"


class ConflitoDeVersao(ConflitoDeConcorrencia):
    """A operação foi alterada por outra pessoa depois de ser lida (controle otimista)."""

    codigo = "CONFLITO_DE_VERSAO"


# --- unicidade ------------------------------------------------------------------------------
class RegistroDuplicado(ErroDePersistencia):
    codigo = "REGISTRO_DUPLICADO"


class PlacaJaCadastrada(RegistroDuplicado):
    codigo = "PLACA_JA_CADASTRADA"


class TransportadoraJaCadastrada(RegistroDuplicado):
    codigo = "TRANSPORTADORA_JA_CADASTRADA"


class MotoristaJaCadastrado(RegistroDuplicado):
    codigo = "MOTORISTA_JA_CADASTRADO"


class CodigoDeRecursoJaCadastrado(RegistroDuplicado):
    """Código de vaga ou de doca repetido (sem distinguir maiúsculas nem espaços nas pontas)."""

    codigo = "CODIGO_DE_RECURSO_JA_CADASTRADO"


class LoginJaCadastrado(RegistroDuplicado):
    codigo = "LOGIN_JA_CADASTRADO"


class OcorrenciaAbertaDuplicada(RegistroDuplicado):
    """D2: já existe uma ocorrência de documentação irregular aberta para a operação."""

    codigo = "OCORRENCIA_ABERTA_DUPLICADA"


class OperacaoAtivaJaExiste(RegistroDuplicado):
    """D7.3: um caminhão só tem uma operação fora de ``FINALIZADO``."""

    codigo = "OPERACAO_ATIVA_JA_EXISTE"


class InterrupcaoJaAberta(RegistroDuplicado):
    codigo = "INTERRUPCAO_JA_ABERTA"


class RecursoJaAlocado(RegistroDuplicado):
    """O recurso já está em uma alocação aberta (de outra operação, ou desta)."""

    codigo = "RECURSO_JA_ALOCADO"


class OperacaoJaPossuiRecurso(RegistroDuplicado):
    """A operação já segura uma vaga, doca ou equipamento do mesmo tipo."""

    codigo = "OPERACAO_JA_POSSUI_RECURSO"


# --- regras que o banco também garante -------------------------------------------------------
class RecursoEmManutencao(ErroDePersistencia):
    codigo = "RECURSO_EM_MANUTENCAO"


class RecursoOcupado(ErroDePersistencia):
    """Recurso com alocação aberta não pode entrar em manutenção."""

    codigo = "RECURSO_OCUPADO"


class HistoricoImutavel(ErroDePersistencia):
    """Eventos, inspeções, alocações, interrupções e versões da política só crescem."""

    codigo = "HISTORICO_IMUTAVEL"


class ReferenciaInexistente(ErroDePersistencia):
    """Aponta para um registro que não existe (transportadora, motorista, doca, ...)."""

    codigo = "REFERENCIA_INEXISTENTE"


class ViolacaoDeIntegridade(ErroDePersistencia):
    """Uma restrição de dados do banco foi violada (segunda linha de defesa depois do domínio)."""

    codigo = "VIOLACAO_DE_INTEGRIDADE"


class DadosInconsistentes(ErroDePersistencia):
    """O que está no banco não pode ser representado pelo domínio (ex.: recurso ocupado e em
    manutenção ao mesmo tempo). Indica dado corrompido ou gravado fora do sistema."""

    codigo = "DADOS_INCONSISTENTES"


# --- uso incorreto ---------------------------------------------------------------------------
class ErroDeUso(RuntimeError):
    """Defeito de programação no uso dos repositórios; não é uma falha de dados."""


class UnidadeDeTrabalhoEncerrada(ErroDeUso):
    """A unidade de trabalho já foi confirmada, desfeita ou fechada, ou nunca foi aberta."""


class ErroDeInvariante(RuntimeError):
    """O domínio terminou uma ação deixando operação e recursos em desacordo (ver
    ``app.domain.invariantes``). A transação foi desfeita e nada foi gravado.

    É defeito de programação (um caminho que não passou pela porta única do domínio, ou uma regra
    que deixou de proteger), não erro do usuário: a API deve responder erro interno e registrar
    ``violacoes`` no log. Por isso não é um ``ErroDeDominio`` nem um ``ErroDePersistencia``.
    """

    codigo = "INVARIANTE_VIOLADA"

    def __init__(self, violacoes: Sequence[Violacao]) -> None:
        self.violacoes = tuple(violacoes)
        resumo = "; ".join(f"{v.codigo}: {v.mensagem}" for v in self.violacoes[:5])
        extra = f" (+{len(self.violacoes) - 5})" if len(self.violacoes) > 5 else ""
        super().__init__(f"Invariantes violadas, transação desfeita: {resumo}{extra}")


# --- autenticação (D5-R) --------------------------------------------------------------------
class ErroDeAutenticacao(Exception):
    """Quem pede não provou quem é (sem token, token inválido ou vencido, login ou senha errados,
    funcionário inativo). A API responde 401 e a mensagem é SEMPRE genérica: nunca diz se o login
    existe, se a conta está bloqueada ou se o funcionário está inativo."""

    codigo = "NAO_AUTENTICADO"
    MENSAGEM = "Autenticação necessária ou inválida."

    def __init__(self, mensagem: str | None = None) -> None:
        super().__init__(mensagem or self.MENSAGEM)
        self.mensagem = mensagem or self.MENSAGEM


class CredenciaisInvalidas(ErroDeAutenticacao):
    MENSAGEM = "Login ou senha inválidos."


class AutenticacaoNaoConfigurada(Exception):
    """``AUTH_SECRET_KEY`` não foi definida: a API não autentica ninguém (fail closed, 503)."""
