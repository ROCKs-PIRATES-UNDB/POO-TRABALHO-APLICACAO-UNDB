"""Migração 0003 (RF10) sobre dados reais: o que ela preserva, classifica e desfaz."""

from __future__ import annotations

from uuid import UUID

import pytest
from sqlalchemy import create_engine, text

from app.infrastructure.db.migracoes import atualizar, reverter


def _sql(motor, comando: str, **parametros):
    with motor.begin() as con:
        resultado = con.execute(text(comando), parametros)
        return list(resultado.all()) if resultado.returns_rows else []


@pytest.fixture
def motor_em_0002(banco_vazio):
    atualizar(banco_vazio, "0002")
    motor = create_engine(banco_vazio)
    try:
        yield banco_vazio, motor
    finally:
        motor.dispose()


def _semear(motor) -> None:
    area = UUID(int=1)
    _sql(motor, "INSERT INTO area (id, nome) VALUES (:i, 'Pátio A')", i=area)
    _sql(
        motor,
        "INSERT INTO vaga (id, codigo, area_id) VALUES (:i, 'V-01', :a)",
        i=UUID(int=11),
        a=area,
    )
    _sql(
        motor,
        "INSERT INTO doca (id, codigo, area_id) VALUES (:i, 'D-01', :a)",
        i=UUID(int=21),
        a=area,
    )
    for n, nome in enumerate(
        ("Empilhadeira 1", "empilhadeira 2", "Guindaste de descarga 1", "Ponte rolante 1")
    ):
        _sql(
            motor, "INSERT INTO equipamento (id, nome) VALUES (:i, :n)", i=UUID(int=31 + n), n=nome
        )


def test_dados_existentes_ficam_ativos_e_a_categoria_so_vem_de_nome_inequivoco(motor_em_0002):
    url, motor = motor_em_0002
    _semear(motor)
    atualizar(url, "0003")
    assert _sql(motor, "SELECT ativo FROM vaga") == [(True,)]
    assert _sql(motor, "SELECT ativo FROM doca") == [(True,)]
    linhas = _sql(motor, "SELECT nome, ativo, categoria::text FROM equipamento")
    por_nome = {nome: (ativo, categoria) for nome, ativo, categoria in linhas}
    # Sem ORDER BY de texto: a ordem depende da collation do banco (C vs en_US).
    assert len(por_nome) == len(linhas), "os nomes dos equipamentos semeados devem ser únicos"
    assert por_nome == {
        "Empilhadeira 1": (True, "EMPILHADEIRA"),
        "empilhadeira 2": (True, "EMPILHADEIRA"),
        "Guindaste de descarga 1": (True, "GUINDASTE"),
        "Ponte rolante 1": (True, None),  # sem categoria: classificar seria inventar o dado
    }


def test_downgrade_remove_so_o_esquema_e_preserva_os_recursos(motor_em_0002):
    url, motor = motor_em_0002
    _semear(motor)
    atualizar(url, "0003")
    _sql(motor, "UPDATE vaga SET ativo = false")
    reverter(url, "0002")
    colunas = {
        (t, c)
        for t, c in _sql(
            motor,
            "SELECT table_name, column_name FROM information_schema.columns"
            " WHERE table_schema = 'public' AND column_name IN ('ativo', 'categoria')"
            " AND table_name IN ('vaga', 'doca', 'equipamento')",
        )
    }
    assert colunas == set()
    assert _sql(motor, "SELECT count(*) FROM vaga") == [(1,)]
    assert _sql(motor, "SELECT count(*) FROM equipamento") == [(4,)]
    atualizar(url, "0003")  # e sobe de novo sem problema
    assert _sql(motor, "SELECT ativo FROM vaga") == [(True,)]
