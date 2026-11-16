"""A-02 no PostgreSQL: pela porta única, operação e alocações andam juntas; se algo falha no
meio, a unidade de trabalho é desfeita e nada fica gravado pela metade."""

from __future__ import annotations

import pytest

from app.application.erros import ErroDeInvariante, UnidadeDeTrabalhoEncerrada
from app.application.invariantes import confirmar_se_consistente
from app.domain.erros import ErroDeDominio
from app.domain.invariantes import verificar_invariantes
from app.domain.servico import ServicoDominioTerminal
from app.domain.tipos import EstadoCaminhao as E
from tests.integration.apoio_b4 import INSTANTE_DA_GRAVACAO, consultar, gravar_terminal
from tests.unit.domain.fabrica import montar_terminal


def _abertas(engine) -> int:
    return consultar(engine, "SELECT count(*) FROM alocacao WHERE liberada_em IS NULL")[0][0]


def _operacao_gravada(engine, id_):
    return consultar(engine, "SELECT estado::text, versao FROM operacao WHERE id = :i", i=id_)[0]


def _finalizar(uow, t, op_id, *, antes_de_liberar=None):
    """O que o caso de uso de finalização faz: ler, decidir no domínio, gravar (sem confirmar)."""
    op = uow.operacoes.obter(op_id, bloquear=True)
    recursos = uow.recursos.carregar(bloquear=True)
    servico = ServicoDominioTerminal(recursos, uow.politica_fila.vigente())
    if antes_de_liberar is not None:
        antes_de_liberar(recursos)
    servico.finalizar_operacao(op, t.operador, t.ctx(60))
    uow.operacoes.salvar(op)
    uow.recursos.salvar(recursos, INSTANTE_DA_GRAVACAO)


class TestFinalizacaoPelaPorta:
    def test_finalizar_fecha_as_tres_alocacoes_e_muda_a_etapa(self, fabrica, engine):
        t = montar_terminal()
        op = t.levar_a(t.chegar(), E.EM_OPERACAO)
        gravar_terminal(fabrica, t)
        assert _abertas(engine) == 3
        with fabrica() as uow:
            _finalizar(uow, t, op.id)
            uow.commit()
        assert _abertas(engine) == 0
        assert _operacao_gravada(engine, op.id)[0] == "AGUARDANDO_LIBERACAO"
        with fabrica() as uow:
            lida = uow.operacoes.obter(op.id)
            recursos = uow.recursos.carregar()
        assert verificar_invariantes([lida], recursos) == []

    def test_liberar_caminhao_atualiza_a_operacao_e_mantem_as_alocacoes_fechadas(
        self, fabrica, engine
    ):
        t = montar_terminal()
        op = t.levar_a(t.chegar(), E.AGUARDANDO_LIBERACAO)
        gravar_terminal(fabrica, t)
        assert _abertas(engine) == 0
        with fabrica() as uow:
            lida = uow.operacoes.obter(op.id, bloquear=True)
            recursos = uow.recursos.carregar(bloquear=True)
            ServicoDominioTerminal(recursos).liberar_caminhao(lida, t.recepcao, t.ctx(90))
            uow.operacoes.salvar(lida)
            uow.recursos.salvar(recursos, INSTANTE_DA_GRAVACAO)
            uow.commit()
        assert _operacao_gravada(engine, op.id)[0] == "FINALIZADO"
        assert _abertas(engine) == 0

    def test_cancelar_em_operacao_e_recusado_e_nada_e_gravado(self, fabrica, engine):
        t = montar_terminal()
        op = t.levar_a(t.chegar(), E.EM_OPERACAO)
        gravar_terminal(fabrica, t)
        antes = (_operacao_gravada(engine, op.id), _abertas(engine))
        with fabrica() as uow:
            lida = uow.operacoes.obter(op.id, bloquear=True)
            recursos = uow.recursos.carregar(bloquear=True)
            with pytest.raises(ErroDeDominio, match="interrompa antes de cancelar"):
                ServicoDominioTerminal(recursos).cancelar(lida, "x", t.supervisor, t.ctx(30))
        assert (_operacao_gravada(engine, op.id), _abertas(engine)) == antes


