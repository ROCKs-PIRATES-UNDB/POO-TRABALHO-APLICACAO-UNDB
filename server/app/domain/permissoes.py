"""Controle de função por Proxy.

``ServicoComControleDeFuncao`` embrulha o ``ServicoDominioTerminal`` e, antes de delegar,
confere se a função de quem pede está autorizada para aquela ação. É a mesma interface; quem
usa não percebe a diferença, só ganha a verificação.

Aplicação real, não decorativa: o back-end original e o Front já exigem supervisão para
resolver ocorrência, mexer em manutenção e interditar área. O Proxy concentra isso num lugar só
(``POLITICA_VIGENTE``), em vez de repetir ``if`` em cada método.

IMPORTANTE (decisão D4 aberta): a política vigente contém SÓ o que já era exigido. Quem pode
registrar chegada, inspecionar, cancelar etc. ainda não foi definido e, por isso, essas ações
seguem livres aqui. Quando a D4 for decidida, basta acrescentar linhas à política.
A regra de início (operador habilitado, RF03) continua no alocador, por ser regra de alocação.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from types import MappingProxyType
from typing import Any
from uuid import UUID

from app.domain.cadastro import Funcionario
from app.domain.contexto import Contexto
from app.domain.erros import ErroDePermissao
from app.domain.operacao import Operacao
from app.domain.recursos import Area
from app.domain.registros import Ocorrencia
from app.domain.servico import ServicoDominioTerminal
from app.domain.tipos import FuncaoFuncionario, TipoRecurso

SUPERVISAO = frozenset({FuncaoFuncionario.SUPERVISOR, FuncaoFuncionario.ADMINISTRADOR})

RESOLVER_OCORRENCIA = "resolver_ocorrencia"
ALTERAR_MANUTENCAO = "alterar_manutencao"
ALTERAR_INTERDICAO = "alterar_interdicao"


class PoliticaDeFuncoes:
    """Para cada ação, as funções autorizadas. Ação ausente da política é livre."""

    def __init__(self, exigidas: Mapping[str, Collection[FuncaoFuncionario]]) -> None:
        self._exigidas: Mapping[str, frozenset[FuncaoFuncionario]] = MappingProxyType(
            {acao: frozenset(funcoes) for acao, funcoes in exigidas.items()}
        )

    def funcoes_de(self, acao: str) -> frozenset[FuncaoFuncionario] | None:
        return self._exigidas.get(acao)

    def autoriza(self, acao: str, funcionario: Funcionario) -> bool:
        funcoes = self.funcoes_de(acao)
        return funcoes is None or funcionario.funcao in funcoes

    def verificar(self, acao: str, funcionario: Funcionario) -> None:
        if not self.autoriza(acao, funcionario):
            raise ErroDePermissao("Ação reservada à supervisão ou administração.")


POLITICA_VIGENTE = PoliticaDeFuncoes(
    {
        RESOLVER_OCORRENCIA: SUPERVISAO,
        ALTERAR_MANUTENCAO: SUPERVISAO,
        ALTERAR_INTERDICAO: SUPERVISAO,
    }
)


class ServicoComControleDeFuncao:
    def __init__(
        self, servico: ServicoDominioTerminal, politica: PoliticaDeFuncoes = POLITICA_VIGENTE
    ) -> None:
        self._servico = servico
        self._politica = politica

    # Ações com função exigida: a verificação vem ANTES de qualquer outra validação.
    def resolver_ocorrencia(
        self, operacao: Operacao, ocorrencia_id: UUID, responsavel: Funcionario, ctx: Contexto
    ) -> Ocorrencia:
        self._politica.verificar(RESOLVER_OCORRENCIA, responsavel)
        return self._servico.resolver_ocorrencia(operacao, ocorrencia_id, responsavel, ctx)

    def alterar_manutencao(
        self, tipo: TipoRecurso, recurso_id: UUID, em_manutencao: bool, responsavel: Funcionario
    ) -> None:
        self._politica.verificar(ALTERAR_MANUTENCAO, responsavel)
        self._servico.alterar_manutencao(tipo, recurso_id, em_manutencao, responsavel)

    def alterar_interdicao(
        self,
        area_id: UUID,
        interditada: bool,
        responsavel: Funcionario,
        motivo: str | None = None,
    ) -> Area:
        self._politica.verificar(ALTERAR_INTERDICAO, responsavel)
        return self._servico.alterar_interdicao(area_id, interditada, responsavel, motivo)

    def __getattr__(self, nome: str) -> Any:  # noqa: ANN401
        """Demais ações e consultas: delegadas sem alteração (livres na política vigente)."""
        if nome.startswith("_"):
            raise AttributeError(nome)
        return getattr(self._servico, nome)
