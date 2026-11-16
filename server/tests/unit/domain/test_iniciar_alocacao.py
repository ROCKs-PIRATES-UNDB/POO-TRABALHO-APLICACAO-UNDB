"""Iniciar operação e alocação atômica de recursos (RF03, RF04, D2)."""

from __future__ import annotations

import pytest

from app.domain.tipos import CaracteristicaCarga as C
from app.domain.tipos import EstadoCaminhao as E
from app.domain.tipos import EstadoRecurso as R
from app.domain.tipos import TipoOperacao
from tests.unit.domain.fabrica import CARGA, DESCARGA, corromper


def _no_patio(t, *caracteristicas, tipo=DESCARGA, minutos=0):
    return t.levar_a(t.chegar(*caracteristicas, tipo=tipo, minutos=minutos), E.NO_PATIO)


class TestInicioComConjuntoCompleto:
    def test_vai_direto_de_no_patio_a_em_operacao_e_reserva_tudo(self, t):
        operacao = _no_patio(t)
        resultado = t.servico.iniciar_operacao(operacao, t.operador, t.ctx(10))
        assert resultado.iniciada and not resultado.retomada
        assert operacao.estado is E.EM_OPERACAO
        assert t.recursos.vaga_da(operacao.id) is t.vaga_comum
        assert t.recursos.doca_da(operacao.id) is t.doca_comum
        assert t.recursos.equipamento_da(operacao.id) is t.equip_geral
        assert t.equip_geral.estado is R.OCUPADO and t.doca_comum.estado is R.OCUPADO

    def test_eventos_na_ordem_alocacao_mudanca_inicio(self, t):
        operacao = _no_patio(t)
        t.servico.iniciar_operacao(operacao, t.operador, t.ctx(10))
        assert t.eventos(operacao)[-3:] == [
            "ALOCACAO_RECURSO",
            "MUDANCA_ESTADO",
            "OPERACAO_INICIADA",
        ]
        assert operacao.historico[-3].descricao == "Vaga, doca e equipamento alocados."
        assert operacao.historico[-1].descricao == "Operação iniciada."

    def test_grava_iniciada_em_e_o_responsavel(self, t):
        operacao = _no_patio(t)
        t.servico.iniciar_operacao(operacao, t.operador, t.ctx(10))
        assert operacao.iniciada_em == t.ctx(10).instante
        assert operacao.responsavel_id == t.operador.id

    def test_a_vaga_do_patio_e_mantida_no_inicio(self, t):
        operacao = _no_patio(t)
        vaga = t.recursos.vaga_da(operacao.id)
        t.servico.iniciar_operacao(operacao, t.operador, t.ctx(10))
        assert t.recursos.vaga_da(operacao.id) is vaga
        assert sum(v.estado is R.OCUPADO for v in t.recursos.vagas) == 1

    def test_acoes_em_operacao(self, t):
        operacao = t.levar_a(_no_patio(t), E.EM_OPERACAO)
        assert [a.value for a in operacao.acoes_permitidas] == ["finish", "interrupt"]


class TestAtomicidade:
    """Sem conjunto completo não se reserva NENHUM recurso (corrige B-01)."""

    def test_sem_doca_nao_reserva_equipamento_e_aguarda_recurso(self, t):
        for doca in t.recursos.docas:
            doca.alterar_manutencao(True)
        operacao = _no_patio(t)
        resultado = t.servico.iniciar_operacao(operacao, t.operador, t.ctx(5))
        assert not resultado.iniciada and resultado.selecao.faltando == ("doca",)
        assert operacao.estado is E.AGUARDANDO_RECURSO
        assert t.equip_geral.estado is R.DISPONIVEL and t.equip_geral.operacao_id is None
        assert t.recursos.doca_da(operacao.id) is None
        assert t.recursos.vaga_da(operacao.id) is t.vaga_comum  # a vaga do pátio continua
        assert operacao.iniciada_em is None

    def test_sem_equipamento_nao_reserva_a_doca(self, t):
        for equipamento in t.recursos.equipamentos:
            equipamento.alterar_manutencao(True)
        operacao = _no_patio(t)
        resultado = t.servico.iniciar_operacao(operacao, t.operador, t.ctx(5))
        assert resultado.selecao.faltando == ("equipamento",)
        assert t.doca_comum.estado is R.LIVRE and operacao.estado is E.AGUARDANDO_RECURSO

    def test_sem_nada_lista_tudo_que_falta(self, t):
        for recurso in (*t.recursos.docas, *t.recursos.equipamentos):
            recurso.alterar_manutencao(True)
        operacao = _no_patio(t)
        resultado = t.servico.iniciar_operacao(operacao, t.operador, t.ctx(5))
        assert resultado.selecao.faltando == ("doca", "equipamento")

    def test_espera_registra_so_a_mudanca_de_estado(self, t):
        for doca in t.recursos.docas:
            doca.alterar_manutencao(True)
        operacao = _no_patio(t)
        antes = len(operacao.historico)
        t.servico.iniciar_operacao(operacao, t.operador, t.ctx(5))
        assert [e.tipo.value for e in operacao.historico[antes:]] == ["MUDANCA_ESTADO"]

    def test_tentar_de_novo_aguardando_recurso_nao_altera_nada(self, t):
        """Permanece aguardando, sem evento (como no original e no Front)."""
        for doca in t.recursos.docas:
            doca.alterar_manutencao(True)
        operacao = _no_patio(t)
        t.servico.iniciar_operacao(operacao, t.operador, t.ctx(5))
        antes = t.instantaneo()
        resultado = t.servico.iniciar_operacao(operacao, t.operador, t.ctx(6))
        assert not resultado.iniciada
        assert t.estado_igual_a(antes)

    def test_quando_o_recurso_volta_o_mesmo_caminhao_inicia(self, t):
        for doca in t.recursos.docas:
            doca.alterar_manutencao(True)
        operacao = _no_patio(t)
        t.servico.iniciar_operacao(operacao, t.operador, t.ctx(5))
        t.doca_comum.alterar_manutencao(False)
        resultado = t.servico.iniciar_operacao(operacao, t.operador, t.ctx(8))
        assert resultado.iniciada and not resultado.retomada  # nunca houve interrupção
        assert operacao.estado is E.EM_OPERACAO


