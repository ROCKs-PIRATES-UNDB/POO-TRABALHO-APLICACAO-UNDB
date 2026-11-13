"""Histórico preservado: eventos, inspeções e política são só de inserção; alocações e
interrupções só se *fecham* (uma vez) e nunca se apagam."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import text

from app.domain.tipos import CaracteristicaCarga, DesfechoInterrupcao
from app.infrastructure.db.modelos import PoliticaFilaPesoModelo
from tests.integration.cenario import T0, violacao

SOMENTE_INSERCAO = [
    ("historico_evento", "evento", "descricao", "trg_historico_evento_imutavel"),
    ("inspecao", "inspecao", "resultado", "trg_inspecao_imutavel"),
]


FECHAR_INTERRUPCAO = text(
    "UPDATE interrupcao SET encerrada_em = :t, desfecho = 'RETOMADA' WHERE ocorrencia_id = :i"
)


class TestSomenteInsercao:
    @pytest.mark.parametrize("tabela, criar, coluna, gatilho", SOMENTE_INSERCAO)
    def test_update_e_delete_sao_recusados(self, c, sessao, tabela, criar, coluna, gatilho):
        registro = getattr(c, criar)(c.operacao())
        update = text(f"UPDATE {tabela} SET {coluna} = 'adulterado' WHERE id = :id")
        delete = text(f"DELETE FROM {tabela} WHERE id = :id")
        assert violacao(sessao, lambda: sessao.execute(update, {"id": registro.id})) == gatilho
        assert violacao(sessao, lambda: sessao.execute(delete, {"id": registro.id})) == gatilho

    @pytest.mark.parametrize("tabela, criar, coluna, gatilho", SOMENTE_INSERCAO)
    def test_a_recusa_nao_altera_o_registro(self, c, sessao, tabela, criar, coluna, gatilho):
        registro = getattr(c, criar)(c.operacao())
        antes = sessao.execute(text(f"SELECT {coluna} FROM {tabela}")).scalar()
        violacao(
            sessao,
            lambda: sessao.execute(
                text(f"UPDATE {tabela} SET {coluna} = 'x' WHERE id = :id"), {"id": registro.id}
            ),
        )
        assert sessao.execute(text(f"SELECT {coluna} FROM {tabela}")).scalar() == antes

    def test_nem_truncar_a_operacao_apaga_o_historico_por_engano(self, c, sessao):
        """DELETE da operação é barrado pela chave estrangeira enquanto houver histórico."""
        op = c.operacao()
        c.evento(op)
        nome = violacao(
            sessao, lambda: sessao.execute(text("DELETE FROM operacao WHERE id = :i"), {"i": op.id})
        )
        assert nome.startswith("fk_")

    def test_eventos_com_o_mesmo_instante_mantem_a_ordem_de_insercao(self, c, sessao):
        op = c.operacao()
        descricoes = [f"passo {i}" for i in range(6)]
        for d in descricoes:
            c.evento(op, descricao=d, ocorrido_em=T0)
        ordenados = (
            sessao.execute(
                text(
                    "SELECT descricao FROM historico_evento WHERE operacao_id = :o ORDER BY ordem"
                ),
                {"o": op.id},
            )
            .scalars()
            .all()
        )
        assert ordenados == descricoes


class TestPoliticaDeFila:
    def test_versao_gravada_nao_muda_nem_some(self, c, sessao):
        politica = c.politica()
        sessao.add(
            PoliticaFilaPesoModelo(
                politica_id=politica.id, caracteristica=CaracteristicaCarga.PERIGOSA, peso=30
            )
        )
        sessao.flush()
        assert (
            violacao(
                sessao,
                lambda: sessao.execute(text("UPDATE politica_fila SET bonus_por_minuto = 9")),
            )
            == "trg_politica_fila_imutavel"
        )
        assert (
            violacao(sessao, lambda: sessao.execute(text("DELETE FROM politica_fila")))
            == "trg_politica_fila_imutavel"
        )
        assert (
            violacao(sessao, lambda: sessao.execute(text("UPDATE politica_fila_peso SET peso = 1")))
            == "trg_politica_fila_peso_imutavel"
        )
        assert (
            violacao(sessao, lambda: sessao.execute(text("DELETE FROM politica_fila_peso")))
            == "trg_politica_fila_peso_imutavel"
        )

    def test_a_vigente_e_a_de_maior_ordem(self, c, sessao):
        primeira = c.politica(bonus_por_minuto=0.5)
        segunda = c.politica(bonus_por_minuto=1.5, definida_em=T0 - timedelta(days=1))
        vigente = sessao.execute(
            text("SELECT id FROM politica_fila ORDER BY ordem DESC LIMIT 1")
        ).scalar()
        assert (
            vigente == segunda.id != primeira.id
        )  # a ordem de gravação manda, não a data informada


FECHAVEIS = [
    pytest.param("alocacao", "trg_alocacao_historico", id="alocacao"),
    pytest.param("interrupcao", "trg_interrupcao_historico", id="interrupcao"),
]


class TestAlocacaoSoFecha:
    @staticmethod
    def _aberta(c):
        return c.alocar(c.operacao(), doca_id=c.doca().id)

    def test_fechar_e_permitido_uma_vez(self, c, sessao):
        alocacao = self._aberta(c)
        sessao.execute(
            text("UPDATE alocacao SET liberada_em = :t WHERE id = :i"),
            {"t": T0 + timedelta(hours=1), "i": alocacao.id},
        )
        fechada = sessao.execute(text("SELECT liberada_em FROM alocacao")).scalar()
        assert fechada is not None

    def test_nao_reabre_nem_refecha(self, c, sessao):
        alocacao = self._aberta(c)
        sessao.execute(
            text("UPDATE alocacao SET liberada_em = :t WHERE id = :i"),
            {"t": T0 + timedelta(hours=1), "i": alocacao.id},
        )
        reabrir = text("UPDATE alocacao SET liberada_em = NULL WHERE id = :i")
        refechar = text("UPDATE alocacao SET liberada_em = :t WHERE id = :i")
        assert (
            violacao(sessao, lambda: sessao.execute(reabrir, {"i": alocacao.id}))
            == "trg_alocacao_historico"
        )
        assert (
            violacao(
                sessao,
                lambda: sessao.execute(refechar, {"t": T0 + timedelta(hours=2), "i": alocacao.id}),
            )
            == "trg_alocacao_historico"
        )

    @pytest.mark.parametrize(
        "coluna_sql",
        ["alocada_em = alocada_em + interval '1 minute'", "operacao_id = gen_random_uuid()"],
        ids=["muda-o-inicio", "muda-a-operacao"],
    )
    def test_so_o_fechamento_pode_mudar(self, c, sessao, coluna_sql):
        alocacao = self._aberta(c)
        nome = violacao(
            sessao,
            lambda: sessao.execute(
                text(f"UPDATE alocacao SET {coluna_sql} WHERE id = :i"), {"i": alocacao.id}
            ),
        )
        # operacao_id inexistente poderia cair antes na chave estrangeira; o gatilho roda antes.
        assert nome == "trg_alocacao_historico"

    def test_mudar_o_recurso_e_o_fechamento_juntos_tambem_e_recusado(self, c, sessao):
        alocacao = self._aberta(c)
        outra = c.doca()
        nome = violacao(
            sessao,
            lambda: sessao.execute(
                text("UPDATE alocacao SET doca_id = :d, liberada_em = :t WHERE id = :i"),
                {"d": outra.id, "t": T0 + timedelta(hours=1), "i": alocacao.id},
            ),
        )
        assert nome == "trg_alocacao_historico"

    def test_nunca_apaga(self, c, sessao):
        alocacao = self._aberta(c)
        assert (
            violacao(
                sessao,
                lambda: sessao.execute(
                    text("DELETE FROM alocacao WHERE id = :i"), {"i": alocacao.id}
                ),
            )
            == "trg_alocacao_historico"
        )
        sessao.execute(
            text("UPDATE alocacao SET liberada_em = :t WHERE id = :i"),
            {"t": T0 + timedelta(hours=1), "i": alocacao.id},
        )
        assert (
            violacao(
                sessao,
                lambda: sessao.execute(
                    text("DELETE FROM alocacao WHERE id = :i"), {"i": alocacao.id}
                ),
            )
            == "trg_alocacao_historico"
        )


class TestInterrupcaoSoFecha:
    @staticmethod
    def _aberta(c):
        return c.interrupcao(c.ocorrencia(c.operacao()))

    def test_fechar_com_desfecho_e_permitido_uma_vez(self, c, sessao):
        interrupcao = self._aberta(c)
        sessao.execute(
            FECHAR_INTERRUPCAO,
            {"t": T0 + timedelta(hours=1), "i": interrupcao.ocorrencia_id},
        )
        linha = sessao.execute(text("SELECT desfecho::text FROM interrupcao")).scalar()
        assert linha == DesfechoInterrupcao.RETOMADA.name

    def test_nao_refecha_nem_muda_o_desfecho(self, c, sessao):
        interrupcao = self._aberta(c)
        sessao.execute(
            FECHAR_INTERRUPCAO,
            {"t": T0 + timedelta(hours=1), "i": interrupcao.ocorrencia_id},
        )
        trocar = text("UPDATE interrupcao SET desfecho = 'CANCELAMENTO' WHERE ocorrencia_id = :i")
        reabrir = text(
            "UPDATE interrupcao SET encerrada_em = NULL, desfecho = NULL WHERE ocorrencia_id = :i"
        )
        for comando in (trocar, reabrir):
            nome = violacao(
                sessao, lambda c=comando: sessao.execute(c, {"i": interrupcao.ocorrencia_id})
            )
            assert nome == "trg_interrupcao_historico"

    @pytest.mark.parametrize(
        "alteracao",
        [
            "minutos_operados = minutos_operados + 1",
            "interrompida_em = interrompida_em + interval '1 minute'",
        ],
        ids=["minutos", "inicio"],
    )
    def test_os_dados_da_parada_nao_mudam(self, c, sessao, alteracao):
        interrupcao = self._aberta(c)
        nome = violacao(
            sessao,
            lambda: sessao.execute(
                text(f"UPDATE interrupcao SET {alteracao} WHERE ocorrencia_id = :i"),
                {"i": interrupcao.ocorrencia_id},
            ),
        )
        assert nome == "trg_interrupcao_historico"

    def test_nunca_apaga(self, c, sessao):
        interrupcao = self._aberta(c)
        nome = violacao(
            sessao,
            lambda: sessao.execute(
                text("DELETE FROM interrupcao WHERE ocorrencia_id = :i"),
                {"i": interrupcao.ocorrencia_id},
            ),
        )
        assert nome == "trg_interrupcao_historico"