class TestFalhaNoMeio:
    def test_falha_depois_de_mudar_a_operacao_nao_grava_nada(self, fabrica, engine):
        t = montar_terminal()
        op = t.levar_a(t.chegar(), E.EM_OPERACAO)
        gravar_terminal(fabrica, t)
        antes = (_operacao_gravada(engine, op.id), _abertas(engine))

        def quebra_a_liberacao(recursos):
            def falha(*_a, **_k):
                raise RuntimeError("falha simulada na liberação")

            recursos.liberar_da_operacao = falha

        with pytest.raises(RuntimeError, match="falha simulada"):
            with fabrica() as uow:
                _finalizar(uow, t, op.id, antes_de_liberar=quebra_a_liberacao)
                uow.commit()  # nunca chega aqui
        assert (_operacao_gravada(engine, op.id), _abertas(engine)) == antes
        with fabrica() as uow:  # e o que está gravado continua consistente
            lida = uow.operacoes.obter(op.id)
            assert lida.estado is E.EM_OPERACAO
            assert verificar_invariantes([lida], uow.recursos.carregar()) == []

    def test_falha_depois_de_salvar_a_operacao_desfaz_tambem_a_operacao(self, fabrica, engine):
        t = montar_terminal()
        op = t.levar_a(t.chegar(), E.EM_OPERACAO)
        gravar_terminal(fabrica, t)
        antes = (_operacao_gravada(engine, op.id), _abertas(engine))
        with pytest.raises(RuntimeError, match="depois de salvar"):
            with fabrica() as uow:
                _finalizar(uow, t, op.id)  # operação e recursos já salvos na sessão
                raise RuntimeError("falha depois de salvar")
        assert (_operacao_gravada(engine, op.id), _abertas(engine)) == antes


class TestInvariantesAntesDoCommit:
    """M-01 no PostgreSQL: o desvio é pego antes do commit e nada fica gravado."""

    def test_caminho_correto_confirma(self, fabrica, engine):
        t = montar_terminal()
        op = t.levar_a(t.chegar(), E.EM_OPERACAO)
        gravar_terminal(fabrica, t)
        with fabrica() as uow:
            lida = uow.operacoes.obter(op.id, bloquear=True)
            recursos = uow.recursos.carregar(bloquear=True)
            ServicoDominioTerminal(recursos).finalizar_operacao(lida, t.operador, t.ctx(60))
            uow.operacoes.salvar(lida)
            uow.recursos.salvar(recursos, INSTANTE_DA_GRAVACAO)
            confirmar_se_consistente(uow, [lida], recursos)
        assert _operacao_gravada(engine, op.id)[0] == "AGUARDANDO_LIBERACAO"
        assert _abertas(engine) == 0

    def test_desvio_que_so_muda_a_operacao_e_desfeito_e_nada_e_gravado(self, fabrica, engine):
        t = montar_terminal()
        op = t.levar_a(t.chegar(), E.EM_OPERACAO)
        gravar_terminal(fabrica, t)
        antes = (_operacao_gravada(engine, op.id), _abertas(engine))
        with fabrica() as uow:
            lida = uow.operacoes.obter(op.id, bloquear=True)
            recursos = uow.recursos.carregar(bloquear=True)
            lida.registrar_finalizacao(t.ctx(60), t.operador.id)  # desvio: recursos ficam
            uow.operacoes.salvar(lida)
            uow.recursos.salvar(recursos, INSTANTE_DA_GRAVACAO)
            with pytest.raises(ErroDeInvariante) as info:
                confirmar_se_consistente(uow, [lida], recursos)
        assert "VAGA_INESPERADA" in {v.codigo for v in info.value.violacoes}
        assert (_operacao_gravada(engine, op.id), _abertas(engine)) == antes

    def test_depois_do_rollback_a_unidade_esta_encerrada(self, fabrica):
        t = montar_terminal()
        op = t.levar_a(t.chegar(), E.EM_OPERACAO)
        gravar_terminal(fabrica, t)
        with fabrica() as uow:
            lida = uow.operacoes.obter(op.id, bloquear=True)
            recursos = uow.recursos.carregar(bloquear=True)
            lida.registrar_finalizacao(t.ctx(60), t.operador.id)
            with pytest.raises(ErroDeInvariante):
                confirmar_se_consistente(uow, [lida], recursos)
            with pytest.raises(UnidadeDeTrabalhoEncerrada):
                uow.commit()
