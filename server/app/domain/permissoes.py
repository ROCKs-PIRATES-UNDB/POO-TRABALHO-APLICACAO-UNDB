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

from collections.abc import Collection, Iterable, Mapping
from datetime import datetime
from types import MappingProxyType
from uuid import UUID

from app.domain.alocacao import ResultadoInicio, SelecaoDeRecursos
from app.domain.cadastro import Funcionario
from app.domain.contexto import Contexto
from app.domain.erros import ErroDePermissao
from app.domain.fila import ItemFila
from app.domain.operacao import Operacao
from app.domain.recursos import Area, Vaga
from app.domain.registros import Ocorrencia
from app.domain.servico import RecursoAfetado, ServicoDominioTerminal
from app.domain.tipos import (
    FuncaoFuncionario,
    ImpactoOcorrencia,
    SeveridadeOcorrencia,
    TipoRecurso,
)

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
    """Mesma interface pública do ``ServicoDominioTerminal``, com um método explícito por ação.

    Cada ação que tem um responsável pergunta à política, ANTES de qualquer outra validação, se
    a função dele está autorizada; o nome da ação é o do método. Hoje só três ações têm linha na
    política (``POLITICA_VIGENTE``); as demais são livres (D4 aberta), mas já passam pela
    pergunta: quando a D4 for decidida, acrescentar uma linha à política basta, sem mexer aqui.
    Consultas (``previa_alocacao``, ``ordenar_fila``) não têm responsável e delegam direto.

    Não há ``__getattr__``: um método novo no serviço NÃO fica acessível pelo proxy até ser
    declarado aqui (o teste de interface acusa a diferença), então nenhuma ação passa por ele sem
    a pergunta à política.
    """

    def __init__(
        self, servico: ServicoDominioTerminal, politica: PoliticaDeFuncoes = POLITICA_VIGENTE
    ) -> None:
        self._servico = servico
        self._politica = politica

    # --- ações com função exigida na política vigente ---------------------------------------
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

    # --- ações livres hoje (D4): a pergunta existe, a política ainda não tem linha -----------
    def autorizar_entrada(
        self, operacao: Operacao, vaga_id: UUID, responsavel: Funcionario, ctx: Contexto
    ) -> Vaga:
        self._politica.verificar("autorizar_entrada", responsavel)
        return self._servico.autorizar_entrada(operacao, vaga_id, responsavel, ctx)

    def iniciar_operacao(
        self, operacao: Operacao, operador: Funcionario, ctx: Contexto
    ) -> ResultadoInicio:
        self._politica.verificar("iniciar_operacao", operador)
        return self._servico.iniciar_operacao(operacao, operador, ctx)

    def interromper(
        self,
        operacao: Operacao,
        descricao: str,
        responsavel: Funcionario,
        ctx: Contexto,
        *,
        equipamento_quebrado: bool = False,
        severidade: SeveridadeOcorrencia | None = None,
        impacto: ImpactoOcorrencia | None = None,
        recurso: RecursoAfetado | None = None,
    ) -> Ocorrencia:
        self._politica.verificar("interromper", responsavel)
        return self._servico.interromper(
            operacao,
            descricao,
            responsavel,
            ctx,
            equipamento_quebrado=equipamento_quebrado,
            severidade=severidade,
            impacto=impacto,
            recurso=recurso,
        )

    def cancelar(
        self, operacao: Operacao, motivo: str, responsavel: Funcionario, ctx: Contexto
    ) -> Ocorrencia:
        self._politica.verificar("cancelar", responsavel)
        return self._servico.cancelar(operacao, motivo, responsavel, ctx)

    def finalizar_operacao(
        self, operacao: Operacao, responsavel: Funcionario, ctx: Contexto
    ) -> None:
        self._politica.verificar("finalizar_operacao", responsavel)
        self._servico.finalizar_operacao(operacao, responsavel, ctx)

    def liberar_caminhao(self, operacao: Operacao, responsavel: Funcionario, ctx: Contexto) -> None:
        self._politica.verificar("liberar_caminhao", responsavel)
        self._servico.liberar_caminhao(operacao, responsavel, ctx)

    # --- consultas: sem responsável, sem verificação -----------------------------------------
    def previa_alocacao(self, operacao: Operacao) -> SelecaoDeRecursos:
        return self._servico.previa_alocacao(operacao)

    def ordenar_fila(self, operacoes: Iterable[Operacao], agora: datetime) -> list[ItemFila]:
        return self._servico.ordenar_fila(operacoes, agora)
