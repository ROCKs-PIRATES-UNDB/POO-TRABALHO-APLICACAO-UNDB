"""D7.1 (motorista por operação) e D7.3 (uma operação ativa por caminhão)."""

from __future__ import annotations

import pytest

from app.domain.cadastro import Motorista
from app.domain.erros import ErroDeDominio
from app.domain.fluxo import ESTADOS_ATIVOS, ESTADOS_TERMINAIS
from app.domain.operacao import verificar_sem_operacao_ativa
from app.domain.tipos import EstadoCaminhao as E
from tests.unit.domain.fabrica import corromper, uid


def test_o_mesmo_caminhao_pode_ter_motoristas_diferentes_em_viagens_diferentes(t):
    """D7.1: o cadastro do caminhão é reaproveitado; o motorista muda de uma operação para outra."""
    primeira = t.levar_a(t.chegar(placa="ABC1D23"), E.FINALIZADO)
    outro_motorista = Motorista(uid(500), "Outro Motorista", "DOC-OUTRO")
    segunda = t.triagem.criar_operacao(
        primeira.caminhao,
        outro_motorista,
        primeira.carga,
        primeira.tipo,
        t.recepcao,
        t.ctx(600),
        documentacao_regular=True,
    )
    assert segunda.caminhao is primeira.caminhao
    assert segunda.motorista.documento == "DOC-OUTRO"
    assert primeira.motorista.documento != segunda.motorista.documento


class TestEstadosTerminais:
    def test_so_finalizado_e_terminal(self):
        assert ESTADOS_TERMINAIS == {E.FINALIZADO}

    def test_aguardando_liberacao_continua_ativo(self):
        """Operações concluídas, interrompidas ou canceladas ainda passam pela liberação."""
        assert E.AGUARDANDO_LIBERACAO in ESTADOS_ATIVOS
        assert ESTADOS_ATIVOS == set(E) - {E.FINALIZADO}

    @pytest.mark.parametrize("estado", list(E))
    def test_ativa_depende_so_do_estado(self, t, estado):
        operacao = t.chegar()
        corromper(operacao, estado=estado)
        assert operacao.ativa is (estado is not E.FINALIZADO)

    def test_cancelada_aguardando_liberacao_ainda_e_ativa(self, t):
        operacao = t.chegar()
        t.servico.cancelar(operacao, "Desistência", t.supervisor, t.ctx(5))
        assert operacao.cancelada and operacao.estado is E.AGUARDANDO_LIBERACAO
        assert operacao.ativa

    def test_so_deixa_de_ser_ativa_ao_liberar(self, t):
        operacao = t.levar_a(t.chegar(), E.AGUARDANDO_LIBERACAO)
        assert operacao.ativa
        t.servico.liberar_caminhao(operacao, t.recepcao, t.ctx(90))
        assert not operacao.ativa


class TestVerificarSemOperacaoAtiva:
    def test_recusa_quando_ha_operacao_ativa_do_mesmo_caminhao(self, t):
        ativa = t.chegar(placa="ABC1D23")
        with pytest.raises(ErroDeDominio, match="ABC1D23"):
            verificar_sem_operacao_ativa(ativa.caminhao, [ativa])

    def test_recusa_ate_com_a_operacao_aguardando_liberacao(self, t):
        aguardando = t.levar_a(t.chegar(), E.AGUARDANDO_LIBERACAO)
        with pytest.raises(ErroDeDominio):
            verificar_sem_operacao_ativa(aguardando.caminhao, [aguardando])

    def test_aceita_quando_a_anterior_foi_finalizada(self, t):
        finalizada = t.levar_a(t.chegar(), E.FINALIZADO)
        verificar_sem_operacao_ativa(finalizada.caminhao, [finalizada])

    def test_operacao_ativa_de_outro_caminhao_nao_atrapalha(self, t):
        outra = t.chegar()
        verificar_sem_operacao_ativa(t.chegar().caminhao, [outra])

    def test_sem_operacoes_anteriores(self, t):
        verificar_sem_operacao_ativa(t.chegar().caminhao, [])
