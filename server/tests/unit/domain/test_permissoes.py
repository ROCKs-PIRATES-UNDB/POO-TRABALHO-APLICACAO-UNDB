"""Proxy de controle de função (permissoes.py)."""

from __future__ import annotations

import inspect
import re

import pytest

from app.domain import permissoes
from app.domain.erros import ErroDePermissao
from app.domain.permissoes import (
    ALTERAR_INTERDICAO,
    ALTERAR_MANUTENCAO,
    POLITICA_VIGENTE,
    RESOLVER_OCORRENCIA,
    SUPERVISAO,
    PoliticaDeFuncoes,
    ServicoComControleDeFuncao,
)
from app.domain.servico import ServicoDominioTerminal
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
        operacao = t.triagem.criar_operacao(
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


def _publicos(tipo) -> dict[str, inspect.Signature]:
    return {
        nome: inspect.signature(membro)
        for nome, membro in inspect.getmembers(tipo, inspect.isfunction)
        if not nome.startswith("_")
    }


class TestInterfaceDoProxy:
    def test_nao_ha_delegacao_generica(self):
        """Sem ``__getattr__``: nenhuma ação passa pelo proxy sem estar declarada nele."""
        assert "__getattr__" not in vars(ServicoComControleDeFuncao)

    def test_tem_exatamente_os_metodos_publicos_do_servico_com_a_mesma_assinatura(self):
        doproxy, doservico = (
            _publicos(ServicoComControleDeFuncao),
            _publicos(ServicoDominioTerminal),
        )
        assert set(doproxy) == set(doservico)
        diferentes = {n for n in doproxy if doproxy[n] != doservico[n]}
        assert not diferentes, f"assinaturas diferentes: {sorted(diferentes)}"

    def test_nao_usa_any_nas_assinaturas(self):
        for nome, assinatura in _publicos(ServicoComControleDeFuncao).items():
            assert "Any" not in str(assinatura), nome
        assert not re.search(r"\bAny\b", inspect.getsource(permissoes))

    def test_a_politica_vigente_nao_ganhou_linhas(self):
        """O proxy pergunta por toda ação, mas só três têm função exigida (D4 segue aberta)."""
        assert dict(POLITICA_VIGENTE._exigidas) == {
            RESOLVER_OCORRENCIA: SUPERVISAO,
            ALTERAR_MANUTENCAO: SUPERVISAO,
            ALTERAR_INTERDICAO: SUPERVISAO,
        }

    def test_toda_acao_com_responsavel_pergunta_a_politica_com_o_nome_do_metodo(self, t):
        perguntas: list[str] = []

        class Espia(PoliticaDeFuncoes):
            def verificar(self, acao, funcionario):
                perguntas.append(acao)

        proxy = ServicoComControleDeFuncao(t.servico, Espia({}))
        op = t.levar_a(t.chegar(), E.NO_PATIO)
        proxy.iniciar_operacao(op, t.operador, t.ctx(10))
        proxy.interromper(op, "Chuva", t.operador, t.ctx(20))
        proxy.cancelar(op, "Desistência", t.supervisor, t.ctx(30))
        proxy.liberar_caminhao(op, t.recepcao, t.ctx(40))
        outra = t.chegar()
        proxy.autorizar_entrada(outra, t.vaga_comum.id, t.recepcao, t.ctx(5))
        em_op = t.levar_a(t.chegar(), E.EM_OPERACAO)
        proxy.finalizar_operacao(em_op, t.operador, t.ctx(50))
        ocorrencia = proxy.interromper(outra, "Fila", t.operador, t.ctx(6))
        proxy.resolver_ocorrencia(outra, ocorrencia.id, t.supervisor, t.ctx(7))
        proxy.alterar_manutencao(TipoRecurso.DOCA, t.doca_comum.id, True, t.supervisor)
        proxy.alterar_interdicao(t.area_fria.id, True, t.supervisor, "x")
        assert set(perguntas) == {
            "iniciar_operacao",
            "interromper",
            "cancelar",
            "liberar_caminhao",
            "autorizar_entrada",
            "finalizar_operacao",
            RESOLVER_OCORRENCIA,
            ALTERAR_MANUTENCAO,
            ALTERAR_INTERDICAO,
        }

    def test_acao_livre_hoje_passa_a_exigir_so_com_uma_linha_na_politica(self, t):
        politica = PoliticaDeFuncoes({"cancelar": {F.SUPERVISOR}})
        proxy = ServicoComControleDeFuncao(t.servico, politica)
        op = t.chegar()
        t.exigir_recusa_sem_efeito(
            lambda: proxy.cancelar(op, "Desistência", t.recepcao, t.ctx(5)), ErroDePermissao
        )
        proxy.cancelar(op, "Desistência", t.supervisor, t.ctx(6))
        assert op.cancelada

    def test_consultas_delegam(self, t, protegido):
        op = t.levar_a(t.chegar(), E.NO_PATIO)
        assert protegido.previa_alocacao(op).completa
        assert [i.operacao.id for i in protegido.ordenar_fila([op], t.ctx(5).instante)] == [op.id]


class TestPoliticaPersonalizada:
    def test_acrescentar_uma_regra_nao_exige_mexer_no_servico(self, t):
        """Quando a D4 for decidida, basta acrescentar linhas à política."""
        politica = PoliticaDeFuncoes({"cancelar": {F.SUPERVISOR}})
        assert politica.autoriza("cancelar", t.supervisor)
        assert not politica.autoriza("cancelar", t.administrador)
        assert politica.autoriza("outra", t.recepcao)
