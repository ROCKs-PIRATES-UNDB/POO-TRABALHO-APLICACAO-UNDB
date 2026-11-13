"""Interromper, retomar e preservar as interrupções (D2)."""

from __future__ import annotations

import pytest

from app.domain.servico import RecursoAfetado
from app.domain.tipos import CaracteristicaCarga as C
from app.domain.tipos import (
    DesfechoInterrupcao,
    ImpactoOcorrencia,
    SeveridadeOcorrencia,
    TipoOcorrencia,
    TipoRecurso,
)
from app.domain.tipos import EstadoCaminhao as E
from app.domain.tipos import (
    EstadoRecurso as R,
)
from tests.unit.domain.fabrica import uid


def _em_operacao(t, *caracteristicas, minutos=10):
    operacao = t.levar_a(t.chegar(*caracteristicas), E.NO_PATIO)
    t.servico.iniciar_operacao(operacao, t.operador, t.ctx(minutos))
    assert operacao.estado is E.EM_OPERACAO
    return operacao


class TestInterromperEmOperacao:
    def test_libera_doca_e_equipamento_mas_mantem_a_vaga(self, t):
        operacao = _em_operacao(t)
        t.servico.interromper(operacao, "Chuva forte", t.operador, t.ctx(25))
        assert operacao.estado is E.AGUARDANDO_RECURSO
        assert t.recursos.doca_da(operacao.id) is None
        assert t.recursos.equipamento_da(operacao.id) is None
        assert t.recursos.vaga_da(operacao.id) is t.vaga_comum
        assert t.doca_comum.estado is R.LIVRE and t.equip_geral.estado is R.DISPONIVEL

    def test_abre_ocorrencia_de_atraso_com_padroes(self, t):
        operacao = _em_operacao(t)
        ocorrencia = t.servico.interromper(operacao, " Chuva forte ", t.operador, t.ctx(25))
        assert ocorrencia.tipo is TipoOcorrencia.ATRASO and ocorrencia.descricao == "Chuva forte"
        assert ocorrencia.severidade is SeveridadeOcorrencia.MEDIA
        assert ocorrencia.impacto is ImpactoOcorrencia.OPERACAO
        assert operacao.ocorrencias == (ocorrencia,)

    def test_historico_termina_com_ocorrencia_e_mudanca_de_estado(self, t):
        operacao = _em_operacao(t)
        t.servico.interromper(operacao, "Chuva", t.operador, t.ctx(25))
        assert t.eventos(operacao)[-2:] == ["OCORRENCIA", "MUDANCA_ESTADO"]

    def test_registra_a_interrupcao_com_doca_instante_e_minutos(self, t):
        operacao = _em_operacao(t, minutos=10)
        ocorrencia = t.servico.interromper(operacao, "Chuva", t.operador, t.ctx(25))
        (interrupcao,) = operacao.interrupcoes
        assert interrupcao.ocorrencia_id == ocorrencia.id
        assert interrupcao.doca_id == t.doca_comum.id
        assert interrupcao.interrompida_em == t.ctx(25).instante
        assert interrupcao.minutos_operados == 15 and interrupcao.aberta
        assert operacao.interrupcao_atual is interrupcao

    def test_severidade_impacto_e_recurso_informados(self, t):
        operacao = _em_operacao(t)
        ocorrencia = t.servico.interromper(
            operacao,
            "Vazamento",
            t.supervisor,
            t.ctx(20),
            severidade=SeveridadeOcorrencia.ALTA,
            impacto=ImpactoOcorrencia.AMBIENTAL,
            recurso=RecursoAfetado(TipoRecurso.AREA, t.area_comum.id),
        )
        assert ocorrencia.severidade is SeveridadeOcorrencia.ALTA
        assert ocorrencia.impacto is ImpactoOcorrencia.AMBIENTAL
        assert (ocorrencia.recurso_tipo, ocorrencia.recurso_id) == (
            TipoRecurso.AREA,
            t.area_comum.id,
        )


