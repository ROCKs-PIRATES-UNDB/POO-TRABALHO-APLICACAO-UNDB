"""B5 · autorização de entrada no pátio, no PostgreSQL real."""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.application.casos_de_uso import (
    AutorizarEntrada,
    ComandoAutorizarEntrada,
    ConsultarOperacao,
)
from app.application.erros import ErroDeInvariante
from app.domain.erros import ErroDeDominio, NaoEncontrado
from app.domain.permissoes import ServicoComControleDeFuncao
from app.domain.tipos import CaracteristicaCarga as C
from app.domain.tipos import EstadoCaminhao as E
from tests.integration.apoio_b4 import consultar, montar_terminal
from tests.integration.apoio_b5 import contar, estado_da_operacao, preparar, relogio
from tests.unit.domain.fabrica import corromper, uid

V_COMUM, V_FRIA, V_PERIGOSA = uid(11), uid(12), uid(13)


def _entrar(fabrica, op_id, vaga_id, responsavel_id):
    return AutorizarEntrada(fabrica, relogio()).executar(
        ComandoAutorizarEntrada(op_id, vaga_id, responsavel_id)
    )


def _aguardando_entrada(fabrica, *caracteristicas, preparar_terminal=None, **kw):
    t = montar_terminal()
    if preparar_terminal:
        preparar_terminal(t)
    op = t.chegar(*caracteristicas, **kw)
    preparar(fabrica, t)
    assert op.estado is E.AGUARDANDO_ENTRADA
    return t, op


def _alocacoes_abertas(engine, **filtro):
    return contar(engine, "alocacao", "liberada_em IS NULL")


class TestEntradaValida:
    def test_ocupa_a_vaga_escolhida_e_vai_para_o_patio(self, fabrica, engine):
        t, op = _aguardando_entrada(fabrica, C.COMUM)

        visao = _entrar(fabrica, op.id, V_COMUM, t.recepcao.id)

        assert visao.operacao.estado is E.NO_PATIO
        assert visao.vaga is not None and visao.vaga.id == V_COMUM
        assert estado_da_operacao(engine, op.id) == ("NO_PATIO", 2)
        assert consultar(
            engine,
            "SELECT operacao_id, vaga_id, liberada_em FROM alocacao WHERE vaga_id IS NOT NULL",
        ) == [(op.id, V_COMUM, None)]
        # Entrar no pátio não é iniciar: nenhuma doca nem equipamento é reservado.
        assert contar(engine, "alocacao", "doca_id IS NOT NULL OR equipamento_id IS NOT NULL") == 0

    def test_reabrindo_a_vaga_aparece_na_operacao(self, fabrica):
        t, op = _aguardando_entrada(fabrica, C.COMUM)
        _entrar(fabrica, op.id, V_COMUM, t.recepcao.id)

        visao = ConsultarOperacao(fabrica).executar(op.id)

        assert visao.operacao.estado is E.NO_PATIO
        assert visao.vaga is not None and visao.vaga.id == V_COMUM

    def test_carga_refrigerada_entra_na_vaga_fria(self, fabrica, engine):
        t, op = _aguardando_entrada(fabrica, C.REFRIGERADA)
        _entrar(fabrica, op.id, V_FRIA, t.recepcao.id)
        assert estado_da_operacao(engine, op.id)[0] == "NO_PATIO"

    def test_carga_perigosa_entra_na_area_autorizada(self, fabrica, engine):
        t, op = _aguardando_entrada(fabrica, C.PERIGOSA)
        _entrar(fabrica, op.id, V_PERIGOSA, t.recepcao.id)
        assert estado_da_operacao(engine, op.id)[0] == "NO_PATIO"


