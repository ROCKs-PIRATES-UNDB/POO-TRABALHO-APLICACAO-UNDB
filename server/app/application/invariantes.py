"""Conferir as invariantes do domínio antes de confirmar a transação (M-01).

Todo caso de uso que MUDA uma operação ou a ocupação de recursos termina assim::

    with fabrica() as uow:
        operacao = uow.operacoes.obter(id_, bloquear=True)
        recursos = uow.recursos.carregar(bloquear=True)
        servico.finalizar_operacao(operacao, quem, ctx)      # a porta única do domínio
        uow.operacoes.salvar(operacao)
        uow.recursos.salvar(recursos, ctx.instante)
        confirmar_se_consistente(uow, [operacao], recursos)  # no lugar de ``uow.commit()``

Se alguma invariante estiver violada a transação é desfeita (nada fica gravado) e sobe
``ErroDeInvariante``. É a última defesa contra um caminho que não passou pela porta única; o
banco só tem checagens locais e não enxerga "operação em ``EM_OPERACAO`` sem doca".

Casos de uso que devem usar (decisão para a B5; nenhum existe ainda): autorizar entrada, iniciar ou
retomar, interromper, cancelar, finalizar, liberar o caminhão, e a chegada e a triagem (só mexem
na operação, mas custam pouco e mantêm a regra uniforme). Manutenção e interdição não têm operação
no escopo: o próprio domínio recusa mexer em recurso ocupado.

Sem dependência de infraestrutura: usa o contrato ``UnidadeDeTrabalho``.
"""

from __future__ import annotations

from collections.abc import Iterable

from app.application.erros import ErroDeInvariante
from app.application.unidade_de_trabalho import UnidadeDeTrabalho
from app.domain.invariantes import verificar_invariantes_das_operacoes
from app.domain.operacao import Operacao
from app.domain.recursos import Recursos


def exigir_invariantes(operacoes: Iterable[Operacao], recursos: Recursos) -> None:
    """Levanta ``ErroDeInvariante`` se as operações dadas (ou os recursos que ocupam) violarem."""
    violacoes = verificar_invariantes_das_operacoes(operacoes, recursos)
    if violacoes:
        raise ErroDeInvariante(violacoes)


def confirmar_se_consistente(
    uow: UnidadeDeTrabalho, operacoes: Iterable[Operacao], recursos: Recursos
) -> None:
    """Confere as invariantes e só então confirma; se violadas, desfaz a transação e levanta."""
    try:
        exigir_invariantes(operacoes, recursos)
    except ErroDeInvariante:
        uow.rollback()
        raise
    uow.commit()
