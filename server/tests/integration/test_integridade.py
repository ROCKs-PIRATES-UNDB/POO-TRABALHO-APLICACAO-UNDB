"""CHECKs e chaves compostas de operação, ocorrência, interrupção, política e área.

Onde o domínio já tem a mesma regra, o teste de paridade compara as duas respostas (domínio e
banco) para TODAS as combinações, em vez de repetir exemplos escolhidos à mão.
"""

from __future__ import annotations

from datetime import timedelta
from itertools import chain, combinations

import pytest
from sqlalchemy import text

from app.domain.cadastro import Carga
from app.domain.erros import ErroDeValidacao
from app.domain.tipos import (
    CaracteristicaCarga,
    EstadoOcorrencia,
    TipoOperacao,
)
from app.domain.tipos import (
    EstadoCaminhao as E,
)
from tests.integration.cenario import T0, aceita, nova_id, violacao


def _subconjuntos(itens):
    return chain.from_iterable(combinations(itens, n) for n in range(len(itens) + 1))


FECHAR_INTERRUPCAO = text(
    "UPDATE interrupcao SET encerrada_em = :t, desfecho = 'RETOMADA' WHERE ocorrencia_id = :i"
)


class TestCargaParidadeComODominio:
    @pytest.mark.parametrize(
        "caracteristicas",
        [list(s) for s in _subconjuntos(list(CaracteristicaCarga))],
        ids=lambda s: "+".join(x.name for x in s) or "vazio",
    )
    def test_o_banco_aceita_exatamente_o_que_o_dominio_aceita(self, c, sessao, caracteristicas):
        try:
            Carga("Carga de teste", frozenset(caracteristicas))
            dominio_aceita = True
        except ErroDeValidacao:
            dominio_aceita = False

        try:
            aceita(sessao, lambda: c.operacao(caracteristicas=caracteristicas))
            banco_aceita = True
        except AssertionError:
            raise
        except Exception:  # noqa: BLE001 - qualquer recusa do banco conta
            banco_aceita = False
        assert banco_aceita == dominio_aceita

    def test_o_motivo_da_recusa_e_a_restricao_certa(self, c, sessao):
        assert (
            violacao(sessao, lambda: c.operacao(caracteristicas=[]))
            == "ck_operacao_caracteristica_obrigatoria"
        )
        recusa = violacao(
            sessao,
            lambda: c.operacao(
                caracteristicas=[CaracteristicaCarga.COMUM, CaracteristicaCarga.FRAGIL]
            ),
        )
        assert recusa == "ck_operacao_comum_e_exclusiva"

    @pytest.mark.parametrize("descricao", ["", "   ", "\t\n"])
    def test_descricao_em_branco_e_recusada(self, c, sessao, descricao):
        assert (
            violacao(sessao, lambda: c.operacao(descricao_carga=descricao))
            == "ck_operacao_descricao_carga_preenchida"
        )


class TestOperacao:
    def test_cancelamento_exige_motivo(self, c, sessao):
        for motivo in (None, "", "   "):
            nome = violacao(
                sessao, lambda m=motivo: c.operacao(cancelada=True, motivo_cancelamento=m)
            )
            assert nome == "ck_operacao_cancelamento_com_motivo"
        aceita(
            sessao, lambda: c.operacao(cancelada=True, motivo_cancelamento="Documentação vencida")
        )

    def test_em_operacao_exige_inicio_e_trecho_em_curso(self, c, sessao):
        sem_inicio = violacao(
            sessao,
            lambda: c.operacao(estado=E.EM_OPERACAO, iniciada_em=None, trecho_iniciado_em=T0),
        )
        assert sem_inicio == "ck_operacao_em_operacao_tem_inicio"
        sem_trecho = violacao(
            sessao,
            lambda: c.operacao(estado=E.EM_OPERACAO, iniciada_em=T0, trecho_iniciado_em=None),
        )
        assert sem_trecho == "ck_operacao_trecho_so_em_operacao"

    def test_trecho_em_curso_so_existe_em_operacao(self, c, sessao):
        for estado in set(E) - {E.EM_OPERACAO}:
            nome = violacao(sessao, lambda e=estado: c.operacao(estado=e, trecho_iniciado_em=T0))
            assert nome == "ck_operacao_trecho_so_em_operacao", estado

    def test_tempo_operado_nao_negativo(self, c, sessao):
        assert violacao(sessao, lambda: c.operacao(tempo_operado=timedelta(seconds=-1))) == (
            "ck_operacao_tempo_operado_nao_negativo"
        )
        aceita(sessao, lambda: c.operacao(tempo_operado=timedelta(0)))

    def test_estado_fora_do_enum_e_recusado(self, c, sessao):
        op = c.operacao()
        with pytest.raises(Exception, match="(?i)estado_caminhao|invalid input value"):
            with sessao.begin_nested():
                sessao.execute(
                    text("UPDATE operacao SET estado = 'INEXISTENTE' WHERE id = :i"), {"i": op.id}
                )

    @pytest.mark.parametrize(
        "coluna, tabela",
        [("caminhao_id", "caminhao"), ("motorista_id", "motorista")],
    )
    def test_integridade_referencial_da_operacao(self, c, sessao, coluna, tabela):
        nome = violacao(sessao, lambda: c.operacao(**{coluna: nova_id()}))
        assert nome == f"fk_operacao_{coluna}_{tabela}"

    def test_nao_apaga_caminhao_nem_motorista_com_viagens(self, c, sessao):
        op = c.operacao()
        for tabela, id_ in (("caminhao", op.caminhao_id), ("motorista", op.motorista_id)):
            nome = violacao(
                sessao,
                lambda t=tabela, i=id_: sessao.execute(
                    text(f"DELETE FROM {t} WHERE id = :i"), {"i": i}
                ),
            )
            assert nome == f"fk_operacao_{tabela}_id_{tabela}"

    def test_mesmo_motorista_dirige_caminhoes_diferentes_e_vice_versa(self, c, sessao):
        """D7.1: o motorista é da viagem, não do caminhão."""
        motorista = c.motorista()
        caminhao = c.caminhao()
        primeira = c.operacao(
            caminhao_id=caminhao.id, motorista_id=motorista.id, estado=E.FINALIZADO
        )
        outra_viagem = c.operacao(caminhao_id=caminhao.id, motorista_id=c.motorista().id)
        outro_caminhao = c.operacao(motorista_id=motorista.id)
        assert {primeira.motorista_id, outra_viagem.motorista_id} != {motorista.id}
        assert outro_caminhao.motorista_id == motorista.id


