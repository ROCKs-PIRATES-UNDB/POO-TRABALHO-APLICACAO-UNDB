"""Chegada, documentação e inspeção (RF01, RF02, RF05)."""

from __future__ import annotations

import pytest

from app.domain.erros import ErroDeDominio, ErroDeValidacao
from app.domain.tipos import EstadoCaminhao as E
from app.domain.tipos import EstadoOcorrencia, TipoEvento, TipoOcorrencia, TipoOperacao
from tests.unit.domain.fabrica import T0


class TestChegada:
    def test_documentacao_irregular_vai_para_triagem(self, t):
        assert t.chegar(documentacao_regular=False).estado is E.AGUARDANDO_DOCUMENTACAO

    def test_regular_com_inspecao_vai_para_inspecao(self, t):
        assert t.chegar(exige_inspecao=True).estado is E.AGUARDANDO_INSPECAO

    def test_regular_sem_inspecao_aguarda_entrada(self, t):
        assert t.chegar().estado is E.AGUARDANDO_ENTRADA

    def test_irregular_tem_prioridade_sobre_inspecao(self, t):
        operacao = t.chegar(documentacao_regular=False, exige_inspecao=True)
        assert operacao.estado is E.AGUARDANDO_DOCUMENTACAO and operacao.exige_inspecao

    def test_grava_evento_de_chegada_com_instante_e_responsavel(self, t):
        operacao = t.chegar(minutos=7)
        (evento,) = operacao.historico
        assert evento.tipo is TipoEvento.CHEGADA
        assert evento.responsavel_id == t.recepcao.id
        assert evento.ocorrido_em == operacao.chegada_em
        assert operacao.chegada_em.minute == 7

    def test_chegada_nao_reserva_recurso(self, t):
        t.chegar()
        assert all(v.livre for v in t.recursos.vagas)

    def test_operacao_nasce_sem_inicio_e_sem_cancelamento(self, t):
        operacao = t.chegar()
        assert operacao.iniciada_em is None and operacao.finalizada_em is None
        assert not operacao.cancelada and operacao.interrupcao_atual is None

    def test_acoes_permitidas_na_chegada(self, t):
        assert [a.value for a in t.chegar().acoes_permitidas] == ["yard-entry", "cancel"]

    def test_data_de_chegada_e_sempre_com_fuso(self, t):
        assert t.chegar().chegada_em.utcoffset().total_seconds() == 0


class TestDocumentacao:
    def test_regular_libera_para_entrada(self, t):
        operacao = t.chegar(documentacao_regular=False)
        assert t.triagem.validar_documentacao(operacao, True, t.recepcao, t.ctx(1)) is None
        assert operacao.estado is E.AGUARDANDO_ENTRADA and operacao.documentacao_regular
        assert t.eventos(operacao) == ["CHEGADA", "MUDANCA_ESTADO"]

    def test_irregular_abre_ocorrencia_e_mantem_a_etapa(self, t):
        operacao = t.chegar(documentacao_regular=False)
        ocorrencia = t.triagem.validar_documentacao(operacao, False, t.recepcao, t.ctx(1))
        assert operacao.estado is E.AGUARDANDO_DOCUMENTACAO
        assert ocorrencia.tipo is TipoOcorrencia.DOCUMENTACAO_IRREGULAR
        assert ocorrencia.descricao == "Documentação irregular na chegada."
        assert ocorrencia.estado is EstadoOcorrencia.ABERTA
        assert ocorrencia.operacao_id == operacao.id
        assert t.eventos(operacao) == ["CHEGADA", "OCORRENCIA"]

    @pytest.mark.parametrize(
        "estado", [E.AGUARDANDO_INSPECAO, E.AGUARDANDO_ENTRADA, E.NO_PATIO, E.FINALIZADO]
    )
    def test_so_na_triagem(self, t, estado):
        operacao = t.levar_a(t.chegar(exige_inspecao=estado is E.AGUARDANDO_INSPECAO), estado)
        erro = t.exigir_recusa_sem_efeito(
            lambda: t.triagem.validar_documentacao(operacao, True, t.recepcao, t.ctx(1))
        )
        assert erro.mensagem == "Documentação só pode ser validada na triagem."

    def test_irregular_repetida_gera_uma_ocorrencia_por_tentativa(self, t):
        """B-04: comportamento do original e do Front, mantido e registrado como pendente."""
        operacao = t.chegar(documentacao_regular=False)
        for _ in range(2):
            t.triagem.validar_documentacao(operacao, False, t.recepcao, t.ctx(1))
        assert len(operacao.ocorrencias) == 2


