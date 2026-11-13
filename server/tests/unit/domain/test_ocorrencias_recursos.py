"""Resolver ocorrência, manutenção e interdição de área."""

from __future__ import annotations

from app.domain.tipos import EstadoCaminhao as E
from app.domain.tipos import EstadoOcorrencia, TipoEvento, TipoRecurso
from app.domain.tipos import EstadoRecurso as R
from tests.unit.domain.fabrica import uid


def _com_ocorrencia(t):
    operacao = t.levar_a(t.chegar(), E.NO_PATIO)
    ocorrencia = t.servico.interromper(operacao, "Fila de balança", t.operador, t.ctx(5))
    return operacao, ocorrencia


class TestResolverOcorrencia:
    def test_resolve_e_registra_o_evento(self, t):
        operacao, ocorrencia = _com_ocorrencia(t)
        t.servico.resolver_ocorrencia(operacao, ocorrencia.id, t.supervisor, t.ctx(9))
        assert ocorrencia.estado is EstadoOcorrencia.RESOLVIDA and not ocorrencia.aberta
        assert ocorrencia.resolvida_em == t.ctx(9).instante
        assert ocorrencia.resolvida_por == t.supervisor.id
        evento = operacao.historico[-1]
        assert evento.tipo is TipoEvento.OCORRENCIA
        assert evento.descricao == "Ocorrência resolvida: Fila de balança"

    def test_nao_altera_o_estado_da_operacao_nem_os_recursos(self, t):
        operacao = t.levar_a(t.chegar(), E.EM_OPERACAO)
        ocorrencia = t.servico.interromper(operacao, "Chuva", t.operador, t.ctx(15))
        recursos_antes = [
            (r.id, r.estado, r.operacao_id)
            for r in (*t.recursos.vagas, *t.recursos.docas, *t.recursos.equipamentos)
        ]
        t.servico.resolver_ocorrencia(operacao, ocorrencia.id, t.supervisor, t.ctx(20))
        assert operacao.estado is E.AGUARDANDO_RECURSO  # continua aguardando; retomar é outra ação
        assert recursos_antes == [
            (r.id, r.estado, r.operacao_id)
            for r in (*t.recursos.vagas, *t.recursos.docas, *t.recursos.equipamentos)
        ]

    def test_ocorrencia_inexistente(self, t):
        operacao, _ = _com_ocorrencia(t)
        erro = t.exigir_recusa_sem_efeito(
            lambda: t.servico.resolver_ocorrencia(operacao, uid(555), t.supervisor, t.ctx(9))
        )
        assert erro.mensagem == "Ocorrência não encontrada." and erro.codigo == "NAO_ENCONTRADO"

    def test_ja_resolvida(self, t):
        operacao, ocorrencia = _com_ocorrencia(t)
        t.servico.resolver_ocorrencia(operacao, ocorrencia.id, t.supervisor, t.ctx(9))
        erro = t.exigir_recusa_sem_efeito(
            lambda: t.servico.resolver_ocorrencia(operacao, ocorrencia.id, t.supervisor, t.ctx(10))
        )
        assert erro.mensagem == "Ocorrência já está resolvida."


