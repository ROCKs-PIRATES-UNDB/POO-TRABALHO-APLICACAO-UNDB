"""Máquina de estados do caminhão (padrão State, dirigido por tabela).

Cada ``EstadoFluxo`` define, para uma etapa, os destinos permitidos e as ações oferecidas
(``acoes_permitidas``). O ``Operacao`` delega a ele.

Em relação ao back-end original (``main.py``, ``origin/backend``) há UMA mudança, aprovada na D2:
``NO_PATIO`` passa a permitir ``EM_OPERACAO`` (iniciar direto quando há todos os recursos). Antes,
o início falhava depois de reservar os recursos (defeito B-01).

As ações de cada estado são as do original. Em ``EM_OPERACAO`` NÃO há ``cancel``: é preciso
interromper antes (D2, regra de cancelamento do Front).
"""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.erros import ErroDeDominio
from app.domain.tipos import AcaoOperacao, EstadoCaminhao

E = EstadoCaminhao
A = AcaoOperacao


@dataclass(frozen=True)
class EstadoFluxo:
    estado: EstadoCaminhao
    destinos: frozenset[EstadoCaminhao]
    acoes: tuple[AcaoOperacao, ...]

    def permite(self, destino: EstadoCaminhao) -> bool:
        return destino in self.destinos


TRANSICOES: dict[EstadoCaminhao, EstadoFluxo] = {
    E.AGUARDANDO_DOCUMENTACAO: EstadoFluxo(
        E.AGUARDANDO_DOCUMENTACAO,
        frozenset({E.AGUARDANDO_INSPECAO, E.AGUARDANDO_ENTRADA, E.AGUARDANDO_LIBERACAO}),
        (A.DOCUMENTATION, A.CANCEL),
    ),
    E.AGUARDANDO_INSPECAO: EstadoFluxo(
        E.AGUARDANDO_INSPECAO,
        # D1: inspeção reprovada NÃO volta à documentação (não é irregularidade documental): a
        # operação permanece aqui, com a reprovação registrada, até uma reinspeção aprovada.
        frozenset({E.AGUARDANDO_ENTRADA, E.AGUARDANDO_LIBERACAO}),
        (A.INSPECTION, A.CANCEL),
    ),
    E.AGUARDANDO_ENTRADA: EstadoFluxo(
        E.AGUARDANDO_ENTRADA,
        frozenset({E.NO_PATIO, E.AGUARDANDO_DOCUMENTACAO, E.AGUARDANDO_LIBERACAO}),
        (A.YARD_ENTRY, A.CANCEL),
    ),
    E.NO_PATIO: EstadoFluxo(
        E.NO_PATIO,
        # D2: NO_PATIO -> EM_OPERACAO (início direto com todos os recursos).
        frozenset({E.AGUARDANDO_RECURSO, E.EM_OPERACAO, E.AGUARDANDO_LIBERACAO}),
        (A.START, A.INTERRUPT, A.CANCEL),
    ),
    E.AGUARDANDO_RECURSO: EstadoFluxo(
        E.AGUARDANDO_RECURSO,
        frozenset({E.EM_OPERACAO, E.AGUARDANDO_LIBERACAO}),
        (A.START, A.INTERRUPT, A.CANCEL),
    ),
    E.EM_OPERACAO: EstadoFluxo(
        E.EM_OPERACAO,
        frozenset({E.AGUARDANDO_RECURSO, E.AGUARDANDO_LIBERACAO}),
        (A.FINISH, A.INTERRUPT),  # sem CANCEL: interromper antes (D2)
    ),
    E.AGUARDANDO_LIBERACAO: EstadoFluxo(
        E.AGUARDANDO_LIBERACAO, frozenset({E.FINALIZADO}), (A.RELEASE,)
    ),
    E.FINALIZADO: EstadoFluxo(E.FINALIZADO, frozenset(), ()),
}

# Estados terminais: a operação terminou e o caminhão deixou o terminal. Só ``FINALIZADO``.
# ``AGUARDANDO_LIBERACAO`` NÃO é terminal: operações concluídas, interrompidas ou canceladas ainda
# precisam da liberação (``release``) antes de serem encerradas (decisão D7.3). ``cancelada`` é um
# marcador da operação, não um estado.
ESTADOS_TERMINAIS: frozenset[EstadoCaminhao] = frozenset({E.FINALIZADO})
# Uma operação "ativa" é qualquer uma fora dos estados terminais.
ESTADOS_ATIVOS: frozenset[EstadoCaminhao] = frozenset(EstadoCaminhao) - ESTADOS_TERMINAIS

# Etapas em que o caminhão entra na fila de atendimento (``FilaAtendimento.ordenar``).
ESTADOS_NA_FILA: frozenset[EstadoCaminhao] = frozenset(
    {E.AGUARDANDO_ENTRADA, E.NO_PATIO, E.AGUARDANDO_RECURSO}
)

# Recursos que a operação deve ocupar em cada etapa. Vaga: do pátio até o fim da operação.
# Doca e equipamento: só enquanto a operação está em andamento. (Usado pelas invariantes.)
RECURSOS_POR_ESTADO: dict[EstadoCaminhao, tuple[bool, bool, bool]] = {
    #                           vaga   doca   equip.
    E.AGUARDANDO_DOCUMENTACAO: (False, False, False),
    E.AGUARDANDO_INSPECAO: (False, False, False),
    E.AGUARDANDO_ENTRADA: (False, False, False),
    E.NO_PATIO: (True, False, False),
    E.AGUARDANDO_RECURSO: (True, False, False),
    E.EM_OPERACAO: (True, True, True),
    E.AGUARDANDO_LIBERACAO: (False, False, False),
    E.FINALIZADO: (False, False, False),
}


def estado_apos_documentacao_regular(
    exige_inspecao: bool, inspecao_aprovada: bool
) -> EstadoCaminhao:
    """Para onde vai uma operação cuja documentação acabou de ser validada como regular (D1).

    Se a inspeção é obrigatória e ainda não há uma aprovada, a próxima etapa é a inspeção; a
    entrada só é liberada com a inspeção aprovada.
    """
    if exige_inspecao and not inspecao_aprovada:
        return E.AGUARDANDO_INSPECAO
    return E.AGUARDANDO_ENTRADA


def estado_inicial(documentacao_regular: bool, exige_inspecao: bool) -> EstadoCaminhao:
    """``FabricaOperacao.criar``: documentação irregular -> triagem; regular com inspeção ->
    inspeção; regular sem inspeção -> aguarda entrada."""
    if not documentacao_regular:
        return E.AGUARDANDO_DOCUMENTACAO
    return E.AGUARDANDO_INSPECAO if exige_inspecao else E.AGUARDANDO_ENTRADA


def exigir_estado(atual: EstadoCaminhao, permitidos: set[EstadoCaminhao], mensagem: str) -> None:
    if atual not in permitidos:
        raise ErroDeDominio(mensagem)
