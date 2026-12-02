"""RF10 · o seed de recursos da demonstração depois que um recurso foi DESATIVADO.

Um recurso desativado sai das listas de ativos, mas o código (vaga, doca) ou o nome (equipamento)
continua reservado, porque o histórico aponta para ele. O seed não pode recriá-lo (o banco recusa
código repetido de vaga e doca; equipamento não tem índice único e duplicaria em silêncio) nem
reativá-lo. PostgreSQL real.
"""

from __future__ import annotations

import pytest

from app.application.acesso import CriarAdministradorInicial
from app.application.casos_de_uso import ComandoDesativarRecurso, DesativarRecurso
from app.application.demonstracao import (
    AREAS,
    DOCAS,
    EQUIPAMENTOS,
    VAGAS,
    CarregarRecursosDeDemonstracao,
)
from app.application.demonstracao_completa import catalogo as cat
from app.application.demonstracao_completa.carregador import CarregarRecursosAdicionais
from app.domain.tipos import TipoRecurso
from tests.integration.apoio_b4 import consultar
from tests.integration.apoio_b5 import SENHAS_DE_TESTE, relogio

# (tipo, tabela, coluna que identifica, valor do seed base, valor do seed adicional)
CASOS = [
    (TipoRecurso.VAGA, "vaga", "codigo", VAGAS[2][0], cat.VAGAS_ADICIONAIS[0][0]),
    (TipoRecurso.DOCA, "doca", "codigo", DOCAS[0][0], cat.DOCAS_ADICIONAIS[0][0]),
    (
        TipoRecurso.EQUIPAMENTO,
        "equipamento",
        "nome",
        EQUIPAMENTOS[0][0],
        cat.EQUIPAMENTOS_ADICIONAIS[0][0],
    ),
]
IDS = ["vaga", "doca", "equipamento"]


@pytest.fixture
def administrador(fabrica):
    return CriarAdministradorInicial(fabrica, relogio(), SENHAS_DE_TESTE).executar(
        "Admin", "admin", "senha-forte-do-admin-1"
    )


def _linhas(engine, tabela: str, coluna: str, valor: str) -> list[tuple[bool]]:
    return consultar(
        engine,
        f"SELECT ativo FROM {tabela} WHERE {coluna} = :v",  # noqa: S608 (nomes constantes)
        v=valor,
    )


def _desativar(fabrica, engine, administrador, tipo, tabela, coluna, valor) -> None:
    (identificador,) = consultar(
        engine,
        f"SELECT id FROM {tabela} WHERE {coluna} = :v",  # noqa: S608
        v=valor,
    )[0]
    DesativarRecurso(fabrica, relogio()).executar(
        ComandoDesativarRecurso(administrador.id, tipo, identificador)
    )
    assert _linhas(engine, tabela, coluna, valor) == [(False,)]


def _totais(engine) -> dict[str, int]:
    return {
        t: consultar(engine, f"SELECT count(*) FROM {t}")[0][0]  # noqa: S608
        for t in ("area", "vaga", "doca", "equipamento")
    }


def test_seed_inicial_e_repetido_sem_alteracoes(fabrica, engine):
    caso = CarregarRecursosDeDemonstracao(fabrica, relogio())
    primeira = caso.executar()
    assert primeira.total == len(AREAS) + len(VAGAS) + len(DOCAS) + len(EQUIPAMENTOS)
    antes = _totais(engine)
    assert caso.executar().total == 0
    assert _totais(engine) == antes


@pytest.mark.parametrize(("tipo", "tabela", "coluna", "base", "_extra"), CASOS, ids=IDS)
def test_seed_base_depois_de_desativar_nao_recria_nem_reativa(
    fabrica, engine, administrador, tipo, tabela, coluna, base, _extra
):
    caso = CarregarRecursosDeDemonstracao(fabrica, relogio())
    caso.executar()
    _desativar(fabrica, engine, administrador, tipo, tabela, coluna, base)
    antes = _totais(engine)

    repetido = caso.executar()  # antes da correção: erro de código repetido (vaga, doca) ou cópia

    assert repetido.total == 0
    assert _totais(engine) == antes
    assert _linhas(engine, tabela, coluna, base) == [(False,)]  # uma linha, ainda desativada


@pytest.mark.parametrize(("tipo", "tabela", "coluna", "_base", "extra"), CASOS, ids=IDS)
def test_seed_adicional_depois_de_desativar_nao_recria_nem_reativa(
    fabrica, engine, administrador, tipo, tabela, coluna, _base, extra
):
    CarregarRecursosDeDemonstracao(fabrica, relogio()).executar()
    adicionais = CarregarRecursosAdicionais(fabrica, relogio())
    adicionais.executar()
    _desativar(fabrica, engine, administrador, tipo, tabela, coluna, extra)
    antes = _totais(engine)

    adicionais.executar()
    CarregarRecursosDeDemonstracao(fabrica, relogio()).executar()

    assert _totais(engine) == antes
    assert _linhas(engine, tabela, coluna, extra) == [(False,)]


def test_desativar_um_de_cada_tipo_e_repetir_os_dois_seeds_nao_muda_nada(
    fabrica, engine, administrador
):
    CarregarRecursosDeDemonstracao(fabrica, relogio()).executar()
    CarregarRecursosAdicionais(fabrica, relogio()).executar()
    for tipo, tabela, coluna, base, extra in CASOS:
        _desativar(fabrica, engine, administrador, tipo, tabela, coluna, base)
        _desativar(fabrica, engine, administrador, tipo, tabela, coluna, extra)
    antes = _totais(engine)
    ativos_antes = consultar(engine, "SELECT count(*) FROM vaga WHERE ativo")

    for _ in range(2):
        assert CarregarRecursosDeDemonstracao(fabrica, relogio()).executar().total == 0
        CarregarRecursosAdicionais(fabrica, relogio()).executar()

    assert _totais(engine) == antes
    assert consultar(engine, "SELECT count(*) FROM vaga WHERE ativo") == ativos_antes
    for _tipo, tabela, coluna, base, extra in CASOS:
        assert _linhas(engine, tabela, coluna, base) == [(False,)]
        assert _linhas(engine, tabela, coluna, extra) == [(False,)]
