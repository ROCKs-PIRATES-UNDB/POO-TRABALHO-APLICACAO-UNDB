"""M-01 (domínio): a verificação restrita às operações dadas."""

from __future__ import annotations

from app.domain.invariantes import verificar_invariantes, verificar_invariantes_das_operacoes
from app.domain.tipos import EstadoCaminhao as E
from tests.unit.domain.fabrica import corromper


def _codigos(violacoes) -> set[str]:
    return {v.codigo for v in violacoes}


def test_terminal_consistente_nao_tem_violacao(t):
    a = t.levar_a(t.chegar(), E.EM_OPERACAO)
    b = t.levar_a(t.chegar(), E.NO_PATIO)
    assert verificar_invariantes_das_operacoes([a, b], t.recursos) == []


def test_acusa_o_desvio_na_operacao_dada(t):
    operacao = t.levar_a(t.chegar(), E.EM_OPERACAO)
    operacao.registrar_finalizacao(t.ctx(60), t.operador.id)  # desvio da porta única
    assert {"VAGA_INESPERADA", "DOCA_INESPERADA", "EQUIPAMENTO_INESPERADO"} <= _codigos(
        verificar_invariantes_das_operacoes([operacao], t.recursos)
    )


def test_acusa_recurso_incompativel_ocupado_pela_operacao(t):
    operacao = t.levar_a(t.chegar(), E.EM_OPERACAO)
    ocupado = t.recursos.equipamento_da(operacao.id)
    assert ocupado is not None
    corromper(ocupado, tipos_compativeis=frozenset())
    assert "EQUIPAMENTO_INCOMPATIVEL" in _codigos(
        verificar_invariantes_das_operacoes([operacao], t.recursos)
    )


def test_nao_julga_operacao_nem_recurso_fora_do_escopo(t):
    boa = t.levar_a(t.chegar(), E.EM_OPERACAO)
    ruim = t.levar_a(t.chegar(), E.NO_PATIO)
    ruim.registrar_cancelamento("Desistência", t.ctx(90), t.supervisor.id)  # vaga ficou ocupada
    assert verificar_invariantes_das_operacoes([boa], t.recursos) == []
    assert "VAGA_INESPERADA" in _codigos(verificar_invariantes_das_operacoes([ruim], t.recursos))


def test_coincide_com_a_verificacao_completa_quando_o_escopo_e_todo_o_terminal(t):
    a = t.levar_a(t.chegar(), E.EM_OPERACAO)
    b = t.levar_a(t.chegar(), E.NO_PATIO)
    a.registrar_finalizacao(t.ctx(70), t.operador.id)
    b.registrar_cancelamento("x", t.ctx(71), t.supervisor.id)
    completo = verificar_invariantes([a, b], t.recursos)
    assert completo
    escopo = verificar_invariantes_das_operacoes([a, b], t.recursos)
    assert sorted((v.codigo, v.operacao_id) for v in escopo) == sorted(
        (v.codigo, v.operacao_id) for v in completo
    )


def test_sem_operacoes_nao_ha_o_que_verificar(t):
    t.levar_a(t.chegar(), E.EM_OPERACAO)
    assert verificar_invariantes_das_operacoes([], t.recursos) == []
