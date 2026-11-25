"""D7.3: no máximo uma operação ativa por caminhão, garantido pelo banco."""

from __future__ import annotations

import pytest

from app.domain.fluxo import ESTADOS_ATIVOS, ESTADOS_TERMINAIS
from app.domain.tipos import EstadoCaminhao as E
from tests.integration.cenario import T0, aceita, corrida, nome_da_restricao, violacao

INDICE = "uq_operacao_ativa_por_caminhao"


def _com_estado(c, estado, **kw):
    if estado is E.AGUARDANDO_LIBERACAO and kw.get("cancelada"):
        kw["motivo_cancelamento"] = "Desistência"
    return c.operacao(estado=estado, **kw)


@pytest.mark.parametrize("estado", list(E))
def test_o_banco_e_o_dominio_concordam_sobre_o_que_e_ativo(c, sessao, estado):
    """Para cada estado: uma segunda operação do mesmo caminhão é recusada se, e somente se, a
    primeira está ativa segundo o domínio (``ESTADOS_ATIVOS``)."""
    caminhao = c.caminhao()
    _com_estado(c, estado, caminhao_id=caminhao.id)
    segunda = lambda: c.operacao(caminhao_id=caminhao.id)  # noqa: E731
    if estado in ESTADOS_ATIVOS:
        assert violacao(sessao, segunda) == INDICE
    else:
        aceita(sessao, segunda)


def test_so_finalizado_libera_o_caminhao():
    assert ESTADOS_TERMINAIS == {E.FINALIZADO}


def test_aguardando_liberacao_ainda_bloqueia_uma_nova_chegada(c, sessao):
    caminhao = c.caminhao()
    c.operacao(caminhao_id=caminhao.id, estado=E.AGUARDANDO_LIBERACAO)
    assert violacao(sessao, lambda: c.operacao(caminhao_id=caminhao.id)) == INDICE


def test_cancelada_aguardando_liberacao_ainda_bloqueia(c, sessao):
    """``cancelada`` é marcador, não estado: a operação só encerra ao ser liberada."""
    caminhao = c.caminhao()
    c.operacao(
        caminhao_id=caminhao.id,
        estado=E.AGUARDANDO_LIBERACAO,
        cancelada=True,
        motivo_cancelamento="Desistência",
    )
    assert violacao(sessao, lambda: c.operacao(caminhao_id=caminhao.id)) == INDICE


def test_depois_da_liberacao_o_caminhao_pode_chegar_de_novo(c, sessao):
    caminhao = c.caminhao()
    anterior = c.operacao(caminhao_id=caminhao.id, estado=E.AGUARDANDO_LIBERACAO)
    assert violacao(sessao, lambda: c.operacao(caminhao_id=caminhao.id)) == INDICE
    anterior.estado = E.FINALIZADO  # a liberação
    sessao.flush()
    aceita(sessao, lambda: c.operacao(caminhao_id=caminhao.id))


def test_varias_operacoes_finalizadas_do_mesmo_caminhao_convivem_com_uma_ativa(c, sessao):
    caminhao = c.caminhao()
    for _ in range(3):
        c.operacao(caminhao_id=caminhao.id, estado=E.FINALIZADO)
    aceita(sessao, lambda: c.operacao(caminhao_id=caminhao.id))
    assert violacao(sessao, lambda: c.operacao(caminhao_id=caminhao.id)) == INDICE


def test_caminhoes_diferentes_nao_se_atrapalham(c, sessao):
    c.operacao()
    aceita(sessao, lambda: c.operacao())


def test_reativar_uma_finalizada_com_outra_ativa_tambem_e_recusado(c, sessao):
    """O índice vale para UPDATE, não só para INSERT."""
    caminhao = c.caminhao()
    antiga = c.operacao(caminhao_id=caminhao.id, estado=E.FINALIZADO)
    c.operacao(caminhao_id=caminhao.id)
    assert violacao(sessao, lambda: setattr(antiga, "estado", E.AGUARDANDO_ENTRADA)) == INDICE


def test_duas_chegadas_simultaneas_do_mesmo_caminhao_so_uma_vence(c, sessao, engine):
    """Corrida real entre duas conexões: a verificação em Python não bastaria."""
    from sqlalchemy import text

    caminhao = c.caminhao()
    motorista_a, motorista_b = c.motorista(), c.motorista()
    sessao.commit()

    def chegar(motorista_id):
        def _(con):
            con.execute(
                text(
                    "INSERT INTO operacao (caminhao_id, motorista_id, transportadora_id, tipo,"
                    " descricao_carga, caracteristicas, chegada_em, estado, documentacao_regular)"
                    " VALUES (:c, :m, :tr, 'CARGA', 'x', ARRAY['COMUM']::caracteristica_carga[],"
                    " :t, 'AGUARDANDO_ENTRADA', true)"
                ),
                {"c": caminhao.id, "m": motorista_id, "tr": caminhao.transportadora_id, "t": T0},
            )

        return _

    erro = corrida(engine, chegar(motorista_a.id), chegar(motorista_b.id))
    assert nome_da_restricao(erro) == INDICE
    with engine.connect() as con:
        assert (
            con.execute(
                text("SELECT count(*) FROM operacao WHERE caminhao_id = :c"), {"c": caminhao.id}
            ).scalar()
            == 1
        )