class TestOcorrencia:
    def test_no_maximo_um_recurso_afetado(self, c, sessao):
        op = c.operacao()
        assert (
            violacao(
                sessao,
                lambda: c.ocorrencia(op, vaga_id=c.vaga().id, doca_id=c.doca().id),
            )
            == "ck_ocorrencia_no_maximo_um_recurso"
        )
        for campo, criar in (
            ("area_id", c.area),
            ("vaga_id", c.vaga),
            ("doca_id", c.doca),
            ("equipamento_id", c.equipamento),
        ):
            aceita(sessao, lambda campo=campo, criar=criar: c.ocorrencia(op, **{campo: criar().id}))
        aceita(sessao, lambda: c.ocorrencia(op))  # sem recurso

    def test_recurso_precisa_existir(self, c, sessao):
        op = c.operacao()
        assert (
            violacao(sessao, lambda: c.ocorrencia(op, doca_id=nova_id()))
            == "fk_ocorrencia_doca_id_doca"
        )

    def test_resolucao_e_consistente(self, c, sessao):
        op = c.operacao()
        resolvida_sem_data = violacao(
            sessao, lambda: c.ocorrencia(op, estado=EstadoOcorrencia.RESOLVIDA)
        )
        assert resolvida_sem_data == "ck_ocorrencia_resolucao_consistente"
        aberta_com_data = violacao(sessao, lambda: c.ocorrencia(op, resolvida_em=T0))
        assert aberta_com_data == "ck_ocorrencia_resolucao_consistente"
        aceita(
            sessao,
            lambda: c.ocorrencia(
                op, estado=EstadoOcorrencia.RESOLVIDA, resolvida_em=T0 + timedelta(hours=1)
            ),
        )

    def test_resolvida_por_so_com_ocorrencia_resolvida(self, c, sessao):
        op = c.operacao()
        quem = c.funcionario()
        nome = violacao(sessao, lambda: c.ocorrencia(op, resolvida_por=quem.id))
        assert nome == "ck_ocorrencia_resolvida_por_so_se_resolvida"

    @pytest.mark.parametrize("descricao", ["", "  "])
    def test_descricao_obrigatoria(self, c, sessao, descricao):
        op = c.operacao()
        assert (
            violacao(sessao, lambda: c.ocorrencia(op, descricao=descricao))
            == "ck_ocorrencia_descricao_preenchida"
        )

    def test_ocorrencia_pertence_a_uma_operacao_existente(self, c, sessao):
        op = c.operacao()
        assert (
            violacao(sessao, lambda: c.ocorrencia(op, operacao_id=nova_id()))
            == "fk_ocorrencia_operacao_id_operacao"
        )


