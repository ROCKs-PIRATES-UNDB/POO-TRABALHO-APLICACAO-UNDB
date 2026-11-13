"""Fachada do domínio (padrão Facade): um ponto único para as ações do terminal.

A camada de aplicação (B5) carrega as operações e os recursos, chama um método daqui e
persiste o resultado. Cada método valida TUDO antes de alterar qualquer coisa: se levantar
``ErroDeDominio``, nem a operação nem os recursos foram tocados (sem efeito parcial).

Este serviço NÃO verifica quem executa a ação (isso é do ``ServicoComControleDeFuncao``, em
``permissoes.py``), à exceção da regra de início (RF03), que faz parte da própria alocação.
Também não guarda nada: não há banco nem repositório aqui.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from app.domain.alocacao import AlocadorDeRecursos, ResultadoInicio, SelecaoDeRecursos
from app.domain.cadastro import Caminhao, Carga, Funcionario, Motorista
from app.domain.compatibilidade import vaga_adequada
from app.domain.contexto import Contexto
from app.domain.erros import ErroDeDominio, NaoEncontrado
from app.domain.fila import FilaAtendimento, ItemFila, PoliticaFila
from app.domain.operacao import FabricaOperacao, Operacao, limpar_descricao_interrupcao
from app.domain.recursos import Area, Recursos, Vaga
from app.domain.registros import Inspecao, Ocorrencia
from app.domain.tipos import (
    ImpactoOcorrencia,
    SeveridadeOcorrencia,
    TipoOperacao,
    TipoRecurso,
)


@dataclass(frozen=True)
class RecursoAfetado:
    """Recurso apontado por uma ocorrência (tipo + id)."""

    tipo: TipoRecurso
    id: UUID


class ServicoDominioTerminal:
    def __init__(self, recursos: Recursos, politica_fila: PoliticaFila | None = None) -> None:
        self.recursos = recursos
        self.alocador = AlocadorDeRecursos(recursos)
        self.fila = FilaAtendimento(politica_fila)

    # --- chegada e triagem ---------------------------------------------------------------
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
    ) -> Operacao:
        return FabricaOperacao.criar(
            ctx,
            caminhao,
            motorista,
            carga,
            tipo,
            documentacao_regular=documentacao_regular,
            exige_inspecao=exige_inspecao,
            responsavel_id=responsavel.id,
        )

    def validar_documentacao(
        self, operacao: Operacao, regular: bool, responsavel: Funcionario, ctx: Contexto
    ) -> Ocorrencia | None:
        return operacao.validar_documentacao(regular, ctx, responsavel.id)

    def registrar_inspecao(
        self,
        operacao: Operacao,
        resultado: str,
        aprovada: bool,
        responsavel: Funcionario,
        ctx: Contexto,
    ) -> Inspecao:
        return operacao.registrar_inspecao(resultado, aprovada, ctx, responsavel.id)

    # --- entrada, início, interrupção ----------------------------------------------------
    def autorizar_entrada(
        self, operacao: Operacao, vaga_id: UUID, responsavel: Funcionario, ctx: Contexto
    ) -> Vaga:
        operacao.verificar_liberada_para_entrada()
        vaga = self.recursos.obter_vaga(vaga_id)
        if not vaga_adequada(vaga, operacao.carga):
            raise ErroDeDominio("Vaga indisponível ou inadequada para a carga.")
        operacao.registrar_entrada_no_patio(ctx, responsavel.id)
        vaga.ocupar(operacao.id)
        return vaga

    def previa_alocacao(self, operacao: Operacao) -> SelecaoDeRecursos:
        """O conjunto que seria reservado agora, sem reservar."""
        return self.alocador.selecionar(operacao)

    def iniciar_operacao(
        self, operacao: Operacao, operador: Funcionario, ctx: Contexto
    ) -> ResultadoInicio:
        """Inicia ou retoma. Sem conjunto completo, aguarda recurso sem reservar nada."""
        return self.alocador.iniciar(operacao, operador, ctx)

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
        """Abre ocorrência (atraso ou equipamento quebrado), libera doca e equipamento e MANTÉM
        a vaga. Equipamento quebrado vai para manutenção e passa a ser o recurso da ocorrência."""
        descricao = limpar_descricao_interrupcao(descricao)
        if recurso is not None and not self.recursos.existe(recurso.tipo, recurso.id):
            raise NaoEncontrado("Recurso não encontrado.")
        equipamento = self.recursos.equipamento_da(operacao.id)
        doca = self.recursos.doca_da(operacao.id)
        quebrou = equipamento_quebrado and equipamento is not None
        if quebrou and equipamento is not None:
            recurso = RecursoAfetado(TipoRecurso.EQUIPAMENTO, equipamento.id)
        ocorrencia = operacao.interromper(
            descricao,
            ctx,
            responsavel.id,
            equipamento_quebrado=equipamento_quebrado,
            doca_id=doca.id if doca is not None else None,
            severidade=severidade,
            impacto=impacto,
            recurso_tipo=recurso.tipo if recurso is not None else None,
            recurso_id=recurso.id if recurso is not None else None,
        )
        self.recursos.liberar_da_operacao(
            operacao.id, manter_vaga=True, equipamento_em_manutencao=quebrou
        )
        return ocorrencia

    # --- encerramento --------------------------------------------------------------------
    def cancelar(
        self, operacao: Operacao, motivo: str, responsavel: Funcionario, ctx: Contexto
    ) -> Ocorrencia:
        """Só onde o fluxo oferece ``cancel`` (não em andamento: interromper antes). Libera TODOS
        os recursos, inclusive a vaga."""
        ocorrencia = operacao.registrar_cancelamento(motivo, ctx, responsavel.id)
        self.recursos.liberar_da_operacao(operacao.id)
        return ocorrencia

    def finalizar_operacao(
        self, operacao: Operacao, responsavel: Funcionario, ctx: Contexto
    ) -> None:
        operacao.registrar_finalizacao(ctx, responsavel.id)
        self.recursos.liberar_da_operacao(operacao.id)

    def liberar_caminhao(self, operacao: Operacao, responsavel: Funcionario, ctx: Contexto) -> None:
        operacao.registrar_liberacao(ctx, responsavel.id)
        self.recursos.liberar_da_operacao(operacao.id)

    # --- supervisão (a função é verificada no Proxy) -------------------------------------
    def resolver_ocorrencia(
        self, operacao: Operacao, ocorrencia_id: UUID, responsavel: Funcionario, ctx: Contexto
    ) -> Ocorrencia:
        return operacao.resolver_ocorrencia(ocorrencia_id, ctx, responsavel.id)

    def alterar_manutencao(
        self,
        tipo: TipoRecurso,
        recurso_id: UUID,
        em_manutencao: bool,
        responsavel: Funcionario,  # noqa: ARG002 - usado pelo Proxy; sem evento no domínio
    ) -> None:
        self.recursos.alterar_manutencao(tipo, recurso_id, em_manutencao)

    def alterar_interdicao(
        self,
        area_id: UUID,
        interditada: bool,
        responsavel: Funcionario,  # noqa: ARG002 - usado pelo Proxy; sem evento no domínio
        motivo: str | None = None,
    ) -> Area:
        return self.recursos.alterar_interdicao(area_id, interditada, motivo)

    # --- consulta ------------------------------------------------------------------------
    def ordenar_fila(self, operacoes: Iterable[Operacao], agora: datetime) -> list[ItemFila]:
        return self.fila.ordenar(operacoes, agora)
