"""Operação e seus registros (histórico, inspeções, ocorrências, interrupções)."""

from __future__ import annotations

from uuid import UUID

from app.application.erros import DadosInconsistentes, ErroDeUso
from app.domain.cadastro import Carga
from app.domain.erros import ErroDeValidacao
from app.domain.operacao import Operacao
from app.domain.registros import EventoHistorico, Inspecao, Interrupcao, Ocorrencia
from app.domain.tipos import TipoRecurso
from app.infrastructure.db.mapeadores.cadastro import (
    caminhao_para_dominio,
    motorista_para_dominio,
    transportadora_para_dominio,
)
from app.infrastructure.db.modelos import (
    EventoHistoricoModelo,
    InspecaoModelo,
    InterrupcaoModelo,
    OcorrenciaModelo,
    OperacaoModelo,
)

# Coluna de recurso afetado da ocorrência, por tipo de recurso (arco exclusivo, ver B3).
_COLUNA_RECURSO = {
    TipoRecurso.AREA: "area_id",
    TipoRecurso.VAGA: "vaga_id",
    TipoRecurso.DOCA: "doca_id",
    TipoRecurso.EQUIPAMENTO: "equipamento_id",
}


# --- banco -> domínio -----------------------------------------------------------------------
def evento_para_dominio(m: EventoHistoricoModelo) -> EventoHistorico:
    return EventoHistorico(
        id=m.id,
        tipo=m.tipo,
        descricao=m.descricao,
        ocorrido_em=m.ocorrido_em,
        responsavel_id=m.responsavel_id,
        estado_anterior=m.estado_anterior,
        estado_novo=m.estado_novo,
    )


def inspecao_para_dominio(m: InspecaoModelo) -> Inspecao:
    return Inspecao(
        id=m.id,
        resultado=m.resultado,
        aprovado=m.aprovado,
        realizada_em=m.realizada_em,
        responsavel_id=m.responsavel_id,
    )


def ocorrencia_para_dominio(m: OcorrenciaModelo) -> Ocorrencia:
    recurso_tipo: TipoRecurso | None = None
    recurso_id: UUID | None = None
    for tipo, coluna in _COLUNA_RECURSO.items():
        valor = getattr(m, coluna)
        if valor is not None:
            recurso_tipo, recurso_id = tipo, valor
    return Ocorrencia(
        id=m.id,
        tipo=m.tipo,
        descricao=m.descricao,
        criada_em=m.criada_em,
        responsavel_id=m.responsavel_id,
        severidade=m.severidade,
        impacto=m.impacto,
        recurso_tipo=recurso_tipo,
        recurso_id=recurso_id,
        operacao_id=m.operacao_id,
        estado=m.estado,
        resolvida_em=m.resolvida_em,
        resolvida_por=m.resolvida_por,
    )


def interrupcao_para_dominio(m: InterrupcaoModelo) -> Interrupcao:
    return Interrupcao(
        ocorrencia_id=m.ocorrencia_id,
        interrompida_em=m.interrompida_em,
        minutos_operados=m.minutos_operados,
        doca_id=m.doca_id,
        encerrada_em=m.encerrada_em,
        desfecho=m.desfecho,
    )


def operacao_para_dominio(m: OperacaoModelo) -> Operacao:
    """Exige caminhão (com transportadora), motorista, transportadora e as quatro coleções."""
    # A ordem de uma interrupção é a da sua ocorrência (nascem juntas); a data sozinha empata
    # quando duas paradas acontecem no mesmo instante.
    ordem = {o.id: o.ordem for o in m.ocorrencias}
    interrupcoes = sorted(m.interrupcoes, key=lambda i: ordem[i.ocorrencia_id])
    try:
        return Operacao.reconstituir(
            id=m.id,
            caminhao=caminhao_para_dominio(m.caminhao),
            motorista=motorista_para_dominio(m.motorista),
            transportadora=transportadora_para_dominio(m.transportadora),
            carga=Carga(m.descricao_carga, frozenset(m.caracteristicas)),
            tipo=m.tipo,
            chegada_em=m.chegada_em,
            estado=m.estado,
            documentacao_regular=m.documentacao_regular,
            exige_inspecao=m.exige_inspecao,
            responsavel_id=m.responsavel_id,
            iniciada_em=m.iniciada_em,
            finalizada_em=m.finalizada_em,
            cancelada=m.cancelada,
            motivo_cancelamento=m.motivo_cancelamento,
            tempo_operado=m.tempo_operado,
            trecho_iniciado_em=m.trecho_iniciado_em,
            historico=[evento_para_dominio(e) for e in m.eventos],
            inspecoes=[inspecao_para_dominio(i) for i in m.inspecoes],
            ocorrencias=[ocorrencia_para_dominio(o) for o in m.ocorrencias],
            interrupcoes=[interrupcao_para_dominio(i) for i in interrupcoes],
        )
    except ErroDeValidacao as erro:
        raise DadosInconsistentes(
            f"Operação {m.id} gravada com dados incoerentes: {erro}"
        ) from erro


