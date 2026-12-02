"""Controle de função por Proxy e a matriz de permissões (D4-P).

``ServicoComControleDeFuncao`` (recursos e execução) e ``ServicoDeTriagemComControleDeFuncao``
(chegada, documentação e inspeção) embrulham os serviços do domínio e, antes de delegar, conferem
se quem pede está **ativo** e tem **função autorizada** para a ação. A interface é a mesma dos
serviços embrulhados; quem os usa só ganha a verificação.

**Falha fechada.** Uma ação que não está na ``POLITICA_VIGENTE`` é NEGADA para todos (antes, ação
ausente era livre). Acrescentar uma ação ao sistema exige decidir, por escrito, quem pode fazê-la.

**A matriz** (``POLITICA_VIGENTE``) segue o menor privilégio para recepção, inspeção e operação; a
supervisão e a administração podem tudo o que as demais funções podem (cobrem ausências e
exceções) e só a administração gerencia funcionários e acessos. "Conferente" não é função do
sistema e não recebe nenhuma permissão. Leituras (consultar operação, fila, painel) não são ações
com responsável: exigem apenas um funcionário autenticado e ativo, e ficam na API.

    ============================  ========  ========  ========  ==========  ======
    ação                          RECEPCAO  INSPETOR  OPERADOR  SUPERVISOR  ADMIN
    ============================  ========  ========  ========  ==========  ======
    registrar_chegada                x                              x          x
    validar_documentacao             x                              x          x
    registrar_inspecao                         x                    x          x
    autorizar_entrada                x                              x          x
    iniciar_operacao                                     x
    interromper                                          x          x          x
    finalizar_operacao                                   x          x          x
    cancelar                         x                              x          x
    liberar_caminhao                 x                              x          x
    registrar_ocorrencia             x         x         x          x          x
    resolver_ocorrencia                                             x          x
    alterar_manutencao                                              x          x
    alterar_interdicao                                              x          x
    adicionar_vagas / _docas / _equipamentos / desativar_recurso (RF10)         x
    gerenciar_funcionarios                                                     x
    ============================  ========  ========  ========  ==========  ======

Por que assim (hipóteses de projeto, não requisitos do cliente; mudar é editar uma linha):

- chegada, documentação, entrada e liberação são a portaria (recepção); inspeção é do inspetor;
- iniciar (e retomar, e a prévia de alocação) é SÓ do OPERADOR: o PDF do cliente diz que "nem todo
  funcionário pode executar qualquer operação" e a regra RF03 exige a função OPERADOR habilitada ao
  tipo. Supervisão e administração NÃO iniciam (recebem 403, não 409). A habilitação por tipo
  (carga/descarga) segue sendo regra do alocador, e o alocador continua conferindo a função
  (defesa em profundidade: a matriz e o domínio dizem a mesma coisa);
- interromper e finalizar são de quem opera, com a supervisão cobrindo ausências;
- cancelar não é do operador: no meio da execução exige interromper antes (D2) e a decisão de
  desistir é da portaria ou da supervisão;
- qualquer função pode REGISTRAR uma ocorrência (quem vê o problema avisa); só a supervisão
  RESOLVE, muda manutenção e interdita área (já era assim no back-end original e no Front);
- configurar a capacidade (acrescentar ou desativar vagas, docas e equipamentos, RF10) muda o
  tamanho do terminal, não o seu dia a dia: é só da ADMINISTRAÇÃO, como a gestão de funcionários.

A habilitação por tipo (RF03) continua no alocador, por ser regra de alocação.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from datetime import datetime
from types import MappingProxyType
from uuid import UUID

from app.domain.alocacao import ResultadoInicio, SelecaoDeRecursos
from app.domain.cadastro import Caminhao, Carga, Funcionario, Motorista, Transportadora
from app.domain.contexto import Contexto
from app.domain.erros import ErroDePermissao
from app.domain.fila import ItemFila
from app.domain.operacao import Operacao
from app.domain.recursos import Area, Doca, Equipamento, Vaga
from app.domain.registros import Inspecao, Ocorrencia
from app.domain.servico import RecursoAfetado, ServicoDominioTerminal
from app.domain.tipos import (
    CategoriaEquipamento,
    FuncaoFuncionario,
    ImpactoOcorrencia,
    SeveridadeOcorrencia,
    TipoOperacao,
    TipoRecurso,
)
from app.domain.triagem import ServicoDeTriagem

F = FuncaoFuncionario

SUPERVISAO = frozenset({F.SUPERVISOR, F.ADMINISTRADOR})

REGISTRAR_CHEGADA = "registrar_chegada"
VALIDAR_DOCUMENTACAO = "validar_documentacao"
REGISTRAR_INSPECAO = "registrar_inspecao"
AUTORIZAR_ENTRADA = "autorizar_entrada"
INICIAR_OPERACAO = "iniciar_operacao"
INTERROMPER = "interromper"
FINALIZAR_OPERACAO = "finalizar_operacao"
CANCELAR = "cancelar"
LIBERAR_CAMINHAO = "liberar_caminhao"
REGISTRAR_OCORRENCIA = "registrar_ocorrencia"
RESOLVER_OCORRENCIA = "resolver_ocorrencia"
ALTERAR_MANUTENCAO = "alterar_manutencao"
ALTERAR_INTERDICAO = "alterar_interdicao"
# RF10: as quatro ações de capacidade têm a mesma regra (administração), mas cada uma tem o nome do
# método do serviço, como as demais.
ADICIONAR_VAGAS = "adicionar_vagas"
ADICIONAR_DOCAS = "adicionar_docas"
ADICIONAR_EQUIPAMENTOS = "adicionar_equipamentos"
DESATIVAR_RECURSO = "desativar_recurso"
GERENCIAR_FUNCIONARIOS = "gerenciar_funcionarios"

MENSAGEM_SO_SUPERVISAO = "Ação reservada à supervisão ou administração."
MENSAGEM_SEM_PERMISSAO = "Sua função não tem permissão para esta ação."
MENSAGEM_INATIVO = "Funcionário inativo: a ação não é permitida."


class PoliticaDeFuncoes:
    """Para cada ação, as funções autorizadas. Ação ausente da política é NEGADA (D4-P)."""

    def __init__(self, exigidas: Mapping[str, Collection[FuncaoFuncionario]]) -> None:
        self._exigidas: Mapping[str, frozenset[FuncaoFuncionario]] = MappingProxyType(
            {acao: frozenset(funcoes) for acao, funcoes in exigidas.items()}
        )

    def funcoes_de(self, acao: str) -> frozenset[FuncaoFuncionario] | None:
        return self._exigidas.get(acao)

    @property
    def acoes(self) -> frozenset[str]:
        return frozenset(self._exigidas)

    def acoes_da_funcao(self, funcao: FuncaoFuncionario) -> list[str]:
        """As ações que a função pode executar, em ordem alfabética (para a API informar)."""
        return sorted(acao for acao, funcoes in self._exigidas.items() if funcao in funcoes)

    def autoriza(self, acao: str, funcionario: Funcionario) -> bool:
        funcoes = self.funcoes_de(acao)
        return funcoes is not None and funcionario.ativo and funcionario.funcao in funcoes

    def verificar(self, acao: str, funcionario: Funcionario) -> None:
        if not funcionario.ativo:
            raise ErroDePermissao(MENSAGEM_INATIVO)
        funcoes = self.funcoes_de(acao)
        if funcoes is None or funcionario.funcao not in funcoes:
            so_supervisao = funcoes is not None and funcoes <= SUPERVISAO
            raise ErroDePermissao(
                MENSAGEM_SO_SUPERVISAO if so_supervisao else MENSAGEM_SEM_PERMISSAO
            )


POLITICA_VIGENTE = PoliticaDeFuncoes(
    {
        REGISTRAR_CHEGADA: {F.RECEPCAO, *SUPERVISAO},
        VALIDAR_DOCUMENTACAO: {F.RECEPCAO, *SUPERVISAO},
        REGISTRAR_INSPECAO: {F.INSPETOR, *SUPERVISAO},
        AUTORIZAR_ENTRADA: {F.RECEPCAO, *SUPERVISAO},
        INICIAR_OPERACAO: {F.OPERADOR},
        INTERROMPER: {F.OPERADOR, *SUPERVISAO},
        FINALIZAR_OPERACAO: {F.OPERADOR, *SUPERVISAO},
        CANCELAR: {F.RECEPCAO, *SUPERVISAO},
        LIBERAR_CAMINHAO: {F.RECEPCAO, *SUPERVISAO},
        REGISTRAR_OCORRENCIA: set(F),
        RESOLVER_OCORRENCIA: SUPERVISAO,
        ALTERAR_MANUTENCAO: SUPERVISAO,
        ALTERAR_INTERDICAO: SUPERVISAO,
        ADICIONAR_VAGAS: {F.ADMINISTRADOR},
        ADICIONAR_DOCAS: {F.ADMINISTRADOR},
        ADICIONAR_EQUIPAMENTOS: {F.ADMINISTRADOR},
        DESATIVAR_RECURSO: {F.ADMINISTRADOR},
        GERENCIAR_FUNCIONARIOS: {F.ADMINISTRADOR},
    }
)


class ServicoComControleDeFuncao:
    """Mesma interface pública do ``ServicoDominioTerminal``, com um método explícito por ação.

    Cada ação pergunta à política, ANTES de qualquer outra validação, se o responsável está ativo
    e tem função autorizada; o nome da ação é o do método. Toda ação tem linha na
    ``POLITICA_VIGENTE`` (ação sem linha é negada). Consultas (``previa_alocacao``,
    ``ordenar_fila``) não têm responsável e delegam direto.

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

    def adicionar_vagas(
        self, area_id: UUID, quantidade: int, responsavel: Funcionario, ctx: Contexto
    ) -> list[Vaga]:
        self._politica.verificar(ADICIONAR_VAGAS, responsavel)
        return self._servico.adicionar_vagas(area_id, quantidade, responsavel, ctx)

    def adicionar_docas(
        self,
        area_id: UUID,
        quantidade: int,
        responsavel: Funcionario,
        ctx: Contexto,
        tipo: TipoOperacao | None = None,
    ) -> list[Doca]:
        self._politica.verificar(ADICIONAR_DOCAS, responsavel)
        return self._servico.adicionar_docas(area_id, quantidade, responsavel, ctx, tipo)

    def adicionar_equipamentos(
        self,
        categoria: CategoriaEquipamento,
        quantidade: int,
        responsavel: Funcionario,
        ctx: Contexto,
        tipos_compativeis: frozenset[TipoOperacao] | None = None,
        aceita_carga_fragil: bool = False,
    ) -> list[Equipamento]:
        self._politica.verificar(ADICIONAR_EQUIPAMENTOS, responsavel)
        return self._servico.adicionar_equipamentos(
            categoria, quantidade, responsavel, ctx, tipos_compativeis, aceita_carga_fragil
        )

    def desativar_recurso(
        self, tipo: TipoRecurso, recurso_id: UUID, responsavel: Funcionario
    ) -> Vaga | Doca | Equipamento:
        self._politica.verificar(DESATIVAR_RECURSO, responsavel)
        return self._servico.desativar_recurso(tipo, recurso_id, responsavel)

    # --- demais ações do ciclo de vida -------------------------------------------------------
    def autorizar_entrada(
        self, operacao: Operacao, vaga_id: UUID, responsavel: Funcionario, ctx: Contexto
    ) -> Vaga:
        self._politica.verificar(AUTORIZAR_ENTRADA, responsavel)
        return self._servico.autorizar_entrada(operacao, vaga_id, responsavel, ctx)

    def iniciar_operacao(
        self, operacao: Operacao, operador: Funcionario, ctx: Contexto
    ) -> ResultadoInicio:
        self._politica.verificar(INICIAR_OPERACAO, operador)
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
        self._politica.verificar(INTERROMPER, responsavel)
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
        self._politica.verificar(CANCELAR, responsavel)
        return self._servico.cancelar(operacao, motivo, responsavel, ctx)

    def finalizar_operacao(
        self, operacao: Operacao, responsavel: Funcionario, ctx: Contexto
    ) -> None:
        self._politica.verificar(FINALIZAR_OPERACAO, responsavel)
        self._servico.finalizar_operacao(operacao, responsavel, ctx)

    def liberar_caminhao(self, operacao: Operacao, responsavel: Funcionario, ctx: Contexto) -> None:
        self._politica.verificar(LIBERAR_CAMINHAO, responsavel)
        self._servico.liberar_caminhao(operacao, responsavel, ctx)

    # --- consultas: sem responsável, sem verificação -----------------------------------------
    def previa_alocacao(self, operacao: Operacao) -> SelecaoDeRecursos:
        return self._servico.previa_alocacao(operacao)

    def ordenar_fila(self, operacoes: Iterable[Operacao], agora: datetime) -> list[ItemFila]:
        return self._servico.ordenar_fila(operacoes, agora)


