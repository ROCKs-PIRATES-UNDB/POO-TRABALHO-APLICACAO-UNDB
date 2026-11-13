"""Proxy de controle de função (permissoes.py)."""

from __future__ import annotations

import pytest

from app.domain.erros import ErroDePermissao
from app.domain.permissoes import (
    ALTERAR_INTERDICAO,
    ALTERAR_MANUTENCAO,
    POLITICA_VIGENTE,
    RESOLVER_OCORRENCIA,
    PoliticaDeFuncoes,
    ServicoComControleDeFuncao,
)
from app.domain.tipos import EstadoCaminhao as E
from app.domain.tipos import FuncaoFuncionario as F
from app.domain.tipos import TipoRecurso
from tests.unit.domain.fabrica import uid


@pytest.fixture
def protegido(t):
    return ServicoComControleDeFuncao(t.servico)


def _sem_supervisao(t):
    return [t.recepcao, t.inspetor, t.operador]


class TestPoliticaVigente:
    def test_so_exige_o_que_ja_era_exigido(self):
        assert set(POLITICA_VIGENTE._exigidas) == {
            RESOLVER_OCORRENCIA,
            ALTERAR_MANUTENCAO,
            ALTERAR_INTERDICAO,
        }

    def test_supervisor_e_administrador_autorizados(self, t):
        for acao in (RESOLVER_OCORRENCIA, ALTERAR_MANUTENCAO, ALTERAR_INTERDICAO):
            assert POLITICA_VIGENTE.autoriza(acao, t.supervisor)
            assert POLITICA_VIGENTE.autoriza(acao, t.administrador)

    def test_demais_funcoes_recusadas(self, t):
        for acao in (RESOLVER_OCORRENCIA, ALTERAR_MANUTENCAO, ALTERAR_INTERDICAO):
            for quem in _sem_supervisao(t):
                assert not POLITICA_VIGENTE.autoriza(acao, quem)

    def test_acao_fora_da_politica_e_livre(self, t):
        assert POLITICA_VIGENTE.funcoes_de("cancelar") is None
        assert POLITICA_VIGENTE.autoriza("cancelar", t.recepcao)

    def test_politica_e_imutavel_por_fora(self):
        with pytest.raises(TypeError):
            POLITICA_VIGENTE._exigidas["x"] = frozenset()  # type: ignore[index]


class TestProxy:
    def test_resolver_ocorrencia_exige_supervisao(self, t, protegido):
        operacao = t.levar_a(t.chegar(), E.NO_PATIO)
        ocorrencia = t.servico.interromper(operacao, "Fila", t.operador, t.ctx(5))
        for quem in _sem_supervisao(t):
            erro = t.exigir_recusa_sem_efeito(
                lambda q=quem: protegido.resolver_ocorrencia(operacao, ocorrencia.id, q, t.ctx(6)),
                ErroDePermissao,
            )
            assert erro.codigo == "PERMISSAO_NEGADA"
            assert erro.mensagem == "Ação reservada à supervisão ou administração."
        assert ocorrencia.aberta
        protegido.resolver_ocorrencia(operacao, ocorrencia.id, t.supervisor, t.ctx(7))
        assert not ocorrencia.aberta

    def test_manutencao_exige_supervisao(self, t, protegido):
        for quem in _sem_supervisao(t):
            t.exigir_recusa_sem_efeito(
                lambda q=quem: protegido.alterar_manutencao(
                    TipoRecurso.DOCA, t.doca_comum.id, True, q
                ),
                ErroDePermissao,
            )
        protegido.alterar_manutencao(TipoRecurso.DOCA, t.doca_comum.id, True, t.administrador)
        assert not t.doca_comum.livre

    def test_interdicao_exige_supervisao(self, t, protegido):
        t.exigir_recusa_sem_efeito(
            lambda: protegido.alterar_interdicao(t.area_comum.id, True, t.operador, "x"),
            ErroDePermissao,
        )
        assert protegido.alterar_interdicao(t.area_comum.id, True, t.supervisor, "x").interditada

    def test_a_permissao_e_verificada_antes_das_demais_regras(self, t, protegido):
        """Mesmo com recurso inexistente, quem não é supervisão recebe a recusa de permissão."""
        with pytest.raises(ErroDePermissao):
            protegido.alterar_manutencao(TipoRecurso.DOCA, uid(999), True, t.recepcao)

    def test_demais_acoes_sao_delegadas_sem_restricao(self, t, protegido):
        modelo = t.chegar()
        operacao = protegido.criar_operacao(
            modelo.caminhao,
            modelo.motorista,
            modelo.carga,
            modelo.tipo,
            t.recepcao,
            t.ctx(1),
            documentacao_regular=True,
        )
        protegido.autorizar_entrada(operacao, t.vaga_comum.id, t.recepcao, t.ctx(2))
        assert protegido.iniciar_operacao(operacao, t.operador, t.ctx(3)).iniciada
        assert protegido.previa_alocacao(operacao).completa

    def test_a_regra_de_inicio_continua_valendo_pelo_proxy(self, t, protegido):
        operacao = t.levar_a(t.chegar(), E.NO_PATIO)
        t.exigir_recusa_sem_efeito(
            lambda: protegido.iniciar_operacao(operacao, t.recepcao, t.ctx(3))
        )

    def test_atributo_inexistente_continua_inexistente(self, protegido):
        with pytest.raises(AttributeError):
            protegido.nao_existe  # noqa: B018
        with pytest.raises(AttributeError):
            protegido._privado  # noqa: B018


class TestPoliticaPersonalizada:
    def test_acrescentar_uma_regra_nao_exige_mexer_no_servico(self, t):
        """Quando a D4 for decidida, basta acrescentar linhas à política."""
        politica = PoliticaDeFuncoes({"cancelar": {F.SUPERVISOR}})
        assert politica.autoriza("cancelar", t.supervisor)
        assert not politica.autoriza("cancelar", t.administrador)
        assert politica.autoriza("outra", t.recepcao)
