"""Proxy de controle de função (permissoes.py)."""

from __future__ import annotations

import inspect
import re

import pytest

from app.domain import permissoes
from app.domain.cadastro import Funcionario
from app.domain.erros import ErroDePermissao
from app.domain.permissoes import (
    ADICIONAR_DOCAS,
    ADICIONAR_EQUIPAMENTOS,
    ADICIONAR_VAGAS,
    ALTERAR_INTERDICAO,
    ALTERAR_MANUTENCAO,
    AUTORIZAR_ENTRADA,
    CANCELAR,
    DESATIVAR_RECURSO,
    FINALIZAR_OPERACAO,
    GERENCIAR_FUNCIONARIOS,
    INICIAR_OPERACAO,
    INTERROMPER,
    LIBERAR_CAMINHAO,
    POLITICA_VIGENTE,
    REGISTRAR_CHEGADA,
    REGISTRAR_INSPECAO,
    REGISTRAR_OCORRENCIA,
    RESOLVER_OCORRENCIA,
    SUPERVISAO,
    VALIDAR_DOCUMENTACAO,
    PoliticaDeFuncoes,
    ServicoComControleDeFuncao,
    ServicoDeTriagemComControleDeFuncao,
)
from app.domain.servico import ServicoDominioTerminal
from app.domain.tipos import EstadoCaminhao as E
from app.domain.tipos import FuncaoFuncionario as F
from app.domain.tipos import TipoRecurso
from app.domain.triagem import ServicoDeTriagem
from tests.unit.domain.fabrica import uid


@pytest.fixture
def protegido(t):
    return ServicoComControleDeFuncao(t.servico)


def _sem_supervisao(t):
    return [t.recepcao, t.inspetor, t.operador]


REC, INS, OPE, SUP, ADM = F.RECEPCAO, F.INSPETOR, F.OPERADOR, F.SUPERVISOR, F.ADMINISTRADOR

# A matriz da D4-P, escrita de novo aqui de propósito: mudar a política sem mudar este teste falha.
MATRIZ_ESPERADA = {
    REGISTRAR_CHEGADA: {REC, SUP, ADM},
    VALIDAR_DOCUMENTACAO: {REC, SUP, ADM},
    REGISTRAR_INSPECAO: {INS, SUP, ADM},
    AUTORIZAR_ENTRADA: {REC, SUP, ADM},
    INICIAR_OPERACAO: {OPE},  # RF03: só o operador inicia
    INTERROMPER: {OPE, SUP, ADM},
    FINALIZAR_OPERACAO: {OPE, SUP, ADM},
    CANCELAR: {REC, SUP, ADM},
    LIBERAR_CAMINHAO: {REC, SUP, ADM},
    REGISTRAR_OCORRENCIA: {REC, INS, OPE, SUP, ADM},
    RESOLVER_OCORRENCIA: {SUP, ADM},
    ALTERAR_MANUTENCAO: {SUP, ADM},
    ALTERAR_INTERDICAO: {SUP, ADM},
    GERENCIAR_FUNCIONARIOS: {ADM},
    # RF10: só a administração mexe na capacidade do terminal
    ADICIONAR_VAGAS: {ADM},
    ADICIONAR_DOCAS: {ADM},
    ADICIONAR_EQUIPAMENTOS: {ADM},
    DESATIVAR_RECURSO: {ADM},
}


def _funcionario(funcao, ativo=True):
    return Funcionario(uid(900), "Fulano", funcao, ativo=ativo)


