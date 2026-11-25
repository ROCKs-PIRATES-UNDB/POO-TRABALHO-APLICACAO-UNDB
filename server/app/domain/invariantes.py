"""Verificador de invariantes do domínio.

Recebe operações e recursos e devolve a lista de violações (vazia = consistente). NÃO corrige
nada. Duas formas:

- ``verificar_invariantes``: o terminal inteiro (testes, conferência de dados lidos do banco,
  depuração).
- ``verificar_invariantes_das_operacoes``: só as operações dadas e os recursos que elas ocupam.
  É o que a camada de aplicação roda depois de uma mudança e antes do ``commit`` (ver
  ``app.application.invariantes``), sem varrer as demais operações do terminal.

Invariantes, de acordo com o fluxo:

- Vaga: exatamente uma em ``NO_PATIO``, ``AGUARDANDO_RECURSO`` e ``EM_OPERACAO``; nenhuma nas
  demais.
- Doca e equipamento: exatamente um de cada, só em ``EM_OPERACAO``; nenhum nas demais.
- Todo recurso ``OCUPADO`` aponta para uma operação que existe, e só ``OCUPADO`` tem operação.
- Recurso ocupado está numa área adequada à carga (inclui "não interditada").
- Equipamento ocupado é compatível com a carga e o tipo; doca ocupada, com o tipo da operação.
- Interrupção aberta só existe em ``AGUARDANDO_RECURSO``; no máximo uma por operação.
- ``EM_OPERACAO`` tem ``iniciada_em``; ``cancelada`` tem motivo.
- Inspeção obrigatória (D1): operação que exige inspeção e está no pátio ou além (``NO_PATIO``,
  ``AGUARDANDO_RECURSO``, ``EM_OPERACAO``) tem a inspeção mais recente aprovada. Cancelamento
  leva a ``AGUARDANDO_LIBERACAO`` sem exigir inspeção.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from app.domain.compatibilidade import (
    equipamento_serve,
    motivo_area_inadequada,
    tipo_da_doca_serve,
)
from app.domain.fluxo import RECURSOS_POR_ESTADO
from app.domain.operacao import Operacao
from app.domain.recursos import Doca, Equipamento, Recursos, Vaga
from app.domain.tipos import EstadoCaminhao, EstadoRecurso

_ESTADOS_PARA_ALEM_DA_ENTRADA = frozenset(
    {EstadoCaminhao.NO_PATIO, EstadoCaminhao.AGUARDANDO_RECURSO, EstadoCaminhao.EM_OPERACAO}
)


@dataclass(frozen=True)
class Violacao:
    codigo: str
    mensagem: str
    operacao_id: UUID | None = None
    recurso_id: UUID | None = None


# (nome, código se falta, código se sobra, código se há mais de um)
_TIPOS = (
    ("vaga", "VAGA_AUSENTE", "VAGA_INESPERADA", "VAGA_DUPLICADA"),
    ("doca", "DOCA_AUSENTE", "DOCA_INESPERADA", "DOCA_DUPLICADA"),
    ("equipamento", "EQUIPAMENTO_AUSENTE", "EQUIPAMENTO_INESPERADO", "EQUIPAMENTO_DUPLICADO"),
)


def _ocupados_por(operacao: Operacao, recursos: Recursos) -> tuple[list, list, list]:
    def meus(itens: list) -> list:
        return [
            i for i in itens if i.operacao_id == operacao.id and i.estado is EstadoRecurso.OCUPADO
        ]

    return meus(recursos.vagas), meus(recursos.docas), meus(recursos.equipamentos)


def _violacoes_da_operacao(op: Operacao, recursos: Recursos) -> list[Violacao]:
    placa, estado = op.caminhao.placa, op.estado.value
    achadas: list[Violacao] = []
    esperados = RECURSOS_POR_ESTADO[op.estado]
    for (nome, falta, sobra, duplicado), itens, deve_ter in zip(
        _TIPOS, _ocupados_por(op, recursos), esperados, strict=True
    ):
        if deve_ter and not itens:
            achadas.append(Violacao(falta, f"{placa} em {estado} deveria ocupar {nome}.", op.id))
        elif not deve_ter and itens:
            achadas.append(
                Violacao(
                    sobra, f"{placa} em {estado} não deveria ocupar {nome}.", op.id, itens[0].id
                )
            )
        elif len(itens) > 1:
            achadas.append(Violacao(duplicado, f"{placa} ocupa mais de um(a) {nome}.", op.id))

    abertas = [i for i in op.interrupcoes if i.aberta]
    if len(abertas) > 1:
        achadas.append(
            Violacao(
                "INTERRUPCAO_ABERTA_DUPLICADA",
                f"{placa} tem mais de uma interrupção aberta.",
                op.id,
            )
        )
    if abertas and op.estado is not EstadoCaminhao.AGUARDANDO_RECURSO:
        achadas.append(
            Violacao(
                "INTERRUPCAO_ABERTA_FORA_DE_ESPERA",
                f"{placa} tem interrupção aberta em {estado}.",
                op.id,
            )
        )
    if op.estado is EstadoCaminhao.EM_OPERACAO and op.iniciada_em is None:
        achadas.append(
            Violacao("INICIO_AUSENTE", f"{placa} em operação sem data de início.", op.id)
        )
    if op.estado in _ESTADOS_PARA_ALEM_DA_ENTRADA and op.inspecao_pendente:
        achadas.append(
            Violacao(
                "INSPECAO_OBRIGATORIA_NAO_APROVADA",
                f"{placa} em {estado} exige inspeção aprovada.",
                op.id,
            )
        )
    if op.cancelada and not (op.motivo_cancelamento or "").strip():
        achadas.append(Violacao("CANCELAMENTO_SEM_MOTIVO", f"{placa} cancelada sem motivo.", op.id))
    return achadas


def _violacoes_do_recurso(
    recurso: Vaga | Doca | Equipamento, por_id: dict[UUID, Operacao]
) -> list[Violacao]:
    ocupado = recurso.estado is EstadoRecurso.OCUPADO
    if ocupado and recurso.operacao_id is None:
        return [
            Violacao(
                "RECURSO_OCUPADO_SEM_OPERACAO", "Recurso ocupado sem operação.", None, recurso.id
            )
        ]
    if not ocupado and recurso.operacao_id is not None:
        return [
            Violacao(
                "RECURSO_NAO_OCUPADO_COM_OPERACAO",
                "Recurso não ocupado ainda aponta para uma operação.",
                recurso.operacao_id,
                recurso.id,
            )
        ]
    if not ocupado or recurso.operacao_id is None:
        return []
    op = por_id.get(recurso.operacao_id)
    if op is None:
        return [
            Violacao(
                "RECURSO_OCUPADO_POR_OPERACAO_INEXISTENTE",
                "Recurso ocupado por operação que não existe.",
                recurso.operacao_id,
                recurso.id,
            )
        ]
    achadas: list[Violacao] = []
    if isinstance(recurso, (Vaga, Doca)):
        motivo = motivo_area_inadequada(recurso.area, op.carga)
        if motivo is not None:
            achadas.append(
                Violacao("AREA_INADEQUADA", f"{op.caminhao.placa}: {motivo}.", op.id, recurso.id)
            )
    if isinstance(recurso, Doca) and not tipo_da_doca_serve(recurso, op.tipo):
        achadas.append(
            Violacao(
                "DOCA_DE_TIPO_INCOMPATIVEL",
                "Doca não atende ao tipo da operação.",
                op.id,
                recurso.id,
            )
        )
    if isinstance(recurso, Equipamento) and not equipamento_serve(recurso, op.carga, op.tipo):
        achadas.append(
            Violacao(
                "EQUIPAMENTO_INCOMPATIVEL",
                "Equipamento não é compatível com a carga ou o tipo da operação.",
                op.id,
                recurso.id,
            )
        )
    return achadas


def verificar_invariantes(operacoes: Iterable[Operacao], recursos: Recursos) -> list[Violacao]:
    operacoes = list(operacoes)
    por_id = {op.id: op for op in operacoes}
    violacoes: list[Violacao] = []
    for op in operacoes:
        violacoes.extend(_violacoes_da_operacao(op, recursos))
    todos: list[Vaga | Doca | Equipamento] = [
        *recursos.vagas,
        *recursos.docas,
        *recursos.equipamentos,
    ]
    for recurso in todos:
        violacoes.extend(_violacoes_do_recurso(recurso, por_id))
    return violacoes


def verificar_invariantes_das_operacoes(
    operacoes: Iterable[Operacao], recursos: Recursos
) -> list[Violacao]:
    """As mesmas regras, restritas às ``operacoes`` dadas e aos recursos ocupados por elas.

    Cobre o que uma ação sobre essas operações pode ter quebrado: a operação ocupando recurso a
    mais ou a menos para a sua etapa, e cada recurso que ela ocupa (área, tipo de doca,
    compatibilidade do equipamento). Não julga recursos de outras operações. Para isso, use
    ``verificar_invariantes``.
    """
    operacoes = list(operacoes)
    por_id = {op.id: op for op in operacoes}
    violacoes: list[Violacao] = []
    for op in operacoes:
        violacoes.extend(_violacoes_da_operacao(op, recursos))
    todos: list[Vaga | Doca | Equipamento] = [
        *recursos.vagas,
        *recursos.docas,
        *recursos.equipamentos,
    ]
    ocupados = [r for r in todos if r.operacao_id in por_id]
    for recurso in ocupados:
        violacoes.extend(_violacoes_do_recurso(recurso, por_id))
    return violacoes
