"""B5 · validação da documentação, no PostgreSQL real."""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import text

from app.application.casos_de_uso import (
    ComandoValidarDocumentacao,
    ConsultarOperacao,
    ValidarDocumentacao,
)
from app.domain.erros import ErroDeDominio, NaoEncontrado
from app.domain.tipos import EstadoCaminhao as E
from tests.integration.apoio_b4 import consultar, montar_terminal
from tests.integration.apoio_b5 import contar, estado_da_operacao, preparar, relogio


def _validar(fabrica, op_id, regular, responsavel_id):
    return ValidarDocumentacao(fabrica, relogio()).executar(
        ComandoValidarDocumentacao(op_id, regular, responsavel_id)
    )


def _terminal_com(estado_inicial: dict, fabrica):
    t = montar_terminal()
    op = t.chegar(**estado_inicial)
    preparar(fabrica, t)
    return t, op


class TestDocumentacaoRegular:
    def test_regular_libera_a_etapa_seguinte_e_persiste(self, fabrica, engine):
        t, op = _terminal_com({"documentacao_regular": False}, fabrica)
        assert estado_da_operacao(engine, op.id) == ("AGUARDANDO_DOCUMENTACAO", 1)

        visao = _validar(fabrica, op.id, True, t.recepcao.id)

        assert visao.operacao.estado is E.AGUARDANDO_ENTRADA
        estado, versao = estado_da_operacao(engine, op.id)
        assert (estado, versao) == ("AGUARDANDO_ENTRADA", 2)
        assert consultar(engine, "SELECT documentacao_regular FROM operacao") == [(True,)]
        tipos = {r[0] for r in consultar(engine, "SELECT tipo::text FROM historico_evento")}
        assert tipos == {"CHEGADA", "DOCUMENTACAO", "MUDANCA_ESTADO"}

    def test_reabrindo_o_estado_e_o_confirmado(self, fabrica):
        t, op = _terminal_com({"documentacao_regular": False}, fabrica)
        _validar(fabrica, op.id, True, t.recepcao.id)
        assert ConsultarOperacao(fabrica).executar(op.id).operacao.estado is E.AGUARDANDO_ENTRADA


class TestDocumentacaoIrregular:
    def test_irregular_abre_ocorrencia_e_mantem_a_etapa(self, fabrica, engine):
        t, op = _terminal_com({"documentacao_regular": False}, fabrica)

        visao = _validar(fabrica, op.id, False, t.recepcao.id)

        assert visao.operacao.estado is E.AGUARDANDO_DOCUMENTACAO
        assert estado_da_operacao(engine, op.id)[0] == "AGUARDANDO_DOCUMENTACAO"
        assert consultar(engine, "SELECT tipo::text FROM ocorrencia") == [
            ("DOCUMENTACAO_IRREGULAR",)
        ]
        assert len(visao.operacao.ocorrencias) == 1

    def test_corrigida_depois_segue_adiante(self, fabrica, engine):
        t, op = _terminal_com({"documentacao_regular": False}, fabrica)
        _validar(fabrica, op.id, False, t.recepcao.id)

        visao = _validar(fabrica, op.id, True, t.recepcao.id)

        assert visao.operacao.estado is E.AGUARDANDO_ENTRADA
        assert contar(engine, "ocorrencia") == 1  # a ocorrência aberta antes continua registrada


class TestRecusas:
    @pytest.mark.parametrize(
        "etapa", [E.AGUARDANDO_ENTRADA, E.NO_PATIO], ids=["ja validada", "ja no patio"]
    )
    def test_fora_da_etapa_e_recusada_sem_efeito(self, fabrica, engine, etapa):
        t = montar_terminal()
        op = t.levar_a(t.chegar(), etapa)
        preparar(fabrica, t)
        antes = estado_da_operacao(engine, op.id)
        eventos = contar(engine, "historico_evento")

        with pytest.raises(ErroDeDominio, match="só pode ser validada na triagem"):
            _validar(fabrica, op.id, True, t.recepcao.id)

        assert estado_da_operacao(engine, op.id) == antes
        assert contar(engine, "historico_evento") == eventos
        assert contar(engine, "ocorrencia") == 0

    def test_operacao_inexistente(self, fabrica):
        t = preparar(fabrica)
        with pytest.raises(NaoEncontrado):
            _validar(fabrica, uuid4(), True, t.recepcao.id)

    def test_responsavel_inexistente_nao_altera_nada(self, fabrica, engine):
        t, op = _terminal_com({"documentacao_regular": False}, fabrica)
        with pytest.raises(NaoEncontrado):
            _validar(fabrica, op.id, True, uuid4())
        assert estado_da_operacao(engine, op.id) == ("AGUARDANDO_DOCUMENTACAO", 1)


class TestOcorrenciaDeDocumentacaoSemDuplicidade:
    """D2: o mesmo problema não resolvido não vira duas ocorrências; as tentativas ficam no
    histórico (append-only); resolvido o problema, um novo abre outra ocorrência."""

    def test_verificacao_irregular_repetida_mantem_uma_ocorrencia_e_registra_as_tentativas(
        self, fabrica, engine
    ):
        t, op = _terminal_com({"documentacao_regular": False}, fabrica)
        for _ in range(3):
            _validar(fabrica, op.id, False, t.recepcao.id)

        assert contar(engine, "ocorrencia", "tipo = 'DOCUMENTACAO_IRREGULAR'") == 1
        assert contar(engine, "historico_evento", "tipo = 'DOCUMENTACAO'") == 3
        assert contar(engine, "historico_evento", "tipo = 'OCORRENCIA'") == 1

    def test_depois_de_resolvida_uma_nova_irregularidade_abre_outra(self, fabrica, engine):
        t, op = _terminal_com({"documentacao_regular": False}, fabrica)
        _validar(fabrica, op.id, False, t.recepcao.id)
        with engine.begin() as con:  # a resolução é da B7; aqui só se simula o resultado dela
            con.execute(
                text(
                    "UPDATE ocorrencia SET estado = 'RESOLVIDA', resolvida_em = now(),"
                    " resolvida_por = :f WHERE operacao_id = :o"
                ),
                {"f": t.supervisor.id, "o": op.id},
            )
        _validar(fabrica, op.id, False, t.recepcao.id)
        assert contar(engine, "ocorrencia", "tipo = 'DOCUMENTACAO_IRREGULAR'") == 2
        assert contar(engine, "ocorrencia", "estado = 'ABERTA'") == 1
