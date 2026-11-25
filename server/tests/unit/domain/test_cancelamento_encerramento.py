"""Cancelar, finalizar e liberar o caminhão."""

from __future__ import annotations

import pytest

from app.domain.tipos import DesfechoInterrupcao, TipoEvento, TipoOcorrencia
from app.domain.tipos import EstadoCaminhao as E
from app.domain.tipos import EstadoRecurso as R


def _chegar_em(t, estado):
    operacao = t.chegar(
        documentacao_regular=estado is not E.AGUARDANDO_DOCUMENTACAO,
        exige_inspecao=estado is E.AGUARDANDO_INSPECAO,
    )
    if estado is E.AGUARDANDO_RECURSO:
        for doca in t.recursos.docas:
            doca.alterar_manutencao(True)
        t.levar_a(operacao, E.NO_PATIO)
        t.servico.iniciar_operacao(operacao, t.operador, t.ctx(2))
        for doca in t.recursos.docas:
            doca.alterar_manutencao(False)
        return operacao
    return t.levar_a(operacao, estado)


class TestCancelar:
    @pytest.mark.parametrize(
        "estado",
        [
            E.AGUARDANDO_DOCUMENTACAO,
            E.AGUARDANDO_INSPECAO,
            E.AGUARDANDO_ENTRADA,
            E.NO_PATIO,
            E.AGUARDANDO_RECURSO,
        ],
    )
    def test_cancela_em_cada_etapa_permitida(self, t, estado):
        operacao = _chegar_em(t, estado)
        ocorrencia = t.servico.cancelar(operacao, " Desistência ", t.supervisor, t.ctx(30))
        assert operacao.estado is E.AGUARDANDO_LIBERACAO and operacao.cancelada
        assert operacao.motivo_cancelamento == "Desistência"
        assert (
            ocorrencia.tipo is TipoOcorrencia.CANCELAMENTO and ocorrencia.descricao == "Desistência"
        )
        assert operacao.finalizada_em is None
        assert t.eventos(operacao)[-2:] == ["OCORRENCIA", "MUDANCA_ESTADO"]
        assert all(
            r.operacao_id != operacao.id
            for r in (*t.recursos.vagas, *t.recursos.docas, *t.recursos.equipamentos)
        )

    def test_cancelar_no_patio_libera_a_vaga(self, t):
        operacao = _chegar_em(t, E.NO_PATIO)
        t.servico.cancelar(operacao, "Desistência", t.supervisor, t.ctx(30))
        assert t.vaga_comum.estado is R.LIVRE and t.recursos.vaga_da(operacao.id) is None

    def test_cancelar_em_operacao_e_recusado(self, t):
        operacao = _chegar_em(t, E.EM_OPERACAO)
        erro = t.exigir_recusa_sem_efeito(
            lambda: t.servico.cancelar(operacao, "Desistência", t.supervisor, t.ctx(30))
        )
        assert erro.mensagem == "Operação em andamento: interrompa antes de cancelar."

    def test_interromper_e_depois_cancelar_libera_tudo_e_fecha_a_interrupcao(self, t):
        operacao = _chegar_em(t, E.EM_OPERACAO)
        t.servico.interromper(operacao, "Quebra", t.operador, t.ctx(20))
        t.servico.cancelar(operacao, "Sem condições", t.supervisor, t.ctx(25))
        assert operacao.estado is E.AGUARDANDO_LIBERACAO
        (interrupcao,) = operacao.interrupcoes
        assert interrupcao.desfecho is DesfechoInterrupcao.CANCELAMENTO
        assert interrupcao.encerrada_em == t.ctx(25).instante
        assert t.vaga_comum.estado is R.LIVRE
        assert operacao.interrupcao_atual is None

    @pytest.mark.parametrize("motivo", ["", "   ", None])
    def test_motivo_obrigatorio(self, t, motivo):
        operacao = _chegar_em(t, E.NO_PATIO)
        erro = t.exigir_recusa_sem_efeito(
            lambda: t.servico.cancelar(operacao, motivo, t.supervisor, t.ctx(30))
        )
        assert erro.mensagem == "Cancelamento exige motivo."

    def test_motivo_e_verificado_antes_da_etapa(self, t):
        operacao = _chegar_em(t, E.EM_OPERACAO)
        erro = t.exigir_recusa_sem_efeito(
            lambda: t.servico.cancelar(operacao, "", t.supervisor, t.ctx(30))
        )
        assert erro.mensagem == "Cancelamento exige motivo."

    @pytest.mark.parametrize("estado", [E.AGUARDANDO_LIBERACAO, E.FINALIZADO])
    def test_depois_do_fim_nao_cancela(self, t, estado):
        operacao = _chegar_em(t, estado)
        erro = t.exigir_recusa_sem_efeito(
            lambda: t.servico.cancelar(operacao, "Tarde demais", t.supervisor, t.ctx(90))
        )
        assert erro.mensagem == "Operação não pode ser cancelada neste estado."

    def test_cancelada_so_pode_ser_liberada(self, t):
        operacao = _chegar_em(t, E.NO_PATIO)
        t.servico.cancelar(operacao, "Desistência", t.supervisor, t.ctx(30))
        assert [a.value for a in operacao.acoes_permitidas] == ["release"]
        t.servico.liberar_caminhao(operacao, t.recepcao, t.ctx(31))
        assert operacao.estado is E.FINALIZADO and operacao.cancelada


