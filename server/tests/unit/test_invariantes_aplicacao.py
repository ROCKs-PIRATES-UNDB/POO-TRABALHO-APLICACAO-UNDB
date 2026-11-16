"""M-01 (aplicação): conferir as invariantes antes do commit, com rollback se violadas."""

from __future__ import annotations

import pytest

from app.application.erros import ErroDeInvariante
from app.application.invariantes import confirmar_se_consistente, exigir_invariantes
from app.domain.tipos import EstadoCaminhao as E
from tests.unit.domain.fabrica import montar_terminal


class UowDeTeste:
    """Só o que o mecanismo usa do contrato: ``commit`` e ``rollback``."""

    def __init__(self) -> None:
        self.chamadas: list[str] = []

    def commit(self) -> None:
        self.chamadas.append("commit")

    def rollback(self) -> None:
        self.chamadas.append("rollback")


@pytest.fixture
def t():
    return montar_terminal()


def test_consistente_confirma_e_nao_desfaz(t):
    op = t.levar_a(t.chegar(), E.EM_OPERACAO)
    uow = UowDeTeste()
    confirmar_se_consistente(uow, [op], t.recursos)  # type: ignore[arg-type]
    assert uow.chamadas == ["commit"]


def test_violada_desfaz_nao_confirma_e_levanta_com_as_violacoes(t):
    op = t.levar_a(t.chegar(), E.EM_OPERACAO)
    op.registrar_finalizacao(t.ctx(60), t.operador.id)  # desvio da porta única
    uow = UowDeTeste()
    with pytest.raises(ErroDeInvariante) as info:
        confirmar_se_consistente(uow, [op], t.recursos)  # type: ignore[arg-type]
    assert uow.chamadas == ["rollback"]
    codigos = {v.codigo for v in info.value.violacoes}
    assert {"VAGA_INESPERADA", "DOCA_INESPERADA", "EQUIPAMENTO_INESPERADO"} <= codigos
    assert info.value.codigo == "INVARIANTE_VIOLADA"
    assert "VAGA_INESPERADA" in str(info.value)


def test_pela_porta_unica_nao_ha_violacao(t):
    op = t.levar_a(t.chegar(), E.EM_OPERACAO)
    t.servico.finalizar_operacao(op, t.operador, t.ctx(60))
    exigir_invariantes([op], t.recursos)
    uow = UowDeTeste()
    confirmar_se_consistente(uow, [op], t.recursos)  # type: ignore[arg-type]
    assert uow.chamadas == ["commit"]


def test_a_excecao_carrega_todas_as_violacoes(t):
    op = t.levar_a(t.chegar(), E.EM_OPERACAO)
    op.registrar_finalizacao(t.ctx(60), t.operador.id)
    with pytest.raises(ErroDeInvariante) as info:
        exigir_invariantes([op], t.recursos)
    assert len(info.value.violacoes) == 3
