"""Autorizar entrada: vaga de pátio adequada à carga."""

from __future__ import annotations

import pytest

from app.domain.compatibilidade import motivo_vaga_indisponivel
from app.domain.tipos import CaracteristicaCarga as C
from app.domain.tipos import EstadoCaminhao as E
from app.domain.tipos import EstadoRecurso, TipoEvento
from tests.unit.domain.fabrica import uid


def test_entrada_ocupa_a_vaga_e_leva_ao_patio(t):
    operacao = t.chegar()
    vaga = t.servico.autorizar_entrada(operacao, t.vaga_comum.id, t.recepcao, t.ctx(3))
    assert operacao.estado is E.NO_PATIO
    assert vaga is t.vaga_comum
    assert vaga.estado is EstadoRecurso.OCUPADO and vaga.operacao_id == operacao.id
    assert t.recursos.vaga_da(operacao.id) is vaga
    assert t.eventos(operacao) == ["CHEGADA", "ALOCACAO_RECURSO", "MUDANCA_ESTADO"]
    assert operacao.historico[1].descricao == "Vaga de pátio alocada na entrada."


@pytest.mark.parametrize(
    "estado",
    [E.AGUARDANDO_DOCUMENTACAO, E.AGUARDANDO_INSPECAO, E.NO_PATIO, E.EM_OPERACAO, E.FINALIZADO],
)
def test_so_quando_aguarda_entrada(t, estado):
    operacao = t.chegar(
        documentacao_regular=estado is not E.AGUARDANDO_DOCUMENTACAO,
        exige_inspecao=estado is E.AGUARDANDO_INSPECAO,
    )
    t.levar_a(operacao, estado)
    outra_vaga = t.recursos.vagas[2]
    erro = t.exigir_recusa_sem_efeito(
        lambda: t.servico.autorizar_entrada(operacao, outra_vaga.id, t.recepcao, t.ctx(9))
    )
    assert erro.mensagem == "Operação não está liberada para entrada."


def test_vaga_inexistente(t):
    operacao = t.chegar()
    erro = t.exigir_recusa_sem_efeito(
        lambda: t.servico.autorizar_entrada(operacao, uid(999), t.recepcao, t.ctx(1))
    )
    assert erro.mensagem == "Vaga não encontrada." and erro.codigo == "NAO_ENCONTRADO"


def test_vaga_ocupada_e_recusada(t):
    t.levar_a(t.chegar(), E.NO_PATIO)  # ocupa V-01
    segunda = t.chegar()
    erro = t.exigir_recusa_sem_efeito(
        lambda: t.servico.autorizar_entrada(segunda, t.vaga_comum.id, t.recepcao, t.ctx(1))
    )
    assert erro.mensagem == "Vaga indisponível ou inadequada para a carga. Motivo: Ocupada."


def test_vaga_em_manutencao_e_recusada(t):
    t.vaga_comum.alterar_manutencao(True)
    operacao = t.chegar()
    t.exigir_recusa_sem_efeito(
        lambda: t.servico.autorizar_entrada(operacao, t.vaga_comum.id, t.recepcao, t.ctx(1))
    )


def test_area_interditada_e_recusada(t):
    t.recursos.alterar_interdicao(t.area_comum.id, True, "Obra")
    operacao = t.chegar()
    t.exigir_recusa_sem_efeito(
        lambda: t.servico.autorizar_entrada(operacao, t.vaga_comum.id, t.recepcao, t.ctx(1))
    )


def test_carga_refrigerada_nao_entra_em_area_sem_refrigeracao(t):
    """D6 (regra atual, rígida): vaga comum recusada; a vaga da câmara fria é aceita."""
    operacao = t.chegar(C.REFRIGERADA)
    t.exigir_recusa_sem_efeito(
        lambda: t.servico.autorizar_entrada(operacao, t.vaga_comum.id, t.recepcao, t.ctx(1))
    )
    t.servico.autorizar_entrada(operacao, t.vaga_fria.id, t.recepcao, t.ctx(2))
    assert operacao.estado is E.NO_PATIO


def test_carga_perigosa_so_em_area_autorizada(t):
    operacao = t.chegar(C.PERIGOSA)
    t.exigir_recusa_sem_efeito(
        lambda: t.servico.autorizar_entrada(operacao, t.vaga_comum.id, t.recepcao, t.ctx(1))
    )
    t.servico.autorizar_entrada(operacao, t.vaga_perigosa.id, t.recepcao, t.ctx(2))
    assert operacao.estado is E.NO_PATIO


def test_carga_comum_pode_usar_area_refrigerada(t):
    operacao = t.chegar()
    t.servico.autorizar_entrada(operacao, t.vaga_fria.id, t.recepcao, t.ctx(1))
    assert operacao.estado is E.NO_PATIO


