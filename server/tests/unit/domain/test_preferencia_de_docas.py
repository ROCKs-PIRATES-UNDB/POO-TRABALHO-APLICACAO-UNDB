"""Preferência de docas: a ORDEM entre as docas que servem, sem mexer na compatibilidade.

Decisão de negócio (01/12/2026): (1) só docas livres e compatíveis; (2) área sem característica
especial antes das especiais; (3) dentro do nível de área, doca do tipo da operação antes da doca
sem tipo; (4) as demais compatíveis como alternativa. A regra é uma só
(``docas_em_ordem_de_preferencia``) e a prévia e o início a usam, então escolhem a mesma doca.
Compatibilidade (``test_iniciar_alocacao.py``) decide se a doca SERVE; aqui, o que vem primeiro.
"""

from __future__ import annotations

from itertools import permutations

import pytest

from app.domain.compatibilidade import docas_em_ordem_de_preferencia
from app.domain.recursos import Area, Doca
from app.domain.tipos import CaracteristicaCarga as C
from app.domain.tipos import EstadoCaminhao as E
from app.domain.tipos import TipoOperacao
from tests.unit.domain.fabrica import CARGA, DESCARGA, corromper, uid


def _codigos(docas) -> list[str]:
    return [d.codigo for d in docas]


def _areas():
    return (
        Area(uid(1), "Pátio"),
        Area(uid(2), "Fria", refrigerada=True),
        Area(uid(3), "Perigosos", autorizada_carga_perigosa=True),
        Area(uid(4), "Fria e perigosos", refrigerada=True, autorizada_carga_perigosa=True),
    )


class TestOrdemDeUmaLista:
    def _docas(self) -> list[Doca]:
        comum, fria, perigosa, as_duas = _areas()
        return [
            Doca(uid(11), "D-01", as_duas, tipo=DESCARGA),
            Doca(uid(12), "D-02", fria, tipo=DESCARGA),
            Doca(uid(13), "D-03", perigosa),
            Doca(uid(14), "D-04", comum),  # sem tipo, convencional
            Doca(uid(15), "D-05", comum, tipo=DESCARGA),  # do tipo, convencional
            Doca(uid(16), "D-06", comum, tipo=CARGA),  # tipo contrário
            Doca(uid(17), "D-00", comum),  # sem tipo, convencional, menor código
        ]

    def test_area_primeiro_depois_tipo_da_operacao_depois_sem_tipo_e_por_fim_o_codigo(self):
        ordenadas = docas_em_ordem_de_preferencia(self._docas(), DESCARGA)
        # convencional: do tipo (D-05), sem tipo (D-00, D-04), tipo contrário por último (D-06);
        # depois uma característica especial (D-02 do tipo, D-03 sem tipo); depois as duas (D-01)
        assert _codigos(ordenadas) == ["D-05", "D-00", "D-04", "D-06", "D-02", "D-03", "D-01"]

    def test_para_carregamento_o_tipo_preferido_muda(self):
        ordenadas = docas_em_ordem_de_preferencia(self._docas(), CARGA)
        assert _codigos(ordenadas)[:4] == ["D-06", "D-00", "D-04", "D-05"]

    def test_a_area_pesa_mais_que_o_tipo(self):
        comum, fria, *_ = _areas()
        sem_tipo_convencional = Doca(uid(21), "D-09", comum)
        do_tipo_especial = Doca(uid(22), "D-01", fria, tipo=DESCARGA)
        ordenadas = docas_em_ordem_de_preferencia(
            [do_tipo_especial, sem_tipo_convencional], DESCARGA
        )
        assert ordenadas == [sem_tipo_convencional, do_tipo_especial]

    def test_a_ordem_nao_depende_da_ordem_em_que_as_docas_chegam(self):
        docas = self._docas()[:5]
        esperada = _codigos(docas_em_ordem_de_preferencia(docas, DESCARGA))
        for permutacao in permutations(docas):
            assert _codigos(docas_em_ordem_de_preferencia(permutacao, DESCARGA)) == esperada

    def test_empate_total_desempata_pelo_id(self):
        comum = _areas()[0]
        a, b = Doca(uid(30), "D-01", comum), Doca(uid(20), "D-01", comum)
        assert docas_em_ordem_de_preferencia([a, b], DESCARGA) == [b, a]

    def test_nao_remove_nenhuma_doca_nem_olha_o_estado_ou_a_interdicao(self):
        docas = self._docas()
        docas[3].ocupar(uid(900))
        corromper(docas[1].area, interditada=True)
        ordenadas = docas_em_ordem_de_preferencia(docas, DESCARGA)
        assert sorted(_codigos(ordenadas)) == sorted(_codigos(docas))
        assert len(ordenadas) == len(docas)