class TestRegraDoOperador:
    def test_exige_funcao_de_operador(self, t):
        operacao = _no_patio(t)
        for quem in (t.recepcao, t.inspetor, t.supervisor, t.administrador):
            erro = t.exigir_recusa_sem_efeito(
                lambda q=quem: t.servico.iniciar_operacao(operacao, q, t.ctx(5))
            )
            assert erro.mensagem == "Funcionário não tem função de operador."

    def test_exige_habilitacao_para_o_tipo(self, t):
        operacao = _no_patio(t, tipo=DESCARGA)
        erro = t.exigir_recusa_sem_efeito(
            lambda: t.servico.iniciar_operacao(operacao, t.operador_so_carga, t.ctx(5))
        )
        assert erro.mensagem == "Funcionário não está habilitado para descarga."

    def test_habilitado_para_carga_inicia_carga(self, t):
        operacao = _no_patio(t, tipo=CARGA)
        assert t.servico.iniciar_operacao(operacao, t.operador_so_carga, t.ctx(5)).iniciada

    @pytest.mark.parametrize(
        "estado",
        [
            E.AGUARDANDO_DOCUMENTACAO,
            E.AGUARDANDO_INSPECAO,
            E.AGUARDANDO_ENTRADA,
            E.EM_OPERACAO,
            E.AGUARDANDO_LIBERACAO,
            E.FINALIZADO,
        ],
    )
    def test_so_no_patio_ou_aguardando_recurso(self, t, estado):
        operacao = t.chegar(
            documentacao_regular=estado is not E.AGUARDANDO_DOCUMENTACAO,
            exige_inspecao=estado is E.AGUARDANDO_INSPECAO,
        )
        t.levar_a(operacao, estado)
        erro = t.exigir_recusa_sem_efeito(
            lambda: t.servico.iniciar_operacao(operacao, t.operador, t.ctx(50))
        )
        assert erro.mensagem == "Caminhão precisa estar no pátio ou aguardando recurso."

    def test_o_estado_e_verificado_antes_do_operador(self, t):
        operacao = t.chegar()
        erro = t.exigir_recusa_sem_efeito(
            lambda: t.servico.iniciar_operacao(operacao, t.recepcao, t.ctx(5))
        )
        assert "pátio" in erro.mensagem


