"""Repositório da política de fila: versões imutáveis, a vigente é a última."""

from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

import pytest

from app.application.erros import ReferenciaInexistente
from app.domain.erros import ErroDeValidacao
from app.domain.fila import BONUS_POR_MINUTO_PADRAO, PESOS_PADRAO, PoliticaFila
from app.domain.tipos import CaracteristicaCarga as C
from tests.integration.apoio_b4 import T0, consultar


def test_sem_versao_gravada_nao_ha_vigente(fabrica):
    with fabrica() as uow:
        assert uow.politica_fila.vigente() is None


def test_ida_e_volta_com_pesos_parciais_e_bonus_fracionado(fabrica):
    politica = PoliticaFila(pesos={C.PRIORITARIA: 90, C.FRAGIL: 5}, bonus_por_minuto=0.35)
    with fabrica() as uow:
        uow.politica_fila.definir(politica, T0)
        uow.commit()
    with fabrica() as uow:
        lida = uow.politica_fila.vigente()
    assert lida == politica
    assert dict(lida.pesos) == {C.PRIORITARIA: 90, C.FRAGIL: 5}  # o que faltou continua faltando
    assert lida.bonus_por_minuto == 0.35


def test_politica_padrao_volta_igual(fabrica):
    with fabrica() as uow:
        uow.politica_fila.definir(PoliticaFila(), T0)
        uow.commit()
    with fabrica() as uow:
        lida = uow.politica_fila.vigente()
    assert dict(lida.pesos) == dict(PESOS_PADRAO)
    assert lida.bonus_por_minuto == BONUS_POR_MINUTO_PADRAO


def test_nova_versao_vira_a_vigente_e_as_antigas_permanecem(fabrica, engine):
    primeira = PoliticaFila(pesos={C.PERIGOSA: 10}, bonus_por_minuto=1.0)
    segunda = PoliticaFila(pesos={C.PERIGOSA: 99, C.COMUM: 1}, bonus_por_minuto=2.0)
    with fabrica() as uow:
        uow.politica_fila.definir(primeira, T0)
        uow.commit()
    with fabrica() as uow:
        uow.politica_fila.definir(segunda, T0 - timedelta(days=1))  # a data informada não manda
        uow.commit()
    with fabrica() as uow:
        assert uow.politica_fila.vigente() == segunda
    assert consultar(engine, "SELECT bonus_por_minuto FROM politica_fila ORDER BY ordem") == [
        (1.0,),
        (2.0,),
    ]
    assert consultar(engine, "SELECT count(*) FROM politica_fila_peso") == [(3,)]


def test_quem_definiu_fica_registrado(fabrica, engine, c, sessao):
    f = c.funcionario()
    sessao.commit()
    with fabrica() as uow:
        uow.politica_fila.definir(PoliticaFila(), T0, f.id)
        uow.commit()
    assert consultar(engine, "SELECT definida_por, definida_em FROM politica_fila") == [(f.id, T0)]


def test_definida_por_inexistente(fabrica):
    with fabrica() as uow, pytest.raises(ReferenciaInexistente) as info:
        uow.politica_fila.definir(PoliticaFila(), T0, uuid4())
    assert "funcionário" in str(info.value)


def test_instante_sem_fuso_e_recusado(fabrica, engine):
    with fabrica() as uow, pytest.raises(ErroDeValidacao):
        uow.politica_fila.definir(PoliticaFila(), T0.replace(tzinfo=None))
    assert consultar(engine, "SELECT count(*) FROM politica_fila") == [(0,)]


def test_sem_commit_nada_e_gravado(fabrica, engine):
    with fabrica() as uow:
        uow.politica_fila.definir(PoliticaFila(), T0)
    assert consultar(engine, "SELECT count(*) FROM politica_fila") == [(0,)]