class TestEquipamentoQuebrado:
    def test_vai_para_manutencao_e_vira_o_recurso_da_ocorrencia(self, t):
        operacao = _em_operacao(t)
        ocorrencia = t.servico.interromper(
            operacao, "Pneu estourou", t.operador, t.ctx(20), equipamento_quebrado=True
        )
        assert ocorrencia.tipo is TipoOcorrencia.EQUIPAMENTO_QUEBRADO
        assert (ocorrencia.recurso_tipo, ocorrencia.recurso_id) == (
            TipoRecurso.EQUIPAMENTO,
            t.equip_geral.id,
        )
        assert t.equip_geral.estado is R.EM_MANUTENCAO and t.equip_geral.operacao_id is None
        assert t.doca_comum.estado is R.LIVRE

    def test_o_equipamento_quebrado_prevalece_sobre_o_recurso_informado(self, t):
        operacao = _em_operacao(t)
        ocorrencia = t.servico.interromper(
            operacao,
            "Quebrou",
            t.operador,
            t.ctx(20),
            equipamento_quebrado=True,
            recurso=RecursoAfetado(TipoRecurso.DOCA, t.doca_comum.id),
        )
        assert ocorrencia.recurso_id == t.equip_geral.id

    def test_na_retomada_o_equipamento_quebrado_nao_e_usado(self, t):
        operacao = _em_operacao(t)
        t.servico.interromper(operacao, "Quebrou", t.operador, t.ctx(20), equipamento_quebrado=True)
        t.servico.iniciar_operacao(operacao, t.operador, t.ctx(30))
        assert t.recursos.equipamento_da(operacao.id) is t.equip_fragil

    def test_sem_equipamento_alocado_nada_vai_para_manutencao(self, t):
        """Lacuna mantida como no Front: no pátio não há equipamento da operação."""
        operacao = t.levar_a(t.chegar(), E.NO_PATIO)
        ocorrencia = t.servico.interromper(
            operacao, "Quebrou", t.operador, t.ctx(5), equipamento_quebrado=True
        )
        assert ocorrencia.recurso_id is None
        assert all(e.estado is R.DISPONIVEL for e in t.recursos.equipamentos)


class TestInterromperForaDeOperacao:
    @pytest.mark.parametrize("estado", [E.NO_PATIO, E.AGUARDANDO_RECURSO])
    def test_no_patio_so_registra_a_ocorrencia(self, t, estado):
        operacao = t.levar_a(t.chegar(), E.NO_PATIO)
        if estado is E.AGUARDANDO_RECURSO:
            for doca in t.recursos.docas:
                doca.alterar_manutencao(True)
            t.servico.iniciar_operacao(operacao, t.operador, t.ctx(2))
        antes = len(operacao.historico)
        t.servico.interromper(operacao, "Fila de balança", t.operador, t.ctx(5))
        assert operacao.estado is estado and operacao.interrupcoes == ()
        assert [e.tipo.value for e in operacao.historico[antes:]] == ["OCORRENCIA"]
        assert t.recursos.vaga_da(operacao.id) is t.vaga_comum

    @pytest.mark.parametrize(
        "estado",
        [E.AGUARDANDO_ENTRADA, E.AGUARDANDO_LIBERACAO, E.FINALIZADO, E.AGUARDANDO_DOCUMENTACAO],
    )
    def test_demais_etapas_sao_recusadas(self, t, estado):
        operacao = t.chegar(documentacao_regular=estado is not E.AGUARDANDO_DOCUMENTACAO)
        t.levar_a(operacao, estado)
        erro = t.exigir_recusa_sem_efeito(
            lambda: t.servico.interromper(operacao, "Qualquer", t.operador, t.ctx(50))
        )
        assert erro.mensagem == "Só é possível interromper uma operação no pátio ou em andamento."


