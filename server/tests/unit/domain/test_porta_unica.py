"""A-02: ações que ligam a operação aos recursos só andam pelo ``ServicoDominioTerminal``.

A parte "ninguém de fora chama o ciclo de vida direto" é do teste de arquitetura (AST). Aqui fica
o comportamento: pela porta, operação e recursos mudam juntos; pelo desvio, no domínio, eles
ficam em desacordo (e o verificador de invariantes acusa).
"""

from __future__ import annotations

import pytest

from app.domain.invariantes import verificar_invariantes
from app.domain.tipos import EstadoCaminhao as E
from app.domain.tipos import EstadoRecurso as R


def _violacoes(t) -> set[str]:
    return {v.codigo for v in verificar_invariantes(t.operacoes, t.recursos)}


def _ocupados(t, operacao) -> int:
    itens = (*t.recursos.vagas, *t.recursos.docas, *t.recursos.equipamentos)
    return sum(1 for r in itens if r.operacao_id == operacao.id and r.estado is R.OCUPADO)


class TestPelaPorta:
    def test_finalizar_libera_vaga_doca_e_equipamento(self, t):
        operacao = t.levar_a(t.chegar(), E.EM_OPERACAO)
        assert _ocupados(t, operacao) == 3
        t.servico.finalizar_operacao(operacao, t.operador, t.ctx(60))
        assert operacao.estado is E.AGUARDANDO_LIBERACAO and operacao.finalizada_em is not None
        assert _ocupados(t, operacao) == 0
        assert _violacoes(t) == set()

    def test_cancelar_em_operacao_continua_exigindo_interrupcao_antes(self, t):
        operacao = t.levar_a(t.chegar(), E.EM_OPERACAO)
        erro = t.exigir_recusa_sem_efeito(
            lambda: t.servico.cancelar(operacao, "Desistência", t.supervisor, t.ctx(30))
        )
        assert "interrompa antes de cancelar" in erro.mensagem
        assert _ocupados(t, operacao) == 3

    def test_interromper_e_cancelar_fecha_a_interrupcao_e_libera_tudo(self, t):
        operacao = t.levar_a(t.chegar(), E.EM_OPERACAO)
        t.servico.interromper(operacao, "Chuva", t.operador, t.ctx(20))
        assert _ocupados(t, operacao) == 1  # só a vaga fica
        t.servico.cancelar(operacao, "Sem condições", t.supervisor, t.ctx(25))
        assert _ocupados(t, operacao) == 0 and operacao.interrupcao_atual is None
        assert _violacoes(t) == set()

    def test_liberar_caminhao_encerra_a_operacao_sem_recurso_ocupado(self, t):
        operacao = t.levar_a(t.chegar(), E.AGUARDANDO_LIBERACAO)
        t.servico.liberar_caminhao(operacao, t.recepcao, t.ctx(90))
        assert operacao.estado is E.FINALIZADO and not operacao.ativa
        assert _ocupados(t, operacao) == 0
        assert _violacoes(t) == set()

    def test_recusa_nao_deixa_efeito_parcial(self, t):
        operacao = t.levar_a(t.chegar(), E.NO_PATIO)
        t.exigir_recusa_sem_efeito(
            lambda: t.servico.finalizar_operacao(operacao, t.operador, t.ctx(5))
        )
        t.exigir_recusa_sem_efeito(
            lambda: t.servico.liberar_caminhao(operacao, t.recepcao, t.ctx(5))
        )


class TestPeloDesvio:
    """O que a regra de arquitetura evita: mudar só a operação deixa os recursos para trás."""

    def test_finalizar_so_a_operacao_deixa_recursos_ocupados_e_o_verificador_acusa(self, t):
        operacao = t.levar_a(t.chegar(), E.EM_OPERACAO)
        operacao.registrar_finalizacao(t.ctx(60), t.operador.id)  # desvio, só no domínio
        assert operacao.estado is E.AGUARDANDO_LIBERACAO
        assert _ocupados(t, operacao) == 3
        assert {"VAGA_INESPERADA", "DOCA_INESPERADA", "EQUIPAMENTO_INESPERADO"} <= _violacoes(t)

    def test_cancelar_so_a_operacao_deixa_a_vaga_ocupada_e_o_verificador_acusa(self, t):
        operacao = t.levar_a(t.chegar(), E.NO_PATIO)
        operacao.registrar_cancelamento("Desistência", t.ctx(10), t.supervisor.id)
        assert "VAGA_INESPERADA" in _violacoes(t)

    def test_liberar_pela_porta_ainda_solta_o_que_o_desvio_esqueceu(self, t):
        """A liberação do caminhão é a última chance de devolver recurso: defesa em profundidade."""
        operacao = t.levar_a(t.chegar(), E.EM_OPERACAO)
        operacao.registrar_finalizacao(t.ctx(60), t.operador.id)  # desvio: recursos ficam
        assert _ocupados(t, operacao) == 3
        t.servico.liberar_caminhao(operacao, t.recepcao, t.ctx(90))
        assert operacao.estado is E.FINALIZADO and _ocupados(t, operacao) == 0
        assert _violacoes(t) == set()


def test_falha_no_meio_da_porta_nao_e_engolida(t, monkeypatch):
    """Se a liberação dos recursos falhar depois da operação mudar, o erro sobe (quem chamou
    descarta a unidade de trabalho; ver o teste de PostgreSQL de rollback)."""
    operacao = t.levar_a(t.chegar(), E.EM_OPERACAO)

    def falha(*_a, **_k):
        raise RuntimeError("falha simulada")

    monkeypatch.setattr(t.recursos, "liberar_da_operacao", falha)
    with pytest.raises(RuntimeError, match="falha simulada"):
        t.servico.finalizar_operacao(operacao, t.operador, t.ctx(60))