class TestManutencao:
    def test_equipamento_entra_e_volta_a_disponivel(self, t):
        t.servico.alterar_manutencao(TipoRecurso.EQUIPAMENTO, t.equip_geral.id, True, t.supervisor)
        assert t.equip_geral.estado is R.EM_MANUTENCAO
        t.servico.alterar_manutencao(TipoRecurso.EQUIPAMENTO, t.equip_geral.id, False, t.supervisor)
        assert t.equip_geral.estado is R.DISPONIVEL

    def test_vaga_e_doca_voltam_a_livre(self, t):
        for tipo, recurso in ((TipoRecurso.VAGA, t.vaga_comum), (TipoRecurso.DOCA, t.doca_comum)):
            t.servico.alterar_manutencao(tipo, recurso.id, True, t.supervisor)
            assert recurso.estado is R.EM_MANUTENCAO
            t.servico.alterar_manutencao(tipo, recurso.id, False, t.supervisor)
            assert recurso.estado is R.LIVRE

    def test_recurso_ocupado_e_recusado(self, t):
        operacao = t.levar_a(t.chegar(), E.EM_OPERACAO)
        for tipo, recurso in (
            (TipoRecurso.VAGA, t.vaga_comum),
            (TipoRecurso.DOCA, t.doca_comum),
            (TipoRecurso.EQUIPAMENTO, t.equip_geral),
        ):
            erro = t.exigir_recusa_sem_efeito(
                lambda ti=tipo, r=recurso: t.servico.alterar_manutencao(
                    ti, r.id, True, t.supervisor
                )
            )
            assert erro.mensagem == "Não é possível alterar manutenção de recurso ocupado."
        assert operacao.estado is E.EM_OPERACAO

    def test_recurso_inexistente(self, t):
        erro = t.exigir_recusa_sem_efeito(
            lambda: t.servico.alterar_manutencao(TipoRecurso.DOCA, uid(888), True, t.supervisor)
        )
        assert erro.codigo == "NAO_ENCONTRADO"

    def test_recurso_em_manutencao_sai_da_selecao(self, t):
        t.servico.alterar_manutencao(TipoRecurso.DOCA, t.doca_comum.id, True, t.supervisor)
        operacao = t.levar_a(t.chegar(), E.NO_PATIO)
        t.servico.iniciar_operacao(operacao, t.operador, t.ctx(2))
        assert t.recursos.doca_da(operacao.id) is t.doca_fria


class TestInterdicao:
    def test_interdita_com_motivo_e_libera(self, t):
        area = t.servico.alterar_interdicao(t.area_comum.id, True, t.supervisor, " Obra ")
        assert area.interditada and area.motivo_interdicao == "Obra"
        area = t.servico.alterar_interdicao(t.area_comum.id, False, t.supervisor)
        assert not area.interditada and area.motivo_interdicao is None

    def test_motivo_e_opcional(self, t):
        area = t.servico.alterar_interdicao(t.area_fria.id, True, t.supervisor)
        assert area.interditada and area.motivo_interdicao is None

    def test_recusa_se_ha_recurso_ocupado_na_area(self, t):
        t.levar_a(t.chegar(), E.NO_PATIO)  # ocupa V-01, da área comum
        erro = t.exigir_recusa_sem_efeito(
            lambda: t.servico.alterar_interdicao(t.area_comum.id, True, t.supervisor, "Obra")
        )
        assert erro.mensagem == "Libere os recursos ocupados antes de interditar a área."
        assert not t.area_comum.interditada

    def test_ocupacao_em_outra_area_nao_impede(self, t):
        t.levar_a(t.chegar(), E.NO_PATIO)
        assert t.servico.alterar_interdicao(t.area_fria.id, True, t.supervisor, "x").interditada

    def test_area_inexistente(self, t):
        erro = t.exigir_recusa_sem_efeito(
            lambda: t.servico.alterar_interdicao(uid(404), True, t.supervisor)
        )
        assert erro.mensagem == "Área não encontrada."

    def test_interdicao_bloqueia_vagas_e_docas_da_area(self, t):
        t.servico.alterar_interdicao(t.area_comum.id, True, t.supervisor, "Obra")
        operacao = t.chegar()
        previa = t.servico.previa_alocacao(operacao)
        assert previa.vaga is t.vaga_fria and previa.doca is t.doca_fria

    def test_liberar_a_area_devolve_as_vagas_a_selecao(self, t):
        t.servico.alterar_interdicao(t.area_comum.id, True, t.supervisor, "Obra")
        t.servico.alterar_interdicao(t.area_comum.id, False, t.supervisor)
        assert t.servico.previa_alocacao(t.chegar()).vaga is t.vaga_comum