class TestFinalizarELiberar:
    def test_finalizar_libera_todos_os_recursos(self, t):
        operacao = _chegar_em(t, E.EM_OPERACAO)
        t.servico.finalizar_operacao(operacao, t.operador, t.ctx(60))
        assert operacao.estado is E.AGUARDANDO_LIBERACAO
        assert operacao.finalizada_em == t.ctx(60).instante
        assert all(v.livre for v in t.recursos.vagas)
        assert all(d.livre for d in t.recursos.docas)
        assert all(e.livre for e in t.recursos.equipamentos)
        assert t.eventos(operacao)[-2:] == ["MUDANCA_ESTADO", "OPERACAO_FINALIZADA"]
        assert (
            operacao.historico[-1].descricao
            == "Operação concluída; aguardando liberação do caminhão."
        )

    @pytest.mark.parametrize(
        "estado", [E.NO_PATIO, E.AGUARDANDO_ENTRADA, E.AGUARDANDO_LIBERACAO, E.FINALIZADO]
    )
    def test_so_finaliza_o_que_esta_em_operacao(self, t, estado):
        operacao = _chegar_em(t, estado)
        erro = t.exigir_recusa_sem_efeito(
            lambda: t.servico.finalizar_operacao(operacao, t.operador, t.ctx(70))
        )
        assert erro.mensagem == "Somente uma operação em andamento pode ser finalizada."

    def test_apos_finalizar_so_resta_liberar(self, t):
        operacao = _chegar_em(t, E.AGUARDANDO_LIBERACAO)
        assert [a.value for a in operacao.acoes_permitidas] == ["release"]

    def test_liberar_leva_a_finalizado(self, t):
        operacao = _chegar_em(t, E.AGUARDANDO_LIBERACAO)
        t.servico.liberar_caminhao(operacao, t.recepcao, t.ctx(80))
        assert operacao.estado is E.FINALIZADO and operacao.acoes_permitidas == ()
        assert operacao.historico[-1].tipo is TipoEvento.MUDANCA_ESTADO

    @pytest.mark.parametrize("estado", [E.NO_PATIO, E.EM_OPERACAO, E.FINALIZADO])
    def test_so_libera_quem_aguarda_liberacao(self, t, estado):
        operacao = _chegar_em(t, estado)
        erro = t.exigir_recusa_sem_efeito(
            lambda: t.servico.liberar_caminhao(operacao, t.recepcao, t.ctx(90))
        )
        assert erro.mensagem == "Caminhão não está aguardando liberação."

    def test_concluir_e_liberar_sao_passos_distintos(self, t):
        operacao = _chegar_em(t, E.EM_OPERACAO)
        t.servico.finalizar_operacao(operacao, t.operador, t.ctx(60))
        assert operacao.estado is not E.FINALIZADO
        t.servico.liberar_caminhao(operacao, t.recepcao, t.ctx(61))
        assert operacao.estado is E.FINALIZADO

    def test_recursos_liberados_podem_ser_usados_por_outro_caminhao(self, t):
        primeira = _chegar_em(t, E.EM_OPERACAO)
        t.servico.finalizar_operacao(primeira, t.operador, t.ctx(60))
        segunda = t.levar_a(t.chegar(minutos=61), E.NO_PATIO, minutos=61)
        t.servico.iniciar_operacao(segunda, t.operador, t.ctx(62))
        assert t.recursos.doca_da(segunda.id) is t.doca_comum


def test_fluxo_completo_com_inspecao_e_interrupcao(t):
    """Chegada, documentação, entrada, início, parada, retomada, fim e liberação."""
    operacao = t.chegar(documentacao_regular=False, exige_inspecao=True)
    t.triagem.validar_documentacao(operacao, False, t.recepcao, t.ctx(1))
    t.triagem.validar_documentacao(operacao, True, t.recepcao, t.ctx(2))
    assert operacao.estado is E.AGUARDANDO_INSPECAO  # D1: documentação regular não pula a inspeção
    t.triagem.registrar_inspecao(operacao, "Sem avarias", True, t.inspetor, t.ctx(2.5))
    assert operacao.estado is E.AGUARDANDO_ENTRADA
    t.servico.autorizar_entrada(operacao, t.vaga_comum.id, t.recepcao, t.ctx(3))
    t.servico.iniciar_operacao(operacao, t.operador, t.ctx(4))
    t.servico.interromper(operacao, "Pausa", t.operador, t.ctx(14))
    t.servico.iniciar_operacao(operacao, t.operador, t.ctx(24))
    t.servico.finalizar_operacao(operacao, t.operador, t.ctx(34))
    t.servico.liberar_caminhao(operacao, t.recepcao, t.ctx(35))
    assert operacao.estado is E.FINALIZADO
    assert operacao.minutos_operados(t.ctx(100).instante) == 20
    assert all(r.livre for r in (*t.recursos.vagas, *t.recursos.docas, *t.recursos.equipamentos))