class TestInspecao:
    def test_aprovada_libera_para_entrada(self, t):
        operacao = t.chegar(exige_inspecao=True)
        inspecao = t.triagem.registrar_inspecao(operacao, " Lacre ok ", True, t.inspetor, t.ctx(2))
        assert operacao.estado is E.AGUARDANDO_ENTRADA
        assert inspecao.aprovado and inspecao.resultado == "Lacre ok"
        assert inspecao.responsavel_id == t.inspetor.id
        assert operacao.inspecoes == (inspecao,)
        assert t.eventos(operacao) == ["CHEGADA", "INSPECAO", "MUDANCA_ESTADO"]

    def test_reprovada_volta_para_documentacao(self, t):
        operacao = t.chegar(exige_inspecao=True)
        inspecao = t.triagem.registrar_inspecao(
            operacao, "Lacre violado", False, t.inspetor, t.ctx(2)
        )
        assert operacao.estado is E.AGUARDANDO_DOCUMENTACAO and not inspecao.aprovado

    def test_depois_de_reprovada_a_documentacao_regular_libera_a_entrada(self, t):
        operacao = t.chegar(exige_inspecao=True)
        t.triagem.registrar_inspecao(operacao, "Reprovada", False, t.inspetor, t.ctx(2))
        t.triagem.validar_documentacao(operacao, True, t.recepcao, t.ctx(3))
        assert operacao.estado is E.AGUARDANDO_ENTRADA

    @pytest.mark.parametrize("resultado", ["", "   ", None])
    def test_resultado_e_obrigatorio_e_nada_muda(self, t, resultado):
        operacao = t.chegar(exige_inspecao=True)
        erro = t.exigir_recusa_sem_efeito(
            lambda: t.triagem.registrar_inspecao(operacao, resultado, True, t.inspetor, t.ctx(2))
        )
        assert erro.mensagem == "Informe o resultado da inspeção."

    @pytest.mark.parametrize(
        "estado", [E.AGUARDANDO_ENTRADA, E.NO_PATIO, E.AGUARDANDO_DOCUMENTACAO]
    )
    def test_so_em_aguardando_inspecao(self, t, estado):
        operacao = t.levar_a(
            t.chegar(documentacao_regular=estado is not E.AGUARDANDO_DOCUMENTACAO), estado
        )
        erro = t.exigir_recusa_sem_efeito(
            lambda: t.triagem.registrar_inspecao(operacao, "ok", True, t.inspetor, t.ctx(2))
        )
        assert erro.mensagem == "Caminhão não está aguardando inspeção."


class TestOcorrenciaComoRegistro:
    def test_descricao_obrigatoria(self, t):
        operacao = t.chegar()
        with pytest.raises(ErroDeValidacao, match="descrição"):
            operacao.registrar_ocorrencia(TipoOcorrencia.ACIDENTE, "  ", t.ctx(1))
        assert len(operacao.ocorrencias) == 0 and len(operacao.historico) == 1

    def test_recurso_exige_tipo_e_id_juntos(self, t):
        from app.domain.tipos import TipoRecurso

        operacao = t.chegar()
        with pytest.raises(ErroDeValidacao, match="juntos"):
            operacao.registrar_ocorrencia(
                TipoOcorrencia.ACIDENTE, "Batida", t.ctx(1), recurso_tipo=TipoRecurso.VAGA
            )
        assert len(operacao.ocorrencias) == 0 and len(operacao.historico) == 1

    def test_padroes_de_severidade_e_impacto(self, t):
        operacao = t.chegar()
        ocorrencia = operacao.registrar_ocorrencia(TipoOcorrencia.ACIDENTE, "Batida", t.ctx(1))
        assert ocorrencia.severidade.value == "media" and ocorrencia.impacto.value == "operacao"
        assert ocorrencia.criada_em == T0.replace(minute=1)


def test_ocorrencia_inexistente(t):
    operacao = t.chegar()
    with pytest.raises(ErroDeDominio, match="não encontrada"):
        operacao.ocorrencia(t.ctx().novo_id())


def _etapa(operacao) -> E:
    return operacao.estado


class TestTriagemIndependente:
    """M-03: a triagem não precisa de ``Recursos`` (nem do serviço que os coordena)."""

    def test_o_servico_de_triagem_nao_recebe_recursos(self):
        from app.domain.triagem import ServicoDeTriagem

        assert ServicoDeTriagem.__init__ is object.__init__  # sem estado nem dependências
        ServicoDeTriagem()  # sem argumentos

    def test_o_modulo_nao_importa_recursos_alocacao_nem_o_servico_de_recursos(self):
        import ast
        from pathlib import Path

        import app.domain.triagem as modulo

        arvore = ast.parse(Path(modulo.__file__).read_text(encoding="utf-8"))
        importados = {
            no.module for no in ast.walk(arvore) if isinstance(no, ast.ImportFrom) and no.module
        }
        proibidos = {"app.domain.recursos", "app.domain.alocacao", "app.domain.servico"}
        assert not importados & proibidos

    def test_triagem_completa_sem_nenhum_recurso(self, t):
        from app.domain.triagem import ServicoDeTriagem

        triagem = ServicoDeTriagem()
        modelo = t.chegar()
        com_inspecao = triagem.criar_operacao(
            modelo.caminhao,
            modelo.motorista,
            modelo.carga,
            TipoOperacao.DESCARGA,
            t.recepcao,
            t.ctx(1),
            documentacao_regular=True,
            exige_inspecao=True,
        )
        assert _etapa(com_inspecao) is E.AGUARDANDO_INSPECAO
        triagem.registrar_inspecao(com_inspecao, "Lacre ok", True, t.inspetor, t.ctx(2))
        assert _etapa(com_inspecao) is E.AGUARDANDO_ENTRADA
        irregular = triagem.criar_operacao(
            modelo.caminhao,
            modelo.motorista,
            modelo.carga,
            TipoOperacao.CARGA,
            t.recepcao,
            t.ctx(3),
            documentacao_regular=False,
        )
        assert _etapa(irregular) is E.AGUARDANDO_DOCUMENTACAO
        triagem.validar_documentacao(irregular, True, t.recepcao, t.ctx(4))
        assert _etapa(irregular) is E.AGUARDANDO_ENTRADA

    def test_o_servico_de_recursos_nao_faz_mais_triagem(self):
        from app.domain.servico import ServicoDominioTerminal

        for nome in ("criar_operacao", "validar_documentacao", "registrar_inspecao"):
            assert not hasattr(ServicoDominioTerminal, nome)