class TestMatrizDaD4P:
    def test_a_politica_e_exatamente_a_matriz_aprovada(self):
        assert {a: set(f) for a, f in POLITICA_VIGENTE._exigidas.items()} == MATRIZ_ESPERADA

    @pytest.mark.parametrize("acao", sorted(MATRIZ_ESPERADA))
    @pytest.mark.parametrize("funcao", list(F))
    def test_cada_funcao_so_faz_o_que_a_matriz_permite(self, acao, funcao):
        permitido = funcao in MATRIZ_ESPERADA[acao]
        assert POLITICA_VIGENTE.autoriza(acao, _funcionario(funcao)) is permitido
        if permitido:
            POLITICA_VIGENTE.verificar(acao, _funcionario(funcao))
        else:
            with pytest.raises(ErroDePermissao):
                POLITICA_VIGENTE.verificar(acao, _funcionario(funcao))

    @pytest.mark.parametrize("acao", sorted(MATRIZ_ESPERADA))
    @pytest.mark.parametrize("funcao", list(F))
    def test_funcionario_inativo_nao_faz_nada(self, acao, funcao):
        inativo = _funcionario(funcao, ativo=False)
        assert not POLITICA_VIGENTE.autoriza(acao, inativo)
        with pytest.raises(ErroDePermissao, match="inativo"):
            POLITICA_VIGENTE.verificar(acao, inativo)

    @pytest.mark.parametrize("funcao", list(F))
    def test_acao_fora_da_politica_e_negada_a_todos(self, funcao):
        """Falha fechada: ação sem linha não é livre."""
        assert POLITICA_VIGENTE.funcoes_de("acao_inventada") is None
        assert not POLITICA_VIGENTE.autoriza("acao_inventada", _funcionario(funcao))
        with pytest.raises(ErroDePermissao):
            POLITICA_VIGENTE.verificar("acao_inventada", _funcionario(funcao))

    def test_so_a_administracao_gerencia_funcionarios(self):
        assert POLITICA_VIGENTE.funcoes_de(GERENCIAR_FUNCIONARIOS) == {ADM}

    def test_supervisao_e_administracao_cobrem_tudo_o_que_as_demais_funcoes_fazem(self):
        # Exceções documentadas: funcionários e capacidade do terminal (RF10) só da ADM, e iniciar
        # operação (só OPERADOR, RF03).
        so_adm = {
            GERENCIAR_FUNCIONARIOS,
            ADICIONAR_VAGAS,
            ADICIONAR_DOCAS,
            ADICIONAR_EQUIPAMENTOS,
            DESATIVAR_RECURSO,
        }
        for acao, funcoes in MATRIZ_ESPERADA.items():
            if acao not in so_adm | {INICIAR_OPERACAO}:
                assert SUPERVISAO <= funcoes, acao

    def test_so_o_operador_inicia_operacao(self):
        assert POLITICA_VIGENTE.funcoes_de(INICIAR_OPERACAO) == {OPE}

    def test_recepcao_inspetor_e_operador_nao_ganham_nada_alem_do_seu_papel(self):
        assert POLITICA_VIGENTE.acoes_da_funcao(REC) == sorted(
            [REGISTRAR_CHEGADA, VALIDAR_DOCUMENTACAO, AUTORIZAR_ENTRADA, CANCELAR]
            + [LIBERAR_CAMINHAO, REGISTRAR_OCORRENCIA]
        )
        assert POLITICA_VIGENTE.acoes_da_funcao(INS) == sorted(
            [REGISTRAR_INSPECAO, REGISTRAR_OCORRENCIA]
        )
        assert POLITICA_VIGENTE.acoes_da_funcao(OPE) == sorted(
            [INICIAR_OPERACAO, INTERROMPER, FINALIZAR_OPERACAO, REGISTRAR_OCORRENCIA]
        )

    def test_a_mensagem_diz_supervisao_so_quando_a_acao_e_da_supervisao(self):
        with pytest.raises(ErroDePermissao) as so_supervisao:
            POLITICA_VIGENTE.verificar(RESOLVER_OCORRENCIA, _funcionario(OPE))
        assert so_supervisao.value.mensagem == "Ação reservada à supervisão ou administração."
        with pytest.raises(ErroDePermissao) as outra:
            POLITICA_VIGENTE.verificar(REGISTRAR_INSPECAO, _funcionario(REC))
        assert outra.value.mensagem == "Sua função não tem permissão para esta ação."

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

    def test_acoes_do_ciclo_de_vida_respeitam_a_funcao_pelo_proxy(self, t, protegido):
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

    def test_quem_nao_opera_nao_inicia_nem_com_a_regra_de_habilitacao_a_favor(self, t, protegido):
        operacao = t.levar_a(t.chegar(), E.NO_PATIO)
        for quem in (t.recepcao, t.inspetor, t.supervisor):
            t.exigir_recusa_sem_efeito(
                lambda q=quem: protegido.iniciar_operacao(operacao, q, t.ctx(3)), ErroDePermissao
            )
        assert operacao.estado is E.NO_PATIO

    def test_supervisor_nao_inicia_pelo_proxy_nem_pelo_dominio_sem_proxy(self, t, protegido):
        """A matriz (proxy) e o domínio dizem a mesma coisa: iniciar exige a função OPERADOR."""
        operacao = t.levar_a(t.chegar(), E.NO_PATIO)
        with pytest.raises(ErroDePermissao):
            protegido.iniciar_operacao(operacao, t.supervisor, t.ctx(3))
        t.exigir_recusa_sem_efeito(
            lambda: t.servico.iniciar_operacao(operacao, t.supervisor, t.ctx(3))
        )
        assert operacao.estado is E.NO_PATIO

    def test_a_regra_de_habilitacao_continua_valendo_pelo_proxy(self, t, protegido):
        """Função certa, habilitação errada: a recusa é a do alocador (RF03), não a da matriz."""
        operacao = t.levar_a(t.chegar(), E.NO_PATIO)
        t.exigir_recusa_sem_efeito(
            lambda: protegido.iniciar_operacao(operacao, t.operador_so_carga, t.ctx(3))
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

    def test_toda_acao_do_proxy_tem_linha_na_politica(self):
        """Ação sem linha é negada; então todo método com responsável precisa de uma."""
        com_responsavel = {
            n
            for n, a in _publicos(ServicoComControleDeFuncao).items()
            if "responsavel" in a.parameters or "operador" in a.parameters
        }
        assert com_responsavel <= POLITICA_VIGENTE.acoes, com_responsavel - POLITICA_VIGENTE.acoes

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

    def test_a_politica_injetada_substitui_a_vigente(self, t):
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
        assert not politica.autoriza("outra", t.recepcao)  # sem linha, negada


class TestProxyDaTriagem:
    @pytest.fixture
    def triagem(self):
        return ServicoDeTriagemComControleDeFuncao()

    def test_mesmos_metodos_publicos_e_mesmas_assinaturas_da_triagem(self):
        doproxy, dotriagem = (
            _publicos(ServicoDeTriagemComControleDeFuncao),
            _publicos(ServicoDeTriagem),
        )
        assert set(doproxy) == set(dotriagem)
        assert {n for n in doproxy if doproxy[n] != dotriagem[n]} == set()
        assert "__getattr__" not in vars(ServicoDeTriagemComControleDeFuncao)

    def test_chegada_so_com_funcao_autorizada(self, t, triagem):
        modelo = t.chegar()
        for quem in (t.inspetor, t.operador):
            with pytest.raises(ErroDePermissao):
                triagem.criar_operacao(
                    modelo.caminhao, modelo.motorista, modelo.carga, modelo.tipo, quem, t.ctx(1),
                    documentacao_regular=True,
                )  # fmt: skip
        operacao = triagem.criar_operacao(
            modelo.caminhao, modelo.motorista, modelo.carga, modelo.tipo, t.recepcao, t.ctx(1),
            documentacao_regular=True,
        )  # fmt: skip
        assert operacao.estado is E.AGUARDANDO_ENTRADA

    def test_documentacao_so_com_funcao_autorizada_e_nada_muda_na_recusa(self, t, triagem):
        operacao = t.chegar(documentacao_regular=False)
        for quem in (t.inspetor, t.operador):
            t.exigir_recusa_sem_efeito(
                lambda q=quem: triagem.validar_documentacao(operacao, True, q, t.ctx(1)),
                ErroDePermissao,
            )
        triagem.validar_documentacao(operacao, True, t.recepcao, t.ctx(2))
        assert operacao.estado is E.AGUARDANDO_ENTRADA

    def test_inspecao_so_do_inspetor_ou_da_supervisao(self, t, triagem):
        operacao = t.chegar(exige_inspecao=True)
        for quem in (t.recepcao, t.operador):
            t.exigir_recusa_sem_efeito(
                lambda q=quem: triagem.registrar_inspecao(operacao, "ok", True, q, t.ctx(1)),
                ErroDePermissao,
            )
        triagem.registrar_inspecao(operacao, "ok", True, t.inspetor, t.ctx(2))
        assert operacao.estado is E.AGUARDANDO_ENTRADA

    def test_inspetor_inativo_nao_inspeciona(self, t, triagem):
        operacao = t.chegar(exige_inspecao=True)
        inativo = Funcionario(t.inspetor.id, t.inspetor.nome, t.inspetor.funcao, ativo=False)
        t.exigir_recusa_sem_efeito(
            lambda: triagem.registrar_inspecao(operacao, "ok", True, inativo, t.ctx(1)),
            ErroDePermissao,
        )

    def test_a_triagem_pergunta_a_politica_com_os_nomes_das_acoes(self, t):
        perguntas: list[str] = []

        class Espia(PoliticaDeFuncoes):
            def verificar(self, acao, funcionario):
                perguntas.append(acao)

        triagem = ServicoDeTriagemComControleDeFuncao(politica=Espia({}))
        modelo = t.chegar(exige_inspecao=True, documentacao_regular=False)
        triagem.criar_operacao(
            modelo.caminhao, modelo.motorista, modelo.carga, modelo.tipo, t.recepcao, t.ctx(1),
            documentacao_regular=False, exige_inspecao=True,
        )  # fmt: skip
        triagem.validar_documentacao(modelo, True, t.recepcao, t.ctx(2))
        triagem.registrar_inspecao(modelo, "ok", True, t.inspetor, t.ctx(3))
        assert perguntas == [REGISTRAR_CHEGADA, VALIDAR_DOCUMENTACAO, REGISTRAR_INSPECAO]