class ServicoDeTriagemComControleDeFuncao:
    """Mesma interface do ``ServicoDeTriagem``, com a pergunta à política antes de cada ação.

    A triagem (chegada, documentação, inspeção) também passa pela matriz: o responsável precisa
    estar ativo e ter função autorizada. Sem ``__getattr__``: nada passa sem estar declarado aqui.
    """

    def __init__(
        self,
        triagem: ServicoDeTriagem | None = None,
        politica: PoliticaDeFuncoes = POLITICA_VIGENTE,
    ) -> None:
        self._triagem = triagem or ServicoDeTriagem()
        self._politica = politica

    def criar_operacao(
        self,
        caminhao: Caminhao,
        motorista: Motorista,
        carga: Carga,
        tipo: TipoOperacao,
        responsavel: Funcionario,
        ctx: Contexto,
        *,
        documentacao_regular: bool,
        exige_inspecao: bool = False,
        transportadora: Transportadora | None = None,
    ) -> Operacao:
        self._politica.verificar(REGISTRAR_CHEGADA, responsavel)
        return self._triagem.criar_operacao(
            caminhao,
            motorista,
            carga,
            tipo,
            responsavel,
            ctx,
            documentacao_regular=documentacao_regular,
            exige_inspecao=exige_inspecao,
            transportadora=transportadora,
        )

    def validar_documentacao(
        self,
        operacao: Operacao,
        regular: bool,
        responsavel: Funcionario,
        ctx: Contexto,
        observacao: str | None = None,
    ) -> Ocorrencia | None:
        self._politica.verificar(VALIDAR_DOCUMENTACAO, responsavel)
        return self._triagem.validar_documentacao(operacao, regular, responsavel, ctx, observacao)

    def registrar_inspecao(
        self,
        operacao: Operacao,
        resultado: str,
        aprovada: bool,
        responsavel: Funcionario,
        ctx: Contexto,
    ) -> Inspecao:
        self._politica.verificar(REGISTRAR_INSPECAO, responsavel)
        return self._triagem.registrar_inspecao(operacao, resultado, aprovada, responsavel, ctx)
