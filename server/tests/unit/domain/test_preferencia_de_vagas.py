"""M8.2 · preferência de vagas: a ORDEM entre as vagas que servem, sem mexer na compatibilidade.

Compatibilidade (``test_entrada_patio.py``) decide se a carga pode ocupar a vaga; aqui se confere o
que vem primeiro. A regra é uma só (``vagas_em_ordem_de_preferencia``): menos características
especiais na área primeiro; empate pelo código e, por fim, pelo id. A lista de opções de entrada e
o alocador automático a usam, então os dois escolhem do mesmo jeito.
"""

from __future__ import annotations

from itertools import permutations

from app.domain.compatibilidade import (
    especificidade_da_area,
    vaga_adequada,
    vagas_em_ordem_de_preferencia,
)
from app.domain.recursos import Area, Vaga
from app.domain.tipos import CaracteristicaCarga as C
from app.domain.tipos import EstadoCaminhao as E
from app.domain.tipos import TipoRecurso
from tests.unit.domain.fabrica import corromper, uid


def _codigos(vagas) -> list[str]:
    return [v.codigo for v in vagas]


class TestOrdemDeUmaLista:
    def test_especificidade_conta_as_caracteristicas_especiais_da_area(self):
        assert especificidade_da_area(Area(uid(1), "Pátio")) == 0
        assert especificidade_da_area(Area(uid(2), "Fria", refrigerada=True)) == 1
        assert (
            especificidade_da_area(Area(uid(3), "Perigosos", autorizada_carga_perigosa=True)) == 1
        )
        assert (
            especificidade_da_area(
                Area(uid(4), "Fria e perigosos", refrigerada=True, autorizada_carga_perigosa=True)
            )
            == 2
        )

    def _vagas(self) -> list[Vaga]:
        comum = Area(uid(1), "Pátio")
        fria = Area(uid(2), "Fria", refrigerada=True)
        perigosa = Area(uid(3), "Perigosos", autorizada_carga_perigosa=True)
        as_duas = Area(uid(4), "Fria e perigosos", refrigerada=True, autorizada_carga_perigosa=True)
        return [
            Vaga(uid(11), "V-01", as_duas),
            Vaga(uid(12), "V-02", fria),
            Vaga(uid(13), "V-03", perigosa),
            Vaga(uid(14), "V-04", comum),
            Vaga(uid(15), "V-00", comum),
        ]

    def test_menos_caracteristicas_especiais_primeiro_e_depois_o_codigo(self):
        ordenadas = vagas_em_ordem_de_preferencia(self._vagas())
        assert _codigos(ordenadas) == ["V-00", "V-04", "V-02", "V-03", "V-01"]

    def test_a_ordem_nao_depende_da_ordem_em_que_as_vagas_chegam(self):
        esperada = _codigos(vagas_em_ordem_de_preferencia(self._vagas()))
        for permutacao in permutations(self._vagas()):
            assert _codigos(vagas_em_ordem_de_preferencia(permutacao)) == esperada

    def test_empate_de_area_e_de_codigo_desempata_pelo_id(self):
        comum = Area(uid(1), "Pátio")
        a, b = Vaga(uid(20), "V-01", comum), Vaga(uid(10), "V-01", comum)
        assert vagas_em_ordem_de_preferencia([a, b]) == [b, a]

    def test_nao_remove_nenhuma_vaga_nem_olha_o_estado(self):
        vagas = self._vagas()
        vagas[3].ocupar(uid(900))
        corromper(vagas[1].area, interditada=True)
        ordenadas = vagas_em_ordem_de_preferencia(vagas)
        assert sorted(_codigos(ordenadas)) == sorted(_codigos(vagas))
        assert len(ordenadas) == len(vagas)


class _Vagas:
    """As vagas do terminal de teste, fixadas ANTES de acrescentar outras na lista.

    ``t.vaga_comum`` e as demais são "posição 0, 1 e 2 da lista"; ao inserir ``V-00`` na frente
    elas mudariam de vaga, então os testes usam estas referências.
    """

    def __init__(self, t) -> None:
        self.comum, self.fria, self.perigosa = t.vaga_comum, t.vaga_fria, t.vaga_perigosa
        patio_b = Area(uid(60), "Pátio B")
        t.recursos.areas.append(patio_b)
        # V-00: câmara fria, 1ª da lista e de menor código. Com a escolha antiga ("primeira da
        # lista que serve"), uma carga comum cairia nela. V-04: convencional, no Pátio B.
        self.especial = Vaga(uid(51), "V-00", t.area_fria)
        self.convencional = Vaga(uid(52), "V-04", patio_b)
        t.recursos.vagas.insert(0, self.especial)
        t.recursos.vagas.append(self.convencional)


def _fria_e_perigosa(t) -> Area:
    area = Area(uid(61), "Fria e perigosos", refrigerada=True, autorizada_carga_perigosa=True)
    t.recursos.areas.append(area)
    return area