class TestCompatibilidade:
    def test_carga_fragil_exige_equipamento_que_aceite(self, t):
        operacao = _no_patio(t, C.FRAGIL)
        t.servico.iniciar_operacao(operacao, t.operador, t.ctx(5))
        assert t.recursos.equipamento_da(operacao.id) is t.equip_fragil

    def test_carga_fragil_sem_equipamento_adequado_aguarda(self, t):
        t.equip_fragil.alterar_manutencao(True)
        operacao = _no_patio(t, C.FRAGIL)
        resultado = t.servico.iniciar_operacao(operacao, t.operador, t.ctx(5))
        assert resultado.selecao.faltando == ("equipamento",)
        assert t.equip_geral.estado is R.DISPONIVEL

    def test_carga_comum_usa_o_primeiro_equipamento(self, t):
        operacao = _no_patio(t)
        t.servico.iniciar_operacao(operacao, t.operador, t.ctx(5))
        assert t.recursos.equipamento_da(operacao.id) is t.equip_geral

    def test_equipamento_que_nao_serve_ao_tipo(self, t):
        t.equip_geral.tipos_compativeis = frozenset({TipoOperacao.CARGA})
        t.equip_fragil.alterar_manutencao(True)
        operacao = _no_patio(t, tipo=DESCARGA)
        resultado = t.servico.iniciar_operacao(operacao, t.operador, t.ctx(5))
        assert resultado.selecao.faltando == ("equipamento",)

    def test_refrigerada_precisa_de_doca_em_area_refrigerada(self, t):
        operacao = t.levar_a(t.chegar(C.REFRIGERADA, tipo=DESCARGA), E.NO_PATIO)
        t.servico.iniciar_operacao(operacao, t.operador, t.ctx(5))
        assert t.recursos.doca_da(operacao.id) is t.doca_fria
        assert t.recursos.vaga_da(operacao.id) is t.vaga_fria

    def test_doca_de_tipo_descarga_nao_serve_a_carga(self, t):
        """D-02 é só de descarga e é a única refrigerada: refrigerada + carga fica aguardando."""
        operacao = t.levar_a(t.chegar(C.REFRIGERADA, tipo=CARGA), E.NO_PATIO)
        resultado = t.servico.iniciar_operacao(operacao, t.operador, t.ctx(5))
        assert resultado.selecao.faltando == ("doca",)
        assert operacao.estado is E.AGUARDANDO_RECURSO

    def test_perigosa_precisa_de_doca_em_area_autorizada(self, t):
        operacao = t.levar_a(t.chegar(C.PERIGOSA), E.NO_PATIO)
        t.servico.iniciar_operacao(operacao, t.operador, t.ctx(5))
        assert t.recursos.doca_da(operacao.id) is t.doca_perigosa

    def test_doca_em_area_interditada_e_ignorada(self, t):
        t.recursos.alterar_interdicao(t.area_comum.id, True, "Obra")
        operacao = t.levar_a(t.chegar(), E.NO_PATIO)  # entra pela vaga da câmara fria
        t.servico.iniciar_operacao(operacao, t.operador, t.ctx(5))
        assert t.recursos.doca_da(operacao.id) is t.doca_fria

    def test_doca_ocupada_nao_e_escolhida(self, t):
        primeira = t.levar_a(_no_patio(t), E.EM_OPERACAO)
        segunda = _no_patio(t)
        t.servico.iniciar_operacao(segunda, t.operador, t.ctx(6))
        assert t.recursos.doca_da(primeira.id) is t.doca_comum
        assert t.recursos.doca_da(segunda.id) is t.doca_fria
        assert t.recursos.equipamento_da(segunda.id) is t.equip_fragil

    def test_vaga_atual_que_deixou_de_servir_e_trocada(self, t):
        """A vaga do pátio ficou em área interditada depois da entrada: ao iniciar, troca."""
        operacao = _no_patio(t)
        # interdição forçada: o domínio a recusaria com a vaga ocupada
        corromper(t.area_comum, interditada=True)
        t.servico.iniciar_operacao(operacao, t.operador, t.ctx(5))
        assert t.recursos.vaga_da(operacao.id) is t.vaga_fria
        assert t.vaga_comum.estado is R.LIVRE and t.vaga_comum.operacao_id is None
        assert sum(v.estado is R.OCUPADO for v in t.recursos.vagas) == 1


class TestPreviaEDeterminismo:
    def test_previa_nao_altera_nada(self, t):
        operacao = _no_patio(t)
        antes = t.instantaneo()
        previa = t.servico.previa_alocacao(operacao)
        assert previa.completa and (previa.vaga, previa.doca, previa.equipamento) == (
            t.vaga_comum,
            t.doca_comum,
            t.equip_geral,
        )
        assert t.estado_igual_a(antes)

    def test_previa_e_inicio_escolhem_o_mesmo_conjunto(self, t):
        operacao = _no_patio(t, C.FRAGIL)
        previa = t.servico.previa_alocacao(operacao)
        t.servico.iniciar_operacao(operacao, t.operador, t.ctx(5))
        assert t.recursos.doca_da(operacao.id) is previa.doca
        assert t.recursos.equipamento_da(operacao.id) is previa.equipamento
        assert t.recursos.vaga_da(operacao.id) is previa.vaga

    def test_dois_caminhoes_disputando_um_unico_equipamento(self, t):
        t.equip_fragil.alterar_manutencao(True)
        primeira = _no_patio(t)
        segunda = _no_patio(t)
        assert t.servico.iniciar_operacao(primeira, t.operador, t.ctx(5)).iniciada
        resultado = t.servico.iniciar_operacao(segunda, t.operador, t.ctx(6))
        assert not resultado.iniciada and resultado.selecao.faltando == ("equipamento",)
        assert t.doca_fria.estado is R.LIVRE  # nada reservado para a segunda
