"""Rotas da B7 e da B8: ocorrências, recursos, fila, painel e relatório.

Mesmo princípio das demais rotas: só traduzem. Todas exigem autenticação; escrita passa pela
matriz de funções no domínio (ocorrência: todas; resolver, manutenção e interdição: supervisão e
administração). Leituras valem para qualquer funcionário ativo autenticado.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.v1.deps import (
    Fabrica,
    RelogioDaApi,
    Usuario,
    get_alterar_interdicao,
    get_alterar_manutencao,
    get_registrar_ocorrencia,
    get_resolver_ocorrencia,
    get_settings,
    usuario_autenticado,
)
from app.api.v1.esquemas_gestao import (
    AreaResposta,
    FinalizadasNoPeriodoResposta,
    InterdicaoEntrada,
    ItemDaFila,
    ManutencaoEntrada,
    OcorrenciaEntrada,
    OcorrenciasResposta,
    OperacaoResumo,
    PainelResposta,
    RecursosResposta,
    RelatorioResposta,
    area_resposta,
    finalizadas_no_periodo_resposta,
    item_da_fila,
    ocorrencias_resposta,
    operacao_resumo,
    painel_resposta,
    recursos_resposta,
    relatorio_resposta,
)
from app.api.v1.esquemas_operacao import OperacaoResposta, operacao_resposta
from app.application.casos_de_uso import (
    AlterarInterdicao,
    AlterarManutencao,
    ComandoInterdicao,
    ComandoManutencao,
    ComandoRegistrarOcorrencia,
    ComandoResolverOcorrencia,
    ListarOcorrencias,
    ListarOperacoes,
    ListarRecursos,
    ObterFila,
    ObterFinalizadasNoPeriodo,
    ObterPainel,
    ObterRelatorio,
    RegistrarOcorrencia,
    ResolverOcorrencia,
)
from app.application.repositorios import FiltroDeOcorrencias
from app.core.config import Settings
from app.domain.cadastro import normalizar_placa
from app.domain.tipos import (
    EstadoCaminhao,
    EstadoOcorrencia,
    SeveridadeOcorrencia,
    TipoOcorrencia,
    TipoRecurso,
)

router = APIRouter(tags=["Gestão"], dependencies=[Depends(usuario_autenticado)])


def _placa_do_filtro(placa: str | None) -> str | None:
    """Normaliza a placa do filtro como o cadastro (``normalizar_placa``); placa inválida é 422."""
    return normalizar_placa(placa) if placa is not None and placa.strip() else None


# --- ocorrências (B7) -------------------------------------------------------------------------
@router.post(
    "/operations/{operacao_id}/occurrences",
    response_model=OperacaoResposta,
    status_code=201,
    summary="Registrar uma ocorrência na operação (não muda o estado nem os recursos)",
)
def registrar_ocorrencia(
    operacao_id: UUID,
    dados: OcorrenciaEntrada,
    usuario: Usuario,
    caso: Annotated[RegistrarOcorrencia, Depends(get_registrar_ocorrencia)],
) -> OperacaoResposta:
    visao = caso.executar(
        ComandoRegistrarOcorrencia(
            operacao_id=operacao_id,
            responsavel_id=usuario.id,
            tipo=dados.tipo,
            descricao=dados.descricao,
            severidade=dados.severidade,
            impacto=dados.impacto,
            recurso_tipo=dados.recurso_tipo,
            recurso_id=dados.recurso_id,
        )
    )
    return operacao_resposta(visao)


@router.post(
    "/operations/{operacao_id}/occurrences/{ocorrencia_id}/resolve",
    response_model=OperacaoResposta,
    summary="Resolver uma ocorrência (supervisão e administração)",
)
def resolver_ocorrencia(
    operacao_id: UUID,
    ocorrencia_id: UUID,
    usuario: Usuario,
    caso: Annotated[ResolverOcorrencia, Depends(get_resolver_ocorrencia)],
) -> OperacaoResposta:
    visao = caso.executar(ComandoResolverOcorrencia(operacao_id, ocorrencia_id, usuario.id))
    return operacao_resposta(visao)


@router.get(
    "/occurrences",
    response_model=OcorrenciasResposta,
    summary="Ocorrências de todas as operações, inclusive as já finalizadas (E6.2)",
)
def listar_ocorrencias(
    fabrica: Fabrica,
    estado: Annotated[EstadoOcorrencia | None, Query(description="ABERTA ou RESOLVIDA")] = None,
    tipo: Annotated[TipoOcorrencia | None, Query()] = None,
    severidade: Annotated[SeveridadeOcorrencia | None, Query()] = None,
    operacao_id: Annotated[UUID | None, Query()] = None,
    placa: Annotated[str | None, Query(description="Placa exata (qualquer grafia)")] = None,
    limite: Annotated[int, Query(ge=1, le=ListarOcorrencias.LIMITE_MAXIMO)] = (
        ListarOcorrencias.LIMITE_PADRAO
    ),
    deslocamento: Annotated[int, Query(ge=0)] = 0,
) -> OcorrenciasResposta:
    pagina = ListarOcorrencias(fabrica).executar(
        FiltroDeOcorrencias(
            estado=estado,
            tipo=tipo,
            severidade=severidade,
            operacao_id=operacao_id,
            placa=_placa_do_filtro(placa),
        ),
        limite=limite,
        deslocamento=deslocamento,
    )
    return ocorrencias_resposta(pagina, limite=limite, deslocamento=deslocamento)


# --- recursos (B7) ----------------------------------------------------------------------------
@router.get(
    "/resources", response_model=RecursosResposta, summary="Áreas, vagas, docas e equipamentos"
)
def listar_recursos(fabrica: Fabrica) -> RecursosResposta:
    return recursos_resposta(ListarRecursos(fabrica).executar())


@router.put(
    "/resources/{tipo}/{recurso_id}/maintenance",
    response_model=RecursosResposta,
    summary="Colocar ou tirar vaga, doca ou equipamento de manutenção (supervisão/administração)",
)
def alterar_manutencao(
    tipo: TipoRecurso,
    recurso_id: UUID,
    dados: ManutencaoEntrada,
    usuario: Usuario,
    caso: Annotated[AlterarManutencao, Depends(get_alterar_manutencao)],
) -> RecursosResposta:
    recursos = caso.executar(ComandoManutencao(usuario.id, tipo, recurso_id, dados.em_manutencao))
    return recursos_resposta(recursos)


@router.put(
    "/areas/{area_id}/interdiction",
    response_model=AreaResposta,
    summary="Interditar ou reabrir uma área (supervisão/administração)",
)
def alterar_interdicao(
    area_id: UUID,
    dados: InterdicaoEntrada,
    usuario: Usuario,
    caso: Annotated[AlterarInterdicao, Depends(get_alterar_interdicao)],
) -> AreaResposta:
    area = caso.executar(ComandoInterdicao(usuario.id, area_id, dados.interditada, dados.motivo))
    return area_resposta(area)


# --- consultas (B8) ---------------------------------------------------------------------------
@router.get(
    "/operations",
    response_model=list[OperacaoResumo],
    summary="Operações (ativas por padrão); filtre por um ou mais estados",
)
def listar_operacoes(
    fabrica: Fabrica,
    estado: Annotated[list[EstadoCaminhao] | None, Query()] = None,
) -> list[OperacaoResumo]:
    return [operacao_resumo(o) for o in ListarOperacoes(fabrica).executar(estado)]


@router.get("/queue", response_model=list[ItemDaFila], summary="Fila de atendimento ordenada")
def fila(fabrica: Fabrica, relogio: RelogioDaApi) -> list[ItemDaFila]:
    return [item_da_fila(i) for i in ObterFila(fabrica, relogio).executar()]


@router.get("/dashboard", response_model=PainelResposta, summary="Painel operacional")
def painel(fabrica: Fabrica, relogio: RelogioDaApi) -> PainelResposta:
    return painel_resposta(ObterPainel(fabrica, relogio).executar())


@router.get(
    "/reports/summary",
    response_model=RelatorioResposta,
    summary="Relatório do período: operações liberadas em [de, ate)",
)
def relatorio(
    fabrica: Fabrica,
    relogio: RelogioDaApi,
    settings: Annotated[Settings, Depends(get_settings)],
    de: Annotated[datetime, Query(description="Início (com fuso), inclusivo")],
    ate: Annotated[datetime, Query(description="Fim (com fuso), exclusivo")],
) -> RelatorioResposta:
    return relatorio_resposta(
        ObterRelatorio(fabrica, relogio, settings.terminal_tz).executar(de, ate)
    )


@router.get(
    "/reports/finalized-count",
    response_model=FinalizadasNoPeriodoResposta,
    summary="Contagem de operações liberadas em [de, ate): só o total, sem o relatório completo",
)
def contagem_de_finalizadas(
    fabrica: Fabrica,
    de: Annotated[datetime, Query(description="Início (com fuso), inclusivo")],
    ate: Annotated[datetime, Query(description="Fim (com fuso), exclusivo")],
) -> FinalizadasNoPeriodoResposta:
    return finalizadas_no_periodo_resposta(ObterFinalizadasNoPeriodo(fabrica).executar(de, ate))
