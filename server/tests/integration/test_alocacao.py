"""Alocações: um recurso, uma operação ativa; histórico preservado; manutenção × ocupação."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import text

from app.domain.tipos import EstadoCaminhao as E
from tests.integration.cenario import (
    T0,
    aceita,
    corrida,
    nome_da_restricao,
    nova_id,
    violacao,
)

# (nome do recurso, método de criação no cenário, coluna em alocacao, tabela, índice por recurso)
RECURSOS = [
    ("vaga", "vaga", "vaga_id", "vaga", "uq_alocacao_vaga_aberta"),
    ("doca", "doca", "doca_id", "doca", "uq_alocacao_doca_aberta"),
    ("equipamento", "equipamento", "equipamento_id", "equipamento",
     "uq_alocacao_equipamento_aberto"),
]  # fmt: skip
PARAMETROS = pytest.mark.parametrize(
    "criar, coluna, tabela, indice",
    [r[1:] for r in RECURSOS],
    ids=[r[0] for r in RECURSOS],
)


def _indice_da_operacao(coluna: str) -> str:
    sufixo = "aberto" if coluna == "equipamento_id" else "aberta"
    return f"uq_alocacao_operacao_{coluna.removesuffix('_id')}_{sufixo}"


def _fechar(sessao, alocacao):
    alocacao.liberada_em = T0 + timedelta(minutes=30)
    sessao.flush()


@PARAMETROS
class TestUmRecursoUmaOperacao:
    def test_recurso_nao_fica_em_duas_alocacoes_abertas(
        self, c, sessao, criar, coluna, tabela, indice
    ):
        recurso = getattr(c, criar)()
        c.alocar(c.operacao(), **{coluna: recurso.id})
        outra = c.operacao()
        assert violacao(sessao, lambda: c.alocar(outra, **{coluna: recurso.id})) == indice

    def test_nem_para_a_mesma_operacao(self, c, sessao, criar, coluna, tabela, indice):
        recurso = getattr(c, criar)()
        op = c.operacao()
        c.alocar(op, **{coluna: recurso.id})
        # Duas restrições barram o caso (a do recurso e a da operação); o PostgreSQL reporta a
        # primeira que encontrar. Qualquer uma das duas é a resposta certa.
        nome = violacao(sessao, lambda: c.alocar(op, **{coluna: recurso.id}))
        assert nome in {indice, _indice_da_operacao(coluna)}

    def test_depois_de_liberado_outra_operacao_pode_usar(
        self, c, sessao, criar, coluna, tabela, indice
    ):
        recurso = getattr(c, criar)()
        primeira = c.alocar(c.operacao(), **{coluna: recurso.id})
        outra = c.operacao()
        assert violacao(sessao, lambda: c.alocar(outra, **{coluna: recurso.id})) == indice
        _fechar(sessao, primeira)
        aceita(sessao, lambda: c.alocar(outra, **{coluna: recurso.id}))

    def test_o_historico_do_recurso_acumula_varias_alocacoes_fechadas(
        self, c, sessao, criar, coluna, tabela, indice
    ):
        recurso = getattr(c, criar)()
        for _ in range(3):
            _fechar(sessao, c.alocar(c.operacao(), **{coluna: recurso.id}))
        total = sessao.execute(
            text(f"SELECT count(*) FROM alocacao WHERE {coluna} = :r AND liberada_em IS NOT NULL"),
            {"r": recurso.id},
        ).scalar()
        assert total == 3

    def test_a_operacao_so_segura_um_recurso_de_cada_tipo(
        self, c, sessao, criar, coluna, tabela, indice
    ):
        op = c.operacao()
        c.alocar(op, **{coluna: getattr(c, criar)().id})
        outro = getattr(c, criar)()
        assert violacao(sessao, lambda: c.alocar(op, **{coluna: outro.id})) == _indice_da_operacao(
            coluna
        )

    def test_o_recurso_precisa_existir(self, c, sessao, criar, coluna, tabela, indice):
        assert (
            violacao(sessao, lambda: c.alocar(c.operacao(), **{coluna: nova_id()}))
            == f"fk_alocacao_{coluna}_{tabela}"
        )

    def test_o_recurso_alocado_nao_pode_ser_apagado(self, c, sessao, criar, coluna, tabela, indice):
        recurso = getattr(c, criar)()
        c.alocar(c.operacao(), **{coluna: recurso.id})
        nome = violacao(
            sessao,
            lambda: sessao.execute(text(f"DELETE FROM {tabela} WHERE id = :i"), {"i": recurso.id}),
        )
        assert nome == f"fk_alocacao_{coluna}_{tabela}"


def test_a_operacao_pode_ter_vaga_doca_e_equipamento_ao_mesmo_tempo(c, sessao):
    op = c.operacao(estado=E.EM_OPERACAO)
    c.alocar(op, vaga_id=c.vaga().id)
    c.alocar(op, doca_id=c.doca().id)
    aceita(sessao, lambda: c.alocar(op, equipamento_id=c.equipamento().id))
    abertas = sessao.execute(
        text("SELECT count(*) FROM alocacao WHERE liberada_em IS NULL")
    ).scalar()
    assert abertas == 3


def test_a_vaga_fica_enquanto_doca_e_equipamento_sao_trocados(c, sessao):
    """Interrupção: libera doca e equipamento, mantém a vaga; a retomada abre novas alocações."""
    op = c.operacao(estado=E.EM_OPERACAO)
    vaga = c.alocar(op, vaga_id=c.vaga().id)
    doca1, equip1 = (
        c.alocar(op, doca_id=c.doca().id),
        c.alocar(op, equipamento_id=c.equipamento().id),
    )
    _fechar(sessao, doca1)
    _fechar(sessao, equip1)
    aceita(sessao, lambda: c.alocar(op, doca_id=c.doca().id))
    aceita(sessao, lambda: c.alocar(op, equipamento_id=c.equipamento().id))
    assert vaga.liberada_em is None
    total = sessao.execute(
        text("SELECT count(*) FROM alocacao WHERE operacao_id = :o"), {"o": op.id}
    ).scalar()
    assert total == 5


class TestExatamenteUmRecurso:
    def test_sem_recurso_nenhum(self, c, sessao):
        assert (
            violacao(sessao, lambda: c.alocar(c.operacao())) == "ck_alocacao_exatamente_um_recurso"
        )

    def test_com_dois_recursos(self, c, sessao):
        op = c.operacao()
        nome = violacao(sessao, lambda: c.alocar(op, vaga_id=c.vaga().id, doca_id=c.doca().id))
        assert nome == "ck_alocacao_exatamente_um_recurso"

    def test_a_operacao_precisa_existir(self, c, sessao):
        from app.infrastructure.db.modelos import AlocacaoModelo

        nome = violacao(
            sessao,
            lambda: sessao.add(
                AlocacaoModelo(operacao_id=nova_id(), vaga_id=c.vaga().id, alocada_em=T0)
            ),
        )
        assert nome == "fk_alocacao_operacao_id_operacao"


@PARAMETROS
class TestManutencaoEOcupacao:
    """Consistência entre o estado do recurso e as alocações (item 8 do pedido)."""

    def test_recurso_em_manutencao_nao_recebe_alocacao(
        self, c, sessao, criar, coluna, tabela, indice
    ):
        recurso = getattr(c, criar)(em_manutencao=True)
        nome = violacao(sessao, lambda: c.alocar(c.operacao(), **{coluna: recurso.id}))
        assert nome == "trg_alocacao_recurso_em_servico"

    def test_recurso_ocupado_nao_entra_em_manutencao(
        self, c, sessao, criar, coluna, tabela, indice
    ):
        recurso = getattr(c, criar)()
        c.alocar(c.operacao(), **{coluna: recurso.id})
        nome = violacao(sessao, lambda: setattr(recurso, "em_manutencao", True))
        assert nome == f"trg_{tabela}_manutencao"

    def test_depois_de_liberado_pode_entrar_em_manutencao_e_voltar(
        self, c, sessao, criar, coluna, tabela, indice
    ):
        recurso = getattr(c, criar)()
        alocacao = c.alocar(c.operacao(), **{coluna: recurso.id})
        _fechar(sessao, alocacao)
        recurso.em_manutencao = True
        sessao.flush()
        assert (
            violacao(sessao, lambda: c.alocar(c.operacao(), **{coluna: recurso.id}))
            == "trg_alocacao_recurso_em_servico"
        )
        recurso.em_manutencao = False
        sessao.flush()
        aceita(sessao, lambda: c.alocar(c.operacao(), **{coluna: recurso.id}))

    def test_alocacao_ja_fechada_nao_conflita_com_manutencao_atual(
        self, c, sessao, criar, coluna, tabela, indice
    ):
        """Histórico (importado já fechado) não é uma ocupação atual."""
        from app.infrastructure.db.modelos import AlocacaoModelo

        recurso = getattr(c, criar)(em_manutencao=True)
        op = c.operacao()
        aceita(
            sessao,
            lambda: sessao.add(
                AlocacaoModelo(
                    operacao_id=op.id,
                    alocada_em=T0,
                    liberada_em=T0 + timedelta(minutes=5),
                    **{coluna: recurso.id},
                )
            ),
        )

    def test_corrida_alocar_x_manutencao_a_alocacao_chega_primeiro(
        self, c, sessao, engine, criar, coluna, tabela, indice
    ):
        recurso, op = getattr(c, criar)(), c.operacao()
        sessao.commit()

        def alocar(con):
            con.execute(
                text(
                    f"INSERT INTO alocacao (operacao_id, {coluna}, alocada_em) VALUES (:o, :r, :t)"
                ),
                {"o": op.id, "r": recurso.id, "t": T0},
            )

        def manutencao(con):
            con.execute(
                text(f"UPDATE {tabela} SET em_manutencao = true WHERE id = :r"), {"r": recurso.id}
            )

        erro = corrida(engine, alocar, manutencao)
        assert nome_da_restricao(erro) == f"trg_{tabela}_manutencao"
        with engine.connect() as con:
            assert (
                con.execute(
                    text(f"SELECT em_manutencao FROM {tabela} WHERE id=:r"), {"r": recurso.id}
                ).scalar()
                is False
            )

    def test_corrida_alocar_x_manutencao_a_manutencao_chega_primeiro(
        self, c, sessao, engine, criar, coluna, tabela, indice
    ):
        recurso, op = getattr(c, criar)(), c.operacao()
        sessao.commit()

        def manutencao(con):
            con.execute(
                text(f"UPDATE {tabela} SET em_manutencao = true WHERE id = :r"), {"r": recurso.id}
            )

        def alocar(con):
            con.execute(
                text(
                    f"INSERT INTO alocacao (operacao_id, {coluna}, alocada_em) VALUES (:o, :r, :t)"
                ),
                {"o": op.id, "r": recurso.id, "t": T0},
            )

        erro = corrida(engine, manutencao, alocar)
        assert nome_da_restricao(erro) == "trg_alocacao_recurso_em_servico"
        with engine.connect() as con:
            assert con.execute(text("SELECT count(*) FROM alocacao")).scalar() == 0


@PARAMETROS
def test_duas_operacoes_disputando_o_mesmo_recurso_so_uma_ganha(
    c, sessao, engine, criar, coluna, tabela, indice
):
    """Se o código da aplicação errasse a trava, o banco ainda recusaria o segundo INSERT."""
    recurso, op1, op2 = getattr(c, criar)(), c.operacao(), c.operacao()
    sessao.commit()

    def alocar(operacao_id):
        def _(con):
            con.execute(
                text(
                    f"INSERT INTO alocacao (operacao_id, {coluna}, alocada_em) VALUES (:o, :r, :t)"
                ),
                {"o": operacao_id, "r": recurso.id, "t": T0},
            )

        return _

    erro = corrida(engine, alocar(op1.id), alocar(op2.id))
    assert nome_da_restricao(erro) == indice
    with engine.connect() as con:
        donos = con.execute(
            text(f"SELECT operacao_id FROM alocacao WHERE {coluna}=:r"), {"r": recurso.id}
        ).all()
    assert [d[0] for d in donos] == [op1.id]


def test_alocacao_aberta_e_acessivel_pelo_orm(c, sessao):
    vaga, doca = c.vaga(), c.doca()
    op = c.operacao()
    a = c.alocar(op, vaga_id=vaga.id)
    sessao.expire_all()
    assert vaga.alocacao_aberta.id == a.id
    assert doca.alocacao_aberta is None
    _fechar(sessao, a)
    sessao.expire_all()
    assert vaga.alocacao_aberta is None