class _Docas:
    """Substitui as docas do terminal de teste por um conjunto controlado."""

    def __init__(self, t, *docas: Doca) -> None:
        t.recursos.docas[:] = list(docas)


def _doca_da_previa(t, *caracteristicas: C, tipo: TipoOperacao = DESCARGA):
    return t.servico.previa_alocacao(t.chegar(*caracteristicas, tipo=tipo)).doca


class TestSelecaoAutomatica:
    def test_prefere_doca_do_tipo_a_doca_sem_tipo_na_mesma_area_mesmo_com_codigo_maior(self, t):
        comum = t.area_comum
        sem_tipo = Doca(uid(21), "D-01", comum)
        do_tipo = Doca(uid(22), "D-02", comum, tipo=DESCARGA)
        _Docas(t, sem_tipo, do_tipo)
        assert _doca_da_previa(t) is do_tipo

    def test_doca_sem_tipo_continua_elegivel_quando_nao_ha_do_tipo(self, t):
        sem_tipo = Doca(uid(21), "D-01", t.area_comum)
        _Docas(t, sem_tipo)
        assert _doca_da_previa(t) is sem_tipo

    def test_do_tipo_ocupada_cai_para_a_sem_tipo(self, t):
        sem_tipo = Doca(uid(21), "D-01", t.area_comum)
        do_tipo = Doca(uid(22), "D-02", t.area_comum, tipo=DESCARGA)
        _Docas(t, sem_tipo, do_tipo)
        do_tipo.ocupar(uid(900))
        assert _doca_da_previa(t) is sem_tipo

    def test_tipo_contrario_nunca_serve_nem_como_alternativa(self, t):
        contraria = Doca(uid(21), "D-01", t.area_comum, tipo=CARGA)
        _Docas(t, contraria)
        previa = t.servico.previa_alocacao(t.chegar(tipo=DESCARGA))
        assert previa.doca is None
        assert "doca" in previa.faltando

    def test_convencional_sem_tipo_vence_especial_do_tipo(self, t):
        convencional = Doca(uid(22), "D-09", t.area_comum)
        especial = Doca(uid(21), "D-01", t.area_fria, tipo=DESCARGA)
        _Docas(t, especial, convencional)
        assert _doca_da_previa(t) is convencional

    def test_sem_convencional_livre_a_especial_compativel_continua_disponivel(self, t):
        convencional = Doca(uid(22), "D-09", t.area_comum)
        sem_tipo = Doca(uid(23), "D-02", t.area_perigosa)
        do_tipo = Doca(uid(21), "D-03", t.area_fria, tipo=DESCARGA)
        _Docas(t, convencional, sem_tipo, do_tipo)
        convencional.ocupar(uid(900))
        # as duas são especiais (1 característica): a do tipo vem antes da sem tipo
        assert _doca_da_previa(t) is do_tipo
        do_tipo.ocupar(uid(901))
        assert _doca_da_previa(t) is sem_tipo

    def test_carga_perigosa_so_usa_doca_de_area_autorizada(self, t):
        convencional = Doca(uid(21), "D-01", t.area_comum, tipo=DESCARGA)
        perigosa = Doca(uid(22), "D-02", t.area_perigosa)
        _Docas(t, convencional, perigosa)
        assert _doca_da_previa(t, C.PERIGOSA) is perigosa
        perigosa.ocupar(uid(900))
        assert _doca_da_previa(t, C.PERIGOSA) is None  # sem fallback para área não autorizada

    def test_carga_refrigerada_so_usa_doca_de_area_refrigerada_e_prefere_a_do_tipo(self, t):
        convencional = Doca(uid(21), "D-01", t.area_comum, tipo=DESCARGA)
        fria_sem_tipo = Doca(uid(22), "D-02", t.area_fria)
        fria_do_tipo = Doca(uid(23), "D-03", t.area_fria, tipo=DESCARGA)
        _Docas(t, convencional, fria_sem_tipo, fria_do_tipo)
        assert _doca_da_previa(t, C.REFRIGERADA) is fria_do_tipo
        fria_do_tipo.ocupar(uid(900))
        assert _doca_da_previa(t, C.REFRIGERADA) is fria_sem_tipo
        fria_sem_tipo.ocupar(uid(901))
        assert _doca_da_previa(t, C.REFRIGERADA) is None

    def test_doca_em_area_interditada_ou_em_manutencao_nao_e_escolhida_mesmo_sendo_a_preferida(
        self, t
    ):
        preferida = Doca(uid(21), "D-01", t.area_comum, tipo=DESCARGA)
        outra = Doca(uid(22), "D-02", t.area_comum)
        _Docas(t, preferida, outra)
        preferida.alterar_manutencao(True)
        assert _doca_da_previa(t) is outra
        preferida.alterar_manutencao(False)
        assert _doca_da_previa(t) is preferida
        corromper(t.area_comum, interditada=True)
        assert _doca_da_previa(t) is None

    def test_carregamento_prefere_a_doca_de_carregamento(self, t):
        descarga = Doca(uid(21), "D-01", t.area_comum, tipo=DESCARGA)
        carga = Doca(uid(22), "D-02", t.area_comum, tipo=CARGA)
        sem_tipo = Doca(uid(23), "D-03", t.area_comum)
        _Docas(t, descarga, sem_tipo, carga)
        assert _doca_da_previa(t, tipo=CARGA) is carga
        assert _doca_da_previa(t, tipo=DESCARGA) is descarga