class TestValidacoesDaInterrupcao:
    @pytest.mark.parametrize("descricao", ["", "   ", None])
    def test_descricao_obrigatoria(self, t, descricao):
        operacao = _em_operacao(t)
        erro = t.exigir_recusa_sem_efeito(
            lambda: t.servico.interromper(operacao, descricao, t.operador, t.ctx(20))
        )
        assert erro.mensagem == "Informe a descrição da interrupção."

    def test_recurso_inexistente(self, t):
        operacao = _em_operacao(t)
        erro = t.exigir_recusa_sem_efeito(
            lambda: t.servico.interromper(
                operacao,
                "Queda",
                t.operador,
                t.ctx(20),
                recurso=RecursoAfetado(TipoRecurso.DOCA, uid(777)),
            )
        )
        assert erro.mensagem == "Recurso não encontrado."

    def test_ordem_das_validacoes_descricao_recurso_etapa(self, t):
        operacao = t.chegar()  # etapa inválida
        inexistente = RecursoAfetado(TipoRecurso.DOCA, uid(777))
        e1 = t.exigir_recusa_sem_efeito(
            lambda: t.servico.interromper(operacao, "", t.operador, t.ctx(1), recurso=inexistente)
        )
        e2 = t.exigir_recusa_sem_efeito(
            lambda: t.servico.interromper(operacao, "x", t.operador, t.ctx(1), recurso=inexistente)
        )
        e3 = t.exigir_recusa_sem_efeito(
            lambda: t.servico.interromper(operacao, "x", t.operador, t.ctx(1))
        )
        assert [e1.mensagem, e2.mensagem, e3.mensagem] == [
            "Informe a descrição da interrupção.",
            "Recurso não encontrado.",
            "Só é possível interromper uma operação no pátio ou em andamento.",
        ]