class TestVagaInadequada:
    """A recusa é do domínio e não deixa rastro: a operação segue aguardando entrada."""

    def _recusar(self, fabrica, engine, t, op, vaga_id, *, erro=ErroDeDominio):
        antes = (estado_da_operacao(engine, op.id), contar(engine, "alocacao"))
        eventos = contar(engine, "historico_evento")

        with pytest.raises(erro) as info:
            _entrar(fabrica, op.id, vaga_id, t.recepcao.id)

        assert (estado_da_operacao(engine, op.id), contar(engine, "alocacao")) == antes
        assert contar(engine, "historico_evento") == eventos
        assert estado_da_operacao(engine, op.id)[0] == "AGUARDANDO_ENTRADA"
        return info.value

    def test_refrigerada_em_vaga_comum_e_recusada_d6(self, fabrica, engine):
        t, op = _aguardando_entrada(fabrica, C.REFRIGERADA)
        erro = self._recusar(fabrica, engine, t, op, V_COMUM)
        assert "inadequada" in str(erro)

    def test_perigosa_em_area_nao_autorizada_e_recusada(self, fabrica, engine):
        t, op = _aguardando_entrada(fabrica, C.PERIGOSA)
        self._recusar(fabrica, engine, t, op, V_COMUM)

    def test_vaga_ocupada_por_outro_caminhao_e_recusada(self, fabrica, engine):
        t = montar_terminal()
        outro = t.levar_a(
            t.chegar(C.COMUM), E.NO_PATIO
        )  # ocupa a vaga livre que o domínio escolher
        vaga_ocupada = t.recursos.vaga_da(outro.id).id
        op = t.chegar(C.COMUM)
        preparar(fabrica, t)

        self._recusar(fabrica, engine, t, op, vaga_ocupada)

    def test_vaga_em_manutencao_e_recusada(self, fabrica, engine):
        t, op = _aguardando_entrada(
            fabrica,
            C.COMUM,
            preparar_terminal=lambda t: t.recursos.obter_vaga(V_COMUM).alterar_manutencao(True),
        )
        self._recusar(fabrica, engine, t, op, V_COMUM)

    def test_vaga_de_area_interditada_e_recusada(self, fabrica, engine):
        t, op = _aguardando_entrada(
            fabrica,
            C.COMUM,
            preparar_terminal=lambda t: t.recursos.obter_vaga(V_COMUM).area.alterar_interdicao(
                True, "obra"
            ),
        )
        self._recusar(fabrica, engine, t, op, V_COMUM)

    def test_vaga_inexistente(self, fabrica, engine):
        t, op = _aguardando_entrada(fabrica, C.COMUM)
        self._recusar(fabrica, engine, t, op, uuid4(), erro=NaoEncontrado)

    def test_sem_vaga_fria_livre_a_refrigerada_fica_esperando(self, fabrica, engine):
        t = montar_terminal()
        ocupante = t.levar_a(t.chegar(C.REFRIGERADA), E.NO_PATIO)  # a única vaga fria
        assert t.recursos.vaga_da(ocupante.id).id == V_FRIA
        op = t.chegar(C.REFRIGERADA)
        preparar(fabrica, t)

        self._recusar(fabrica, engine, t, op, V_FRIA)
        self._recusar(fabrica, engine, t, op, V_COMUM)  # e a comum nunca serve (D6)


class TestSemOsPreRequisitos:
    @pytest.mark.parametrize(
        ("kw", "etapa"),
        [
            ({"documentacao_regular": False}, E.AGUARDANDO_DOCUMENTACAO),
            ({"exige_inspecao": True}, E.AGUARDANDO_INSPECAO),
        ],
        ids=["sem documentacao", "sem inspecao"],
    )
    def test_entrada_antes_da_hora_e_recusada_sem_efeito(self, fabrica, engine, kw, etapa):
        t = montar_terminal()
        op = t.chegar(C.COMUM, **kw)
        preparar(fabrica, t)
        assert op.estado is etapa

        with pytest.raises(ErroDeDominio):
            _entrar(fabrica, op.id, V_COMUM, t.recepcao.id)

        assert estado_da_operacao(engine, op.id)[0] == etapa.name
        assert contar(engine, "alocacao") == 0

    def test_ja_no_patio_nao_entra_de_novo(self, fabrica, engine):
        t = montar_terminal()
        op = t.levar_a(t.chegar(C.COMUM), E.NO_PATIO)
        preparar(fabrica, t)
        antes = estado_da_operacao(engine, op.id)

        with pytest.raises(ErroDeDominio):
            _entrar(
                fabrica,
                op.id,
                V_COMUM if t.recursos.vaga_da(op.id).id != V_COMUM else V_PERIGOSA,
                t.recepcao.id,
            )

        assert estado_da_operacao(engine, op.id) == antes
        assert contar(engine, "alocacao", "liberada_em IS NULL") == 1

    def test_operacao_e_responsavel_inexistentes(self, fabrica):
        t, op = _aguardando_entrada(fabrica, C.COMUM)
        with pytest.raises(NaoEncontrado):
            _entrar(fabrica, uuid4(), V_COMUM, t.recepcao.id)
        with pytest.raises(NaoEncontrado):
            _entrar(fabrica, op.id, V_COMUM, uuid4())


class TestRollbackDaEntrada:
    def test_invariante_violada_depois_da_entrada_desfaz_a_operacao_e_a_vaga(
        self, fabrica, engine, monkeypatch
    ):
        t, op = _aguardando_entrada(fabrica, C.COMUM)
        original = ServicoComControleDeFuncao.autorizar_entrada

        def com_defeito(self, operacao, vaga_id, responsavel, ctx):
            vaga = original(self, operacao, vaga_id, responsavel, ctx)
            corromper(
                operacao, estado=E.AGUARDANDO_ENTRADA
            )  # vaga ocupada por quem ainda não entrou
            return vaga

        monkeypatch.setattr(ServicoComControleDeFuncao, "autorizar_entrada", com_defeito)

        with pytest.raises(ErroDeInvariante):
            _entrar(fabrica, op.id, V_COMUM, t.recepcao.id)

        assert estado_da_operacao(engine, op.id) == ("AGUARDANDO_ENTRADA", 1)
        assert contar(engine, "alocacao") == 0
        monkeypatch.undo()
        _entrar(fabrica, op.id, V_COMUM, t.recepcao.id)  # nada ficou preso
        assert estado_da_operacao(engine, op.id)[0] == "NO_PATIO"