# --- domínio -> banco -----------------------------------------------------------------------
def campos_da_operacao(o: Operacao) -> dict[str, object]:
    """Colunas da linha ``operacao`` (sem versão e sem registros filhos)."""
    return {
        "caminhao_id": o.caminhao.id,
        "motorista_id": o.motorista.id,
        "transportadora_id": o.transportadora.id,
        "tipo": o.tipo,
        "descricao_carga": o.carga.descricao,
        # Em ordem fixa: o banco guarda uma lista e o domínio um conjunto.
        "caracteristicas": sorted(o.carga.caracteristicas, key=lambda c: c.name),
        "chegada_em": o.chegada_em,
        "estado": o.estado,
        "documentacao_regular": o.documentacao_regular,
        "exige_inspecao": o.exige_inspecao,
        "responsavel_id": o.responsavel_id,
        "iniciada_em": o.iniciada_em,
        "finalizada_em": o.finalizada_em,
        "cancelada": o.cancelada,
        "motivo_cancelamento": o.motivo_cancelamento,
        "tempo_operado": o.tempo_operado,
        "trecho_iniciado_em": o.trecho_iniciado_em,
    }


def evento_para_modelo(e: EventoHistorico, operacao_id: UUID) -> EventoHistoricoModelo:
    return EventoHistoricoModelo(
        id=e.id,
        operacao_id=operacao_id,
        tipo=e.tipo,
        descricao=e.descricao,
        ocorrido_em=e.ocorrido_em,
        responsavel_id=e.responsavel_id,
        estado_anterior=e.estado_anterior,
        estado_novo=e.estado_novo,
    )


def inspecao_para_modelo(i: Inspecao, operacao_id: UUID) -> InspecaoModelo:
    return InspecaoModelo(
        id=i.id,
        operacao_id=operacao_id,
        resultado=i.resultado,
        aprovado=i.aprovado,
        realizada_em=i.realizada_em,
        responsavel_id=i.responsavel_id,
    )


def ocorrencia_para_modelo(o: Ocorrencia, operacao_id: UUID) -> OcorrenciaModelo:
    """``Ocorrencia.operacao_id`` pode vir vazio no domínio; no banco ela é sempre de uma
    operação. Vazio assume a operação que a contém; outro valor é erro de quem montou."""
    if o.operacao_id is not None and o.operacao_id != operacao_id:
        raise ErroDeUso("A ocorrência pertence a outra operação.")
    recurso: dict[str, UUID | None] = {coluna: None for coluna in _COLUNA_RECURSO.values()}
    if o.recurso_tipo is not None:
        recurso[_COLUNA_RECURSO[o.recurso_tipo]] = o.recurso_id
    return OcorrenciaModelo(
        id=o.id,
        operacao_id=operacao_id,
        tipo=o.tipo,
        descricao=o.descricao,
        criada_em=o.criada_em,
        responsavel_id=o.responsavel_id,
        severidade=o.severidade,
        impacto=o.impacto,
        estado=o.estado,
        resolvida_em=o.resolvida_em,
        resolvida_por=o.resolvida_por,
        **recurso,
    )


def interrupcao_para_modelo(i: Interrupcao, operacao_id: UUID) -> InterrupcaoModelo:
    return InterrupcaoModelo(
        ocorrencia_id=i.ocorrencia_id,
        operacao_id=operacao_id,
        interrompida_em=i.interrompida_em,
        minutos_operados=i.minutos_operados,
        doca_id=i.doca_id,
        encerrada_em=i.encerrada_em,
        desfecho=i.desfecho,
    )
