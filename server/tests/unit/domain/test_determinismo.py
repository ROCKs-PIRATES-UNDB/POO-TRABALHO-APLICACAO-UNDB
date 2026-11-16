"""Determinismo: nenhuma ação lê relógio, sorteia id ou aceita data sem fuso."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.domain.contexto import Contexto
from app.domain.erros import ErroDeValidacao
from app.domain.tipos import EstadoCaminhao as E
from tests.unit.domain.fabrica import T0


def test_ids_e_instantes_vem_do_contexto(t):
    operacao = t.chegar(minutos=5)
    assert operacao.chegada_em == T0 + timedelta(minutes=5)
    assert all(e.ocorrido_em == operacao.chegada_em for e in operacao.historico)
    assert operacao.historico[0].id.int < 10_000  # id gerado pelo contador do contexto


def test_mesmo_roteiro_gera_o_mesmo_historico():
    from tests.unit.domain.fabrica import montar_terminal

    def roteiro():
        t = montar_terminal()
        operacao = t.levar_a(t.chegar(), E.EM_OPERACAO)
        t.servico.interromper(operacao, "Chuva", t.operador, t.ctx(30))
        return [(e.id, e.tipo, e.descricao, e.ocorrido_em) for e in operacao.historico]

    assert roteiro() == roteiro()


def test_contexto_com_fusos_diferentes_da_o_mesmo_instante(t):
    brasilia = timezone(timedelta(hours=-3))
    ctx = Contexto(datetime(2026, 1, 5, 5, 0, tzinfo=brasilia), novo_id=t.ctx().novo_id)
    modelo = t.chegar()
    operacao = t.triagem.criar_operacao(
        modelo.caminhao,
        modelo.motorista,
        modelo.carga,
        modelo.tipo,
        t.recepcao,
        ctx,
        documentacao_regular=True,
    )
    assert operacao.chegada_em == T0


def test_data_sem_fuso_nao_entra_no_dominio(t):
    with pytest.raises(ErroDeValidacao, match="fuso"):
        Contexto(datetime(2026, 1, 5, 8, 0))
    operacao = t.chegar()
    with pytest.raises(ErroDeValidacao, match="fuso"):
        operacao.minutos_operados(datetime(2026, 1, 5, 9, 0))
    with pytest.raises(ErroDeValidacao):
        t.servico.ordenar_fila([operacao], datetime(2026, 1, 5, 9, 0))


def test_todas_as_datas_gravadas_tem_fuso_utc(t):
    operacao = t.levar_a(t.chegar(), E.EM_OPERACAO)
    t.servico.interromper(operacao, "Chuva", t.operador, t.ctx(30))
    datas = [
        operacao.chegada_em,
        operacao.iniciada_em,
        *[e.ocorrido_em for e in operacao.historico],
        *[o.criada_em for o in operacao.ocorrencias],
        *[i.interrompida_em for i in operacao.interrupcoes],
    ]
    assert all(d.utcoffset() == timedelta(0) for d in datas)