class TestPreviaEExecucao:
    @pytest.mark.parametrize("ocupar_a_do_tipo", [False, True])
    def test_iniciar_reserva_a_mesma_doca_que_a_previa_mostrou(self, t, ocupar_a_do_tipo):
        sem_tipo = Doca(uid(21), "D-00", t.area_comum)
        do_tipo = Doca(uid(22), "D-05", t.area_comum, tipo=DESCARGA)
        especial = Doca(uid(23), "D-01", t.area_fria, tipo=DESCARGA)
        _Docas(t, especial, sem_tipo, do_tipo)
        if ocupar_a_do_tipo:
            do_tipo.ocupar(uid(900))
        operacao = t.levar_a(t.chegar(), E.NO_PATIO)
        prevista = t.servico.previa_alocacao(operacao).doca
        assert prevista is (sem_tipo if ocupar_a_do_tipo else do_tipo)
        resultado = t.servico.iniciar_operacao(operacao, t.operador, t.ctx(5))
        assert resultado.iniciada
        assert t.recursos.doca_da(operacao.id) is prevista

    def test_sem_doca_nao_reserva_vaga_nem_equipamento(self, t):
        # a preferência não cria restrição: sem doca compatível, o início continua atômico
        _Docas(t, Doca(uid(21), "D-01", t.area_comum, tipo=CARGA))
        operacao = t.levar_a(t.chegar(), E.NO_PATIO)
        resultado = t.servico.iniciar_operacao(operacao, t.operador, t.ctx(5))
        assert not resultado.iniciada
        assert operacao.estado is E.AGUARDANDO_RECURSO
        assert t.recursos.doca_da(operacao.id) is None
        assert t.recursos.equipamento_da(operacao.id) is None
