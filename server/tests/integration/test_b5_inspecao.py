"""B5 · registro da inspeção, no PostgreSQL real."""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.application.casos_de_uso import (
    ComandoRegistrarInspecao,
    ConsultarOperacao,
    RegistrarInspecao,
)
from app.domain.erros import ErroDeDominio, NaoEncontrado
from app.domain.tipos import EstadoCaminhao as E
from tests.integration.apoio_b4 import consultar, montar_terminal
from tests.integration.apoio_b5 import contar, estado_da_operacao, preparar, relogio


def _inspecionar(fabrica, op_id, resultado, aprovada, responsavel_id):
    return RegistrarInspecao(fabrica, relogio()).executar(
        ComandoRegistrarInspecao(op_id, resultado, aprovada, responsavel_id)
    )


def _em_inspecao(fabrica):
    t = montar_terminal()
    op = t.chegar(exige_inspecao=True)
    preparar(fabrica, t)
    assert op.estado is E.AGUARDANDO_INSPECAO
    return t, op


class TestInspecaoAprovada:
    def test_aprovada_vai_para_aguardando_entrada_e_grava_a_inspecao(self, fabrica, engine):
        t, op = _em_inspecao(fabrica)

        visao = _inspecionar(fabrica, op.id, "Sem avarias", True, t.inspetor.id)

        assert visao.operacao.estado is E.AGUARDANDO_ENTRADA
        assert estado_da_operacao(engine, op.id) == ("AGUARDANDO_ENTRADA", 2)
        assert consultar(engine, "SELECT resultado, aprovado, realizada_em FROM inspecao") == [
            ("Sem avarias", True, relogio().agora())
        ]

    def test_reabrindo_a_inspecao_esta_na_operacao(self, fabrica):
        t, op = _em_inspecao(fabrica)
        _inspecionar(fabrica, op.id, "Sem avarias", True, t.inspetor.id)

        lida = ConsultarOperacao(fabrica).executar(op.id).operacao

        assert [i.resultado for i in lida.inspecoes] == ["Sem avarias"]
        assert lida.inspecoes[0].aprovado is True


class TestInspecaoReprovada:
    def test_reprovada_permanece_em_inspecao_e_registra_quem_reprovou(self, fabrica, engine):
        """D1: reprovação não é irregularidade documental; fica no histórico e barra a entrada."""
        t, op = _em_inspecao(fabrica)

        visao = _inspecionar(fabrica, op.id, "Lacre rompido", False, t.inspetor.id)

        assert visao.operacao.estado is E.AGUARDANDO_INSPECAO
        assert estado_da_operacao(engine, op.id)[0] == "AGUARDANDO_INSPECAO"
        assert consultar(engine, "SELECT aprovado, responsavel_id FROM inspecao") == [
            (False, t.inspetor.id)
        ]
        assert contar(engine, "ocorrencia") == 0

    def test_depois_de_reprovada_nao_ha_caminho_para_a_entrada(self, fabrica, engine):
        from app.application.casos_de_uso import (
            AutorizarEntrada,
            ComandoAutorizarEntrada,
            ComandoValidarDocumentacao,
            ValidarDocumentacao,
        )

        t, op = _em_inspecao(fabrica)
        _inspecionar(fabrica, op.id, "Lacre rompido", False, t.inspetor.id)

        with pytest.raises(ErroDeDominio):  # entrada direta
            AutorizarEntrada(fabrica, relogio()).executar(
                ComandoAutorizarEntrada(op.id, t.vaga_comum.id, t.recepcao.id)
            )
        with pytest.raises(ErroDeDominio):  # atalho pela documentação
            ValidarDocumentacao(fabrica, relogio()).executar(
                ComandoValidarDocumentacao(op.id, True, t.recepcao.id)
            )
        assert estado_da_operacao(engine, op.id)[0] == "AGUARDANDO_INSPECAO"
        assert contar(engine, "alocacao") == 0

    def test_reinspecao_aprovada_libera_e_preserva_o_historico(self, fabrica, engine):
        t, op = _em_inspecao(fabrica)
        _inspecionar(fabrica, op.id, "Lacre rompido", False, t.inspetor.id)

        visao = _inspecionar(fabrica, op.id, "Lacre trocado", True, t.inspetor.id)

        assert visao.operacao.estado is E.AGUARDANDO_ENTRADA
        assert [
            r[0] for r in consultar(engine, "SELECT aprovado FROM inspecao ORDER BY ordem")
        ] == [
            False,
            True,
        ]

    def test_documentacao_regular_com_inspecao_obrigatoria_vai_para_a_inspecao(
        self, fabrica, engine
    ):
        from app.application.casos_de_uso import ComandoValidarDocumentacao, ValidarDocumentacao

        t = montar_terminal()
        op = t.chegar(documentacao_regular=False, exige_inspecao=True)
        preparar(fabrica, t)

        visao = ValidarDocumentacao(fabrica, relogio()).executar(
            ComandoValidarDocumentacao(op.id, True, t.recepcao.id)
        )

        assert visao.operacao.estado is E.AGUARDANDO_INSPECAO
        assert estado_da_operacao(engine, op.id)[0] == "AGUARDANDO_INSPECAO"


class TestRecusas:
    def test_resultado_em_branco_nao_grava_nada(self, fabrica, engine):
        t, op = _em_inspecao(fabrica)
        with pytest.raises(ErroDeDominio, match="Informe o resultado"):
            _inspecionar(fabrica, op.id, "   ", True, t.inspetor.id)
        assert estado_da_operacao(engine, op.id) == ("AGUARDANDO_INSPECAO", 1)
        assert contar(engine, "inspecao") == 0

    @pytest.mark.parametrize("etapa", [E.AGUARDANDO_ENTRADA, E.NO_PATIO])
    def test_fora_da_etapa_e_recusada_sem_efeito(self, fabrica, engine, etapa):
        t = montar_terminal()
        op = t.levar_a(t.chegar(), etapa)
        preparar(fabrica, t)
        antes = estado_da_operacao(engine, op.id)

        with pytest.raises(ErroDeDominio, match="não está aguardando inspeção"):
            _inspecionar(fabrica, op.id, "ok", True, t.inspetor.id)

        assert estado_da_operacao(engine, op.id) == antes
        assert contar(engine, "inspecao") == 0

    def test_operacao_inexistente(self, fabrica):
        t = preparar(fabrica)
        with pytest.raises(NaoEncontrado):
            _inspecionar(fabrica, uuid4(), "ok", True, t.inspetor.id)