class TestRetomada:
    def test_retomar_passa_de_novo_pela_alocacao(self, t):
        operacao = _em_operacao(t)
        t.servico.interromper(operacao, "Chuva", t.operador, t.ctx(25))
        resultado = t.servico.iniciar_operacao(operacao, t.operador, t.ctx(40))
        assert resultado.iniciada and resultado.retomada
        assert operacao.estado is E.EM_OPERACAO
        assert t.eventos(operacao)[-3:] == [
            "ALOCACAO_RECURSO",
            "MUDANCA_ESTADO",
            "OPERACAO_INICIADA",
        ]
        assert operacao.historico[-1].descricao == "Operação retomada."

    def test_iniciada_em_e_preservado_na_retomada(self, t):
        operacao = _em_operacao(t, minutos=10)
        t.servico.interromper(operacao, "Chuva", t.operador, t.ctx(25))
        t.servico.iniciar_operacao(operacao, t.operador, t.ctx(40))
        assert operacao.iniciada_em == t.ctx(10).instante

    def test_a_interrupcao_e_preservada_e_encerrada_como_retomada(self, t):
        operacao = _em_operacao(t, minutos=10)
        t.servico.interromper(operacao, "Chuva", t.operador, t.ctx(25))
        t.servico.iniciar_operacao(operacao, t.operador, t.ctx(40))
        (interrupcao,) = operacao.interrupcoes
        assert not interrupcao.aberta and operacao.interrupcao_atual is None
        assert interrupcao.desfecho is DesfechoInterrupcao.RETOMADA
        assert interrupcao.encerrada_em == t.ctx(40).instante
        assert (interrupcao.minutos_operados, interrupcao.doca_id) == (15, t.doca_comum.id)

    def test_varias_interrupcoes_ficam_todas_registradas(self, t):
        operacao = _em_operacao(t, minutos=0)
        t.servico.interromper(operacao, "Primeira", t.operador, t.ctx(10))
        t.servico.iniciar_operacao(operacao, t.operador, t.ctx(20))
        t.servico.interromper(operacao, "Segunda", t.operador, t.ctx(35))
        assert [i.minutos_operados for i in operacao.interrupcoes] == [10, 25]
        assert [i.aberta for i in operacao.interrupcoes] == [False, True]
        assert len(operacao.ocorrencias) == 2

    def test_minutos_operados_descontam_as_paradas(self, t):
        operacao = _em_operacao(t, minutos=0)
        t.servico.interromper(operacao, "Parada", t.operador, t.ctx(10))
        t.servico.iniciar_operacao(operacao, t.operador, t.ctx(50))  # 40 min parado
        assert operacao.minutos_operados(t.ctx(60).instante) == 20
        t.servico.finalizar_operacao(operacao, t.operador, t.ctx(60))
        assert operacao.minutos_operados(t.ctx(500).instante) == 20  # parou de contar

    def test_minutos_sao_arredondados_meio_para_cima(self, t):
        operacao = _em_operacao(t, minutos=0)
        assert operacao.minutos_operados(t.ctx(10.5).instante) == 11
        assert operacao.minutos_operados(t.ctx(10.49).instante) == 10

    def test_retomada_sem_recurso_fica_aguardando_e_mantem_a_interrupcao_aberta(self, t):
        operacao = _em_operacao(t)
        t.servico.interromper(operacao, "Chuva", t.operador, t.ctx(25))
        for equipamento in t.recursos.equipamentos:
            equipamento.alterar_manutencao(True)
        antes = len(operacao.historico)
        resultado = t.servico.iniciar_operacao(operacao, t.operador, t.ctx(30))
        assert not resultado.iniciada and operacao.estado is E.AGUARDANDO_RECURSO
        assert operacao.interrupcao_atual is not None and len(operacao.historico) == antes
        assert t.recursos.vaga_da(operacao.id) is t.vaga_comum

    def test_recurso_tomado_por_outra_operacao_durante_a_parada(self, t):
        """Disputa: enquanto A está parada, B pega os dois equipamentos; A não retoma."""
        a = _em_operacao(t)
        t.servico.interromper(a, "Chuva", t.operador, t.ctx(15))
        b = t.levar_a(t.chegar(), E.NO_PATIO)
        t.servico.iniciar_operacao(b, t.operador, t.ctx(16))
        c = t.levar_a(t.chegar(), E.NO_PATIO)
        t.servico.iniciar_operacao(c, t.operador, t.ctx(17))
        resultado = t.servico.iniciar_operacao(a, t.operador, t.ctx(20))
        assert not resultado.iniciada and resultado.selecao.faltando == ("equipamento",)
        assert a.estado is E.AGUARDANDO_RECURSO and a.interrupcao_atual is not None
        # quando B termina, A consegue retomar
        t.servico.finalizar_operacao(b, t.operador, t.ctx(30))
        assert t.servico.iniciar_operacao(a, t.operador, t.ctx(31)).retomada

    def test_retomada_pode_usar_outra_doca(self, t):
        operacao = _em_operacao(t)
        t.servico.interromper(operacao, "Chuva", t.operador, t.ctx(25))
        t.doca_comum.alterar_manutencao(True)
        t.servico.iniciar_operacao(operacao, t.operador, t.ctx(30))
        assert t.recursos.doca_da(operacao.id) is t.doca_fria
        (interrupcao,) = operacao.interrupcoes
        assert interrupcao.doca_id == t.doca_comum.id  # a doca da época fica registrada

    def test_retomada_com_carga_frigorifica_nao_perde_a_vaga_fria(self, t):
        operacao = _em_operacao(t, C.REFRIGERADA)
        vaga = t.recursos.vaga_da(operacao.id)
        t.servico.interromper(operacao, "Chuva", t.operador, t.ctx(25))
        t.servico.iniciar_operacao(operacao, t.operador, t.ctx(30))
        assert t.recursos.vaga_da(operacao.id) is vaga
