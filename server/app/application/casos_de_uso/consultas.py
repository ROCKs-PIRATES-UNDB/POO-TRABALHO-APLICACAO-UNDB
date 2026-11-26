"""Consultas (B8): lista de operações, recursos, fila, painel e relatório.

Só leitura: nenhum destes casos de uso grava, trava linha ou emite evento. A fila usa a política
vigente gravada no banco (ou a padrão) e o MESMO ordenador do domínio; o painel e o relatório só
contam e somam o que as operações e os recursos já dizem. Nenhuma meta, limite ou "nível de
serviço" é inventado aqui: sem requisito, o painel mostra números, não semáforos.

Limite conhecido: o relatório carrega as operações finalizadas e filtra o período em memória
(suficiente para o porte acadêmico); com volume real, a filtragem desce para uma consulta SQL.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.application.repositorios import FiltroDeOcorrencias, PaginaDeOcorrencias
from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho
from app.core.tempo import Relogio
from app.domain.erros import ErroDeValidacao
from app.domain.fila import FilaAtendimento, ItemFila
from app.domain.operacao import Operacao
from app.domain.recursos import Recursos
from app.domain.tipos import (
    EstadoCaminhao,
    EstadoOcorrencia,
    TipoOcorrencia,
)

ESTADOS_ATIVOS: frozenset[EstadoCaminhao] = frozenset(
    e for e in EstadoCaminhao if e is not EstadoCaminhao.FINALIZADO
)


class ListarOperacoes:
    """Operações por estado (ativas por padrão), da chegada mais antiga para a mais nova."""

    def __init__(self, fabrica: FabricaDeUnidadeDeTrabalho) -> None:
        self._fabrica = fabrica

    def executar(self, estados: Collection[EstadoCaminhao] | None = None) -> list[Operacao]:
        with self._fabrica() as uow:
            return uow.operacoes.listar_por_estados(estados or ESTADOS_ATIVOS)


class ListarOcorrencias:
    """Ocorrências de todas as operações (ativas ou finalizadas), com a placa e o estado da
    operação. Só leitura: não resolve, não registra e não depende do estado da operação.

    A resolução continua sendo do ``ResolverOcorrencia`` (mesma regra, mesma matriz de funções).
    """

    LIMITE_PADRAO = 100
    LIMITE_MAXIMO = 500

    def __init__(self, fabrica: FabricaDeUnidadeDeTrabalho) -> None:
        self._fabrica = fabrica

    def executar(
        self,
        filtro: FiltroDeOcorrencias | None = None,
        *,
        limite: int = LIMITE_PADRAO,
        deslocamento: int = 0,
    ) -> PaginaDeOcorrencias:
        if not 1 <= limite <= self.LIMITE_MAXIMO:
            raise ErroDeValidacao(f"O limite deve estar entre 1 e {self.LIMITE_MAXIMO}.")
        if deslocamento < 0:
            raise ErroDeValidacao("O deslocamento não pode ser negativo.")
        with self._fabrica() as uow:  # sem commit: nada é gravado
            return uow.operacoes.listar_ocorrencias(
                filtro or FiltroDeOcorrencias(), limite=limite, deslocamento=deslocamento
            )


class ListarRecursos:
    def __init__(self, fabrica: FabricaDeUnidadeDeTrabalho) -> None:
        self._fabrica = fabrica

    def executar(self) -> Recursos:
        with self._fabrica() as uow:
            return uow.recursos.carregar()


class ObterFila:
    """A fila de atendimento ordenada pela política vigente, com a pontuação explicada."""

    def __init__(self, fabrica: FabricaDeUnidadeDeTrabalho, relogio: Relogio) -> None:
        self._fabrica = fabrica
        self._relogio = relogio

    def executar(self) -> list[ItemFila]:
        agora = self._relogio.agora()
        with self._fabrica() as uow:
            politica = uow.politica_fila.vigente()
            operacoes = uow.operacoes.listar_por_estados(ESTADOS_ATIVOS)
        return FilaAtendimento(politica).ordenar(operacoes, agora)


@dataclass(frozen=True)
class ResumoDeRecursos:
    total: int
    por_estado: dict[str, int]


@dataclass(frozen=True)
class Painel:
    gerado_em: datetime
    operacoes_ativas: int
    operacoes_por_estado: dict[str, int]
    fila_tamanho: int
    maior_espera_na_fila_minutos: float
    vagas: ResumoDeRecursos
    docas: ResumoDeRecursos
    equipamentos: ResumoDeRecursos
    areas_interditadas: int
    ocorrencias_abertas: int
    ocorrencias_abertas_por_tipo: dict[str, int]


def _resumo(recursos: Collection[object]) -> ResumoDeRecursos:
    contagem = Counter(r.estado.value for r in recursos)  # type: ignore[attr-defined]
    return ResumoDeRecursos(total=len(recursos), por_estado=dict(sorted(contagem.items())))


class ObterPainel:
    def __init__(self, fabrica: FabricaDeUnidadeDeTrabalho, relogio: Relogio) -> None:
        self._fabrica = fabrica
        self._relogio = relogio

    def executar(self) -> Painel:
        agora = self._relogio.agora()
        with self._fabrica() as uow:
            politica = uow.politica_fila.vigente()
            operacoes = uow.operacoes.listar_por_estados(ESTADOS_ATIVOS)
            recursos = uow.recursos.carregar()
        fila = FilaAtendimento(politica).ordenar(operacoes, agora)
        abertas = [
            o for op in operacoes for o in op.ocorrencias if o.estado is EstadoOcorrencia.ABERTA
        ]
        por_estado = Counter(op.estado.value for op in operacoes)
        return Painel(
            gerado_em=agora,
            operacoes_ativas=len(operacoes),
            operacoes_por_estado={e.value: por_estado.get(e.value, 0) for e in ESTADOS_ATIVOS},
            fila_tamanho=len(fila),
            maior_espera_na_fila_minutos=max((i.espera_minutos for i in fila), default=0.0),
            vagas=_resumo(recursos.vagas),
            docas=_resumo(recursos.docas),
            equipamentos=_resumo(recursos.equipamentos),
            areas_interditadas=sum(1 for a in recursos.areas if a.interditada),
            ocorrencias_abertas=len(abertas),
            ocorrencias_abertas_por_tipo=dict(
                sorted(Counter(o.tipo.value for o in abertas).items())
            ),
        )


@dataclass(frozen=True)
class Relatorio:
    de: datetime
    ate: datetime
    finalizadas: int
    concluidas: int
    canceladas: int
    tempo_medio_operado_minutos: float | None
    espera_media_ate_inicio_minutos: float | None
    ocorrencias_por_tipo: dict[str, int]
    interrupcoes: int


def _media(valores: list[float]) -> float | None:
    return round(sum(valores) / len(valores), 1) if valores else None


def liberada_em(operacao: Operacao) -> datetime | None:
    """O instante da liberação efetiva (o evento que levou a ``FINALIZADO``), se já ocorreu.

    ``finalizada_em`` da operação marca o fim da EXECUÇÃO (e só existe para quem executou); a
    liberação vale para todas, inclusive as canceladas, por isso o período do relatório usa esta.
    """
    return next(
        (
            e.ocorrido_em
            for e in reversed(operacao.historico)
            if e.estado_novo is EstadoCaminhao.FINALIZADO
        ),
        None,
    )


class ObterRelatorio:
    """Operações liberadas (``FINALIZADO``) cuja liberação está em ``[de, ate)``.

    Média do tempo operado: só as que de fato operaram. Espera até o início: chegada -> primeiro
    início, só das que iniciaram. Canceladas entram na contagem de finalizadas, mas não nas médias.
    """

    LIMITE_DO_PERIODO = timedelta(days=366)

    def __init__(self, fabrica: FabricaDeUnidadeDeTrabalho) -> None:
        self._fabrica = fabrica

    def executar(self, de: datetime, ate: datetime) -> Relatorio:
        if de.tzinfo is None or ate.tzinfo is None:
            raise ErroDeValidacao("Informe o período com fuso horário.")
        if ate <= de:
            raise ErroDeValidacao("O fim do período deve ser depois do início.")
        if ate - de > self.LIMITE_DO_PERIODO:
            raise ErroDeValidacao("O período do relatório pode ter no máximo 366 dias.")
        with self._fabrica() as uow:
            todas = uow.operacoes.listar_por_estados([EstadoCaminhao.FINALIZADO])
        no_periodo = [o for o in todas if (t := liberada_em(o)) is not None and de <= t < ate]
        concluidas = [o for o in no_periodo if not o.cancelada]
        operadas = [o for o in no_periodo if o.iniciada_em is not None]
        tipos: Counter[TipoOcorrencia] = Counter(
            oc.tipo for o in no_periodo for oc in o.ocorrencias
        )
        return Relatorio(
            de=de,
            ate=ate,
            finalizadas=len(no_periodo),
            concluidas=len(concluidas),
            canceladas=len(no_periodo) - len(concluidas),
            tempo_medio_operado_minutos=_media(
                [o.tempo_operado.total_seconds() / 60 for o in operadas]
            ),
            espera_media_ate_inicio_minutos=_media(
                [(o.iniciada_em - o.chegada_em).total_seconds() / 60 for o in operadas]  # type: ignore[operator]
            ),
            ocorrencias_por_tipo={
                t.value: n for t, n in sorted(tipos.items(), key=lambda x: x[0].value)
            },
            interrupcoes=sum(len(o.interrupcoes) for o in no_periodo),
        )


__all__ = [
    "ESTADOS_ATIVOS",
    "ListarOcorrencias",
    "ListarOperacoes",
    "ListarRecursos",
    "ObterFila",
    "ObterPainel",
    "ObterRelatorio",
    "Painel",
    "Relatorio",
    "ResumoDeRecursos",
]
