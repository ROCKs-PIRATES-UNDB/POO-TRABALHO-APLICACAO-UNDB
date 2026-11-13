"""Fila de atendimento: política de pontuação e ordenação (RF06)."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app.domain.erros import ErroDeValidacao
from app.domain.fila import (
    BONUS_POR_MINUTO_PADRAO,
    FATOR_ESPERA,
    PESOS_PADRAO,
    FilaAtendimento,
    PoliticaFila,
)
from app.domain.tipos import CaracteristicaCarga as C
from app.domain.tipos import EstadoCaminhao as E
from tests.unit.domain.fabrica import T0


def _agora(minutos):
    return T0 + timedelta(minutes=minutos)


class TestPolitica:
    def test_pesos_padrao(self):
        assert dict(PESOS_PADRAO) == {
            C.PRIORITARIA: 100,
            C.PERIGOSA: 50,
            C.REFRIGERADA: 30,
            C.FRAGIL: 20,
            C.COMUM: 0,
        }
        assert BONUS_POR_MINUTO_PADRAO == 0.5

    @pytest.mark.parametrize(
        ("caracteristicas", "esperado"),
        [
            ({C.COMUM}, 0),
            ({C.FRAGIL}, 20),
            ({C.PRIORITARIA}, 100),
            ({C.PERIGOSA, C.REFRIGERADA}, 80),
            ({C.PRIORITARIA, C.PERIGOSA, C.REFRIGERADA, C.FRAGIL}, 200),
        ],
    )
    def test_soma_dos_pesos_sem_espera(self, caracteristicas, esperado):
        assert PoliticaFila().pontuacao(caracteristicas, T0, T0) == esperado

    def test_espera_vale_meio_ponto_por_minuto(self):
        assert PoliticaFila().pontuacao({C.COMUM}, T0, _agora(60)) == 30

    def test_prioridade_mais_espera(self):
        assert PoliticaFila().pontuacao({C.FRAGIL}, T0, _agora(10)) == 25

    def test_espera_nunca_e_negativa(self):
        """Relógio atrasado (agora < chegada) não gera pontuação negativa."""
        assert PoliticaFila().pontuacao({C.COMUM}, _agora(10), T0) == 0
        assert PoliticaFila.espera_em_minutos(_agora(10), T0) == 0

    def test_minutos_fracionados_contam(self):
        assert PoliticaFila().pontuacao({C.COMUM}, T0, _agora(1.5)) == pytest.approx(0.75)

    @pytest.mark.parametrize("bonus", [0, -1, -0.1])
    def test_bonus_deve_ser_positivo(self, bonus):
        with pytest.raises(ErroDeValidacao, match="positivo"):
            PoliticaFila(bonus_por_minuto=bonus)

    def test_politica_personalizada(self):
        politica = PoliticaFila(pesos={C.FRAGIL: 5}, bonus_por_minuto=2)
        assert politica.pontuacao({C.FRAGIL, C.PERIGOSA}, T0, _agora(3)) == 11  # perigosa sem peso

    def test_a_politica_nao_pode_ser_alterada_por_fora(self):
        politica = PoliticaFila()
        with pytest.raises(TypeError):
            politica.pesos[C.COMUM] = 99  # type: ignore[index]

    def test_fatores_explicam_a_pontuacao(self):
        fatores = PoliticaFila().fatores({C.PERIGOSA, C.FRAGIL}, T0, _agora(20))
        assert {f.origem: f.pontos for f in fatores} == {
            "frágil": 20,
            "perigosa": 50,
            FATOR_ESPERA: 10,
        }
        assert sum(f.pontos for f in fatores) == PoliticaFila().pontuacao(
            {C.PERIGOSA, C.FRAGIL}, T0, _agora(20)
        )

    def test_data_sem_fuso_e_recusada(self):
        with pytest.raises(ErroDeValidacao, match="fuso"):
            PoliticaFila().pontuacao({C.COMUM}, datetime(2026, 1, 5, 8, 0), T0)


class TestOrdenacao:
    def test_maior_pontuacao_primeiro(self, t):
        comum = t.chegar()
        urgente = t.chegar(C.PRIORITARIA)
        fragil = t.chegar(C.FRAGIL)
        itens = t.servico.ordenar_fila([comum, urgente, fragil], T0)
        assert [i.operacao for i in itens] == [urgente, fragil, comum]
        assert [i.posicao for i in itens] == [1, 2, 3]

    def test_a_espera_pode_ultrapassar_a_prioridade(self, t):
        antigo = t.chegar(minutos=0)
        novo_prioritario = t.chegar(C.PRIORITARIA, minutos=300)
        itens = t.servico.ordenar_fila([novo_prioritario, antigo], _agora(300))
        # antigo: 150 pontos de espera; prioritário recém-chegado: 100
        assert [i.operacao for i in itens] == [antigo, novo_prioritario]

    def test_empate_vai_para_a_chegada_mais_antiga(self, t):
        primeiro = t.chegar(C.FRAGIL, minutos=0)
        segundo = t.chegar(C.FRAGIL, minutos=0)  # mesma chegada: desempata pelo id
        itens = t.servico.ordenar_fila([segundo, primeiro], _agora(0))
        assert [i.operacao for i in itens] == [primeiro, segundo]

    def test_empate_de_pontos_com_chegadas_diferentes(self):
        """Pontuação igual por caminhos diferentes: vence a chegada mais antiga."""
        from tests.unit.domain.fabrica import montar_terminal

        t = montar_terminal()
        antigo = t.chegar(minutos=0)  # 0 + 40 min * 0.5 = 20
        novo = t.chegar(C.FRAGIL, minutos=40)  # 20 + 0
        itens = t.servico.ordenar_fila([novo, antigo], _agora(40))
        assert itens[0].pontuacao == itens[1].pontuacao == 20
        assert [i.operacao for i in itens] == [antigo, novo]

    def test_resultado_independe_da_ordem_de_entrada(self, t):
        ops = [t.chegar(C.FRAGIL, minutos=m) for m in (0, 3, 3, 7)] + [t.chegar(C.PERIGOSA)]
        a = [i.operacao.id for i in t.servico.ordenar_fila(ops, _agora(20))]
        b = [i.operacao.id for i in t.servico.ordenar_fila(reversed(ops), _agora(20))]
        assert a == b

    def test_so_entram_as_etapas_da_fila(self, t):
        na_fila = [
            t.chegar(),  # AGUARDANDO_ENTRADA
            t.levar_a(t.chegar(), E.NO_PATIO),
        ]
        fora = [
            t.chegar(documentacao_regular=False),  # triagem
            t.chegar(exige_inspecao=True),  # inspeção
            t.levar_a(t.chegar(), E.EM_OPERACAO),
            t.levar_a(t.chegar(), E.AGUARDANDO_LIBERACAO),
            t.levar_a(t.chegar(), E.FINALIZADO),
        ]
        itens = t.servico.ordenar_fila([*fora, *na_fila], _agora(1))
        assert {i.operacao.id for i in itens} == {o.id for o in na_fila}

    def test_aguardando_recurso_tambem_entra(self, t):
        for doca in t.recursos.docas:
            doca.alterar_manutencao(True)
        operacao = t.levar_a(t.chegar(), E.NO_PATIO)
        t.servico.iniciar_operacao(operacao, t.operador, t.ctx(2))
        assert operacao.estado is E.AGUARDANDO_RECURSO
        assert [i.operacao for i in t.servico.ordenar_fila([operacao], _agora(5))] == [operacao]

    def test_item_traz_espera_pontuacao_e_fatores(self, t):
        operacao = t.chegar(C.REFRIGERADA, minutos=0)
        (item,) = t.servico.ordenar_fila([operacao], _agora(30))
        assert item.espera_minutos == 30 and item.pontuacao == 45
        assert {f.origem for f in item.fatores} == {"refrigerada", FATOR_ESPERA}

    def test_fila_vazia(self, t):
        assert t.servico.ordenar_fila([], T0) == []

    def test_politica_trocada_muda_a_ordem_sem_mudar_a_fila(self, t):
        comum, fragil = t.chegar(minutos=0), t.chegar(C.FRAGIL, minutos=0)
        so_espera = FilaAtendimento(PoliticaFila(pesos={}))
        assert [i.posicao for i in so_espera.ordenar([comum, fragil], T0)] == [1, 2]
        assert so_espera.ordenar([comum, fragil], T0)[0].operacao is comum  # empate pelo id