def test_refrigerada_e_perigosa_exige_area_com_as_duas_condicoes(t):
    operacao = t.chegar(C.REFRIGERADA, C.PERIGOSA)
    for vaga in t.recursos.vagas:
        t.exigir_recusa_sem_efeito(
            lambda v=vaga: t.servico.autorizar_entrada(operacao, v.id, t.recepcao, t.ctx(1))
        )
    t.area_fria.autorizada_carga_perigosa = True
    t.servico.autorizar_entrada(operacao, t.vaga_fria.id, t.recepcao, t.ctx(2))


def test_o_evento_de_alocacao_vem_antes_da_mudanca_de_estado(t):
    operacao = t.chegar()
    t.servico.autorizar_entrada(operacao, t.vaga_comum.id, t.recepcao, t.ctx(1))
    tipos = [e.tipo for e in operacao.historico]
    assert tipos.index(TipoEvento.ALOCACAO_RECURSO) < tipos.index(TipoEvento.MUDANCA_ESTADO)


# --- M8.1: o motivo da recusa é o do domínio (o mesmo que a consulta de opções mostra) ----------
PREFIXO = "Vaga indisponível ou inadequada para a carga. Motivo: "
SEM_REFRIGERACAO = "Área sem refrigeração"
SEM_AUTORIZACAO = "Área não autorizada para carga perigosa"


def _recusa(t, operacao, vaga):
    return t.exigir_recusa_sem_efeito(
        lambda: t.servico.autorizar_entrada(operacao, vaga.id, t.recepcao, t.ctx(1))
    )


def test_recusa_por_manutencao_traz_o_motivo(t):
    t.vaga_comum.alterar_manutencao(True)
    assert _recusa(t, t.chegar(), t.vaga_comum).mensagem == PREFIXO + "Em manutenção."


def test_recusa_por_area_interditada_traz_o_motivo(t):
    t.recursos.alterar_interdicao(t.area_comum.id, True, "Obra")
    assert _recusa(t, t.chegar(), t.vaga_comum).mensagem == PREFIXO + "Área interditada."


def test_recusa_de_refrigerada_em_area_comum_traz_o_motivo(t):
    erro = _recusa(t, t.chegar(C.REFRIGERADA), t.vaga_comum)
    assert erro.mensagem == PREFIXO + SEM_REFRIGERACAO + "."


def test_recusa_de_perigosa_em_area_comum_traz_o_motivo(t):
    erro = _recusa(t, t.chegar(C.PERIGOSA), t.vaga_comum)
    assert erro.mensagem == PREFIXO + SEM_AUTORIZACAO + "."


@pytest.mark.parametrize(
    ("caracteristicas", "esperado"),
    [
        # (comum, fria, perigosa): o primeiro motivo que o domínio encontra, ou None
        ((C.COMUM,), (None, None, None)),
        ((C.FRAGIL,), (None, None, None)),
        ((C.PRIORITARIA,), (None, None, None)),
        ((C.FRAGIL, C.PRIORITARIA), (None, None, None)),
        ((C.REFRIGERADA,), (SEM_REFRIGERACAO, None, SEM_REFRIGERACAO)),
        ((C.REFRIGERADA, C.FRAGIL), (SEM_REFRIGERACAO, None, SEM_REFRIGERACAO)),
        ((C.REFRIGERADA, C.PRIORITARIA), (SEM_REFRIGERACAO, None, SEM_REFRIGERACAO)),
        ((C.PERIGOSA,), (SEM_AUTORIZACAO, SEM_AUTORIZACAO, None)),
        ((C.PERIGOSA, C.FRAGIL), (SEM_AUTORIZACAO, SEM_AUTORIZACAO, None)),
        ((C.PERIGOSA, C.PRIORITARIA), (SEM_AUTORIZACAO, SEM_AUTORIZACAO, None)),
        # as duas exigências: nenhuma área do cenário atende; em área comum só o 1º motivo aparece
        ((C.REFRIGERADA, C.PERIGOSA), (SEM_REFRIGERACAO, SEM_AUTORIZACAO, SEM_REFRIGERACAO)),
    ],
)
def test_motivo_por_combinacao_de_caracteristicas(t, caracteristicas, esperado):
    carga = t.chegar(*caracteristicas).carga
    obtido = tuple(
        motivo_vaga_indisponivel(v, carga) for v in (t.vaga_comum, t.vaga_fria, t.vaga_perigosa)
    )
    assert obtido == esperado


def test_motivo_da_interdicao_vem_antes_dos_da_carga(t):
    t.recursos.alterar_interdicao(t.area_fria.id, True, "Obra")
    carga = t.chegar(C.REFRIGERADA, C.PERIGOSA).carga
    assert motivo_vaga_indisponivel(t.vaga_fria, carga) == "Área interditada"


def test_motivo_de_estado_vem_antes_do_da_area(t):
    t.vaga_comum.alterar_manutencao(True)
    carga = t.chegar(C.REFRIGERADA).carga
    assert motivo_vaga_indisponivel(t.vaga_comum, carga) == "Em manutenção"