class TestInterrupcao:
    def test_chave_composta_amarra_ocorrencia_e_operacao(self, c, sessao):
        """A interrupção não pode apontar para a ocorrência de OUTRA operação."""
        op_a, op_b = c.operacao(), c.operacao()
        ocorrencia_de_a = c.ocorrencia(op_a)
        nome = violacao(sessao, lambda: c.interrupcao(ocorrencia_de_a, operacao_id=op_b.id))
        assert nome == "fk_interrupcao_ocorrencia_id_operacao_id_ocorrencia"
        aceita(sessao, lambda: c.interrupcao(ocorrencia_de_a))

    def test_uma_ocorrencia_tem_no_maximo_uma_interrupcao(self, c, sessao):
        ocorrencia = c.ocorrencia(c.operacao())
        c.interrupcao(ocorrencia)
        assert violacao(sessao, lambda: c.interrupcao(ocorrencia)) == "pk_interrupcao"

    def test_no_maximo_uma_interrupcao_aberta_por_operacao(self, c, sessao):
        op = c.operacao()
        c.interrupcao(c.ocorrencia(op))
        assert (
            violacao(sessao, lambda: c.interrupcao(c.ocorrencia(op)))
            == "uq_interrupcao_aberta_por_operacao"
        )

    def test_depois_de_encerrada_cabe_outra_e_a_historia_fica(self, c, sessao):
        op = c.operacao()
        primeira = c.interrupcao(c.ocorrencia(op))
        sessao.execute(
            FECHAR_INTERRUPCAO,
            {"t": T0 + timedelta(hours=1), "i": primeira.ocorrencia_id},
        )
        aceita(
            sessao, lambda: c.interrupcao(c.ocorrencia(op), interrompida_em=T0 + timedelta(hours=2))
        )
        total = sessao.execute(
            text("SELECT count(*) FROM interrupcao WHERE operacao_id = :o"), {"o": op.id}
        ).scalar()
        assert total == 2

    def test_em_operacoes_diferentes_podem_coexistir_abertas(self, c, sessao):
        c.interrupcao(c.ocorrencia(c.operacao()))
        aceita(sessao, lambda: c.interrupcao(c.ocorrencia(c.operacao())))

    def test_encerramento_e_desfecho_andam_juntos(self, c, sessao):
        op = c.operacao()
        ocorrencia = c.ocorrencia(op)
        sem_desfecho = violacao(
            sessao, lambda: c.interrupcao(ocorrencia, encerrada_em=T0 + timedelta(hours=1))
        )
        assert sem_desfecho == "ck_interrupcao_encerramento_completo"

    def test_minutos_operados_nao_negativos(self, c, sessao):
        ocorrencia = c.ocorrencia(c.operacao())
        assert (
            violacao(sessao, lambda: c.interrupcao(ocorrencia, minutos_operados=-1))
            == "ck_interrupcao_minutos_nao_negativos"
        )

    def test_doca_da_interrupcao_precisa_existir(self, c, sessao):
        ocorrencia = c.ocorrencia(c.operacao())
        assert (
            violacao(sessao, lambda: c.interrupcao(ocorrencia, doca_id=nova_id()))
            == "fk_interrupcao_doca_id_doca"
        )


class TestPoliticaDeFilaChecks:
    @pytest.mark.parametrize("valor", [0.0, -1.0, float("nan"), float("inf"), float("-inf")])
    def test_bonus_precisa_ser_positivo_e_finito(self, c, sessao, valor):
        assert (
            violacao(sessao, lambda: c.politica(bonus_por_minuto=valor))
            == "ck_politica_fila_bonus_positivo"
        )

    @pytest.mark.parametrize("valor", [1e-9, 0.5, 1.0, 1e9])
    def test_bonus_valido(self, c, sessao, valor):
        aceita(sessao, lambda: c.politica(bonus_por_minuto=valor))


class TestArea:
    def test_motivo_so_existe_com_a_area_interditada(self, c, sessao):
        nome = violacao(sessao, lambda: c.area(interditada=False, motivo_interdicao="reforma"))
        assert nome == "ck_area_motivo_so_se_interditada"

    def test_motivo_nao_pode_ser_em_branco(self, c, sessao):
        for motivo in ("", "  ", "\t"):
            nome = violacao(sessao, lambda m=motivo: c.area(interditada=True, motivo_interdicao=m))
            assert nome == "ck_area_motivo_preenchido"

    def test_o_motivo_da_interdicao_e_opcional_como_no_dominio(self, c, sessao):
        """``Recursos.alterar_interdicao`` aceita interditar sem motivo (vira ``None``)."""
        aceita(sessao, lambda: c.area(interditada=True))
        aceita(sessao, lambda: c.area(interditada=True, motivo_interdicao="Vazamento"))
        aceita(sessao, lambda: c.area())

    def test_vaga_e_doca_exigem_area_existente(self, c, sessao):
        assert violacao(sessao, lambda: c.vaga(area_id=nova_id())) == "fk_vaga_area_id_area"
        assert violacao(sessao, lambda: c.doca(area_id=nova_id())) == "fk_doca_area_id_area"

    def test_area_com_vagas_nao_e_apagada(self, c, sessao):
        vaga = c.vaga()
        nome = violacao(
            sessao,
            lambda: sessao.execute(text("DELETE FROM area WHERE id = :i"), {"i": vaga.area_id}),
        )
        assert nome == "fk_vaga_area_id_area"


def test_habilitacoes_do_funcionario_aceitam_so_tipos_do_dominio(c, sessao):
    funcionario = c.funcionario(habilitacoes=[TipoOperacao.CARGA])
    lido = sessao.execute(
        text("SELECT habilitacoes::text[] FROM funcionario WHERE id = :i"), {"i": funcionario.id}
    ).scalar()
    assert lido == ["CARGA"]
    with pytest.raises(Exception, match="(?i)invalid input value|tipo_operacao"):
        with sessao.begin_nested():
            sessao.execute(
                text("UPDATE funcionario SET habilitacoes = ARRAY['ROBO']::text[]::tipo_operacao[]")
            )
