"""Máquina de estados: tabela de transições, ações por etapa e etapa inicial."""

from __future__ import annotations

import pytest

from app.domain.erros import TransicaoInvalida
from app.domain.fluxo import ESTADOS_NA_FILA, RECURSOS_POR_ESTADO, TRANSICOES, estado_inicial
from app.domain.tipos import AcaoOperacao as A
from app.domain.tipos import EstadoCaminhao as E
from tests.unit.domain.fabrica import T0, corromper

DESTINOS = {
    E.AGUARDANDO_DOCUMENTACAO: {
        E.AGUARDANDO_INSPECAO,
        E.AGUARDANDO_ENTRADA,
        E.AGUARDANDO_LIBERACAO,
    },
    # D1: reprovação de inspeção não volta à documentação (permanece em AGUARDANDO_INSPECAO).
    E.AGUARDANDO_INSPECAO: {E.AGUARDANDO_ENTRADA, E.AGUARDANDO_LIBERACAO},
    E.AGUARDANDO_ENTRADA: {E.NO_PATIO, E.AGUARDANDO_DOCUMENTACAO, E.AGUARDANDO_LIBERACAO},
    E.NO_PATIO: {E.AGUARDANDO_RECURSO, E.EM_OPERACAO, E.AGUARDANDO_LIBERACAO},
    E.AGUARDANDO_RECURSO: {E.EM_OPERACAO, E.AGUARDANDO_LIBERACAO},
    E.EM_OPERACAO: {E.AGUARDANDO_RECURSO, E.AGUARDANDO_LIBERACAO},
    E.AGUARDANDO_LIBERACAO: {E.FINALIZADO},
    E.FINALIZADO: set(),
}
ACOES = {
    E.AGUARDANDO_DOCUMENTACAO: (A.DOCUMENTATION, A.CANCEL),
    E.AGUARDANDO_INSPECAO: (A.INSPECTION, A.CANCEL),
    E.AGUARDANDO_ENTRADA: (A.YARD_ENTRY, A.CANCEL),
    E.NO_PATIO: (A.START, A.INTERRUPT, A.CANCEL),
    E.AGUARDANDO_RECURSO: (A.START, A.INTERRUPT, A.CANCEL),
    E.EM_OPERACAO: (A.FINISH, A.INTERRUPT),
    E.AGUARDANDO_LIBERACAO: (A.RELEASE,),
    E.FINALIZADO: (),
}


def test_a_tabela_cobre_todos_os_estados():
    assert set(TRANSICOES) == set(E)
    assert set(RECURSOS_POR_ESTADO) == set(E)


@pytest.mark.parametrize("origem", list(E))
def test_destinos_permitidos_de_cada_estado(origem):
    assert set(TRANSICOES[origem].destinos) == DESTINOS[origem]


@pytest.mark.parametrize("origem", list(E))
@pytest.mark.parametrize("destino", list(E))
def test_transicao_aceita_so_o_que_a_tabela_permite(t, origem, destino):
    """Todas as 64 combinações: permitida na tabela <=> a operação aceita a mudança."""
    operacao = t.chegar()
    corromper(operacao, estado=origem)  # força a etapa só para exercitar a regra de transição
    permitido = destino in DESTINOS[origem]
    assert TRANSICOES[origem].permite(destino) is permitido
    if permitido:
        operacao.verificar_transicao(destino)
    else:
        with pytest.raises(TransicaoInvalida, match="Transição inválida"):
            operacao.verificar_transicao(destino)


@pytest.mark.parametrize("estado", list(E))
def test_acoes_permitidas_por_etapa(estado):
    assert TRANSICOES[estado].acoes == ACOES[estado]


def test_d2_no_patio_pode_ir_direto_a_em_operacao():
    assert TRANSICOES[E.NO_PATIO].permite(E.EM_OPERACAO)


def test_d2_em_operacao_nao_oferece_cancelamento():
    assert A.CANCEL not in TRANSICOES[E.EM_OPERACAO].acoes
    assert A.INTERRUPT in TRANSICOES[E.EM_OPERACAO].acoes


def test_finalizado_e_terminal():
    assert not TRANSICOES[E.FINALIZADO].destinos
    assert not TRANSICOES[E.FINALIZADO].acoes


@pytest.mark.parametrize(
    ("regular", "inspecao", "esperado"),
    [
        (False, False, E.AGUARDANDO_DOCUMENTACAO),
        (False, True, E.AGUARDANDO_DOCUMENTACAO),
        (True, True, E.AGUARDANDO_INSPECAO),
        (True, False, E.AGUARDANDO_ENTRADA),
    ],
)
def test_estado_inicial(regular, inspecao, esperado):
    assert estado_inicial(regular, inspecao) is esperado


def test_estados_da_fila():
    assert {E.AGUARDANDO_ENTRADA, E.NO_PATIO, E.AGUARDANDO_RECURSO} == set(ESTADOS_NA_FILA)


def test_recursos_exigidos_por_etapa():
    assert RECURSOS_POR_ESTADO[E.NO_PATIO] == (True, False, False)
    assert RECURSOS_POR_ESTADO[E.AGUARDANDO_RECURSO] == (True, False, False)
    assert RECURSOS_POR_ESTADO[E.EM_OPERACAO] == (True, True, True)
    for estado in (E.AGUARDANDO_DOCUMENTACAO, E.AGUARDANDO_LIBERACAO, E.FINALIZADO):
        assert RECURSOS_POR_ESTADO[estado] == (False, False, False)


def test_mudanca_de_estado_grava_evento_com_anterior_e_novo(t):
    operacao = t.chegar()
    ctx = t.ctx(5)
    operacao.registrar_entrada_no_patio(ctx, t.recepcao.id)
    evento = operacao.historico[-1]
    assert (evento.estado_anterior, evento.estado_novo) == (E.AGUARDANDO_ENTRADA, E.NO_PATIO)
    assert evento.ocorrido_em == ctx.instante and evento.responsavel_id == t.recepcao.id
    assert operacao.responsavel_id == t.recepcao.id
    assert T0 < evento.ocorrido_em