class TestSelecaoAutomatica:
    def test_carga_comum_prefere_vaga_convencional_mesmo_com_especial_antes_na_lista(self, t):
        v = _Vagas(t)
        assert t.servico.previa_alocacao(t.chegar()).vaga is v.comum

    def test_sem_convencional_livre_a_especial_compativel_continua_disponivel(self, t):
        v = _Vagas(t)
        v.comum.ocupar(uid(900))
        v.convencional.ocupar(uid(901))
        previa = t.servico.previa_alocacao(t.chegar())
        assert previa.vaga is v.especial  # 1ª especial pelo código; a operação não fica sem vaga
        operacao = t.chegar()
        t.servico.autorizar_entrada(operacao, v.especial.id, t.recepcao, t.ctx(1))
        assert operacao.estado is E.NO_PATIO

    def test_refrigerada_fica_na_area_refrigerada_e_prefere_a_menos_especial(self, t):
        v = _Vagas(t)
        outra = _fria_e_perigosa(t)
        t.recursos.vagas.insert(0, Vaga(uid(53), "A-00", outra))  # menor código de todas
        assert t.servico.previa_alocacao(t.chegar(C.REFRIGERADA)).vaga is v.especial
        assert v.especial.area.refrigerada and not v.especial.area.autorizada_carga_perigosa

    def test_refrigerada_e_perigosa_so_cabe_onde_ha_as_duas(self, t):
        _Vagas(t)
        vaga = Vaga(uid(53), "V-09", _fria_e_perigosa(t))
        t.recursos.vagas.append(vaga)
        assert t.servico.previa_alocacao(t.chegar(C.REFRIGERADA, C.PERIGOSA)).vaga is vaga

    def test_perigosa_continua_so_em_area_autorizada(self, t):
        v = _Vagas(t)
        assert t.servico.previa_alocacao(t.chegar(C.PERIGOSA)).vaga is v.perigosa
        v.perigosa.ocupar(uid(900))
        assert t.servico.previa_alocacao(t.chegar(C.PERIGOSA)).vaga is None  # sem fallback

    def test_refrigerada_sem_vaga_fria_livre_continua_sem_vaga(self, t):
        v = _Vagas(t)
        v.especial.ocupar(uid(900))
        v.fria.ocupar(uid(901))
        assert t.servico.previa_alocacao(t.chegar(C.REFRIGERADA)).vaga is None

    def test_indisponiveis_nao_entram_na_escolha_mesmo_sendo_as_preferidas(self, t):
        v = _Vagas(t)
        v.comum.ocupar(uid(900))  # convencional ocupada
        t.recursos.alterar_manutencao(TipoRecurso.VAGA, v.convencional.id, True)  # e em manutenção
        corromper(t.area_fria, interditada=True)  # câmara fria interditada: V-00 e V-02 saem
        assert t.servico.previa_alocacao(t.chegar()).vaga is v.perigosa

    def test_iniciar_troca_a_vaga_pela_mesma_preferencia_da_previa(self, t):
        v = _Vagas(t)
        operacao = t.levar_a(t.chegar(), E.NO_PATIO)
        assert t.recursos.vaga_da(operacao.id) is v.comum
        corromper(t.area_comum, interditada=True)  # a vaga do pátio deixou de servir
        previa = t.servico.previa_alocacao(operacao)
        t.servico.iniciar_operacao(operacao, t.operador, t.ctx(5))
        escolhida = t.recursos.vaga_da(operacao.id)
        assert escolhida is previa.vaga is v.convencional  # Pátio B, e não a V-00 refrigerada


class TestPreferenciaNaoViraRestricao:
    def test_carga_comum_continua_podendo_entrar_na_area_de_perigosos(self, t):
        operacao = t.chegar()
        t.servico.autorizar_entrada(operacao, t.vaga_perigosa.id, t.recepcao, t.ctx(1))
        assert operacao.estado is E.NO_PATIO

    def test_carga_comum_continua_podendo_entrar_na_camara_fria_havendo_convencional(self, t):
        v = _Vagas(t)
        operacao = t.chegar()
        t.servico.autorizar_entrada(operacao, v.especial.id, t.recepcao, t.ctx(1))
        assert operacao.estado is E.NO_PATIO

    def test_a_preferencia_nao_muda_o_que_serve(self, t):
        _Vagas(t)
        for carga in ((C.COMUM,), (C.REFRIGERADA,), (C.PERIGOSA,), (C.FRAGIL, C.PRIORITARIA)):
            operacao = t.chegar(*carga)
            servem = {v.id for v in t.recursos.vagas if vaga_adequada(v, operacao.carga)}
            ordenadas = vagas_em_ordem_de_preferencia(t.recursos.vagas)
            assert {v.id for v in ordenadas if vaga_adequada(v, operacao.carga)} == servem
