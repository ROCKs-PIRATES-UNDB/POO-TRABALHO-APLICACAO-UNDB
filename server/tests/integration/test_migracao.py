"""A migração: sobe, desce, sobe de novo, e bate com os modelos e com o domínio."""

from __future__ import annotations

from enum import Enum

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import CheckConstraint, create_engine, inspect, text

from app.domain import tipos
from app.infrastructure.db import modelos  # noqa: F401
from app.infrastructure.db.base import Base, InstanteUTC
from app.infrastructure.db.migracoes import atualizar, configuracao, reverter

TABELAS = {
    "transportadora", "motorista", "caminhao", "funcionario",
    "area", "vaga", "doca", "equipamento",
    "operacao", "inspecao", "ocorrencia", "interrupcao", "historico_evento",
    "alocacao", "politica_fila", "politica_fila_peso",
    "credencial",
}  # fmt: skip

# tipo no PostgreSQL -> enum do domínio. Os rótulos no banco são os NOMES dos membros.
ENUMS: dict[str, type[Enum]] = {
    "tipo_operacao": tipos.TipoOperacao,
    "caracteristica_carga": tipos.CaracteristicaCarga,
    "estado_caminhao": tipos.EstadoCaminhao,
    "estado_ocorrencia": tipos.EstadoOcorrencia,
    "severidade_ocorrencia": tipos.SeveridadeOcorrencia,
    "impacto_ocorrencia": tipos.ImpactoOcorrencia,
    "tipo_ocorrencia": tipos.TipoOcorrencia,
    "funcao_funcionario": tipos.FuncaoFuncionario,
    "tipo_evento": tipos.TipoEvento,
    "desfecho_interrupcao": tipos.DesfechoInterrupcao,
    "categoria_equipamento": tipos.CategoriaEquipamento,
}

# Enums do domínio que, de propósito, NÃO existem no banco.
ENUMS_FORA_DO_BANCO = {
    tipos.EstadoRecurso: "OCUPADO é derivado de alocacao; manutenção é um booleano",
    tipos.TipoRecurso: "o recurso afetado é uma chave estrangeira real (ocorrencia, alocacao)",
    tipos.AcaoOperacao: "ações são comportamento da máquina de estados, não dado",
}


def _objetos(engine) -> dict[str, set[str]]:  # noqa: ANN001
    with engine.connect() as con:
        consulta = {
            "tabelas": "SELECT tablename FROM pg_tables WHERE schemaname='public'"
            " AND tablename <> 'alembic_version'",
            "tipos": "SELECT t.typname FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace"
            " WHERE n.nspname='public' AND t.typtype='e'",
            "funcoes": "SELECT p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace"
            " WHERE n.nspname='public'",
        }
        return {k: {r[0] for r in con.execute(text(sql))} for k, sql in consulta.items()}


def test_sobe_desce_e_sobe_de_novo(banco_vazio):
    motor = create_engine(banco_vazio)
    try:
        assert _objetos(motor) == {"tabelas": set(), "tipos": set(), "funcoes": set()}

        atualizar(banco_vazio)
        depois_de_subir = _objetos(motor)
        assert depois_de_subir["tabelas"] == TABELAS
        assert depois_de_subir["tipos"] == set(ENUMS)
        assert len(depois_de_subir["funcoes"]) == 5

        reverter(banco_vazio)
        assert _objetos(motor) == {"tabelas": set(), "tipos": set(), "funcoes": set()}

        atualizar(banco_vazio)
        assert _objetos(motor) == depois_de_subir
        atualizar(banco_vazio)  # idempotente: já está na cabeça
        assert _objetos(motor) == depois_de_subir
    finally:
        motor.dispose()


def test_a_migracao_bate_com_os_modelos(banco_vazio):
    """Nenhuma diferença entre o que a migração criou e o que o ORM declara."""
    atualizar(banco_vazio)
    motor = create_engine(banco_vazio)
    try:
        with motor.connect() as con:
            contexto = MigrationContext.configure(con, opts={"compare_type": True})
            assert compare_metadata(contexto, Base.metadata) == []
    finally:
        motor.dispose()


def test_restricoes_check_dos_modelos_existem_no_banco(banco_vazio):
    """O Alembic não compara CHECK; este teste compara pelo nome e pela expressão."""
    atualizar(banco_vazio)
    esperadas = {
        c.name
        for tabela in Base.metadata.tables.values()
        for c in tabela.constraints
        if isinstance(c, CheckConstraint)
    }
    motor = create_engine(banco_vazio)
    try:
        with motor.connect() as con:
            existentes = {
                r[0]
                for r in con.execute(
                    text(
                        "SELECT c.conname FROM pg_constraint c JOIN pg_namespace n"
                        " ON n.oid = c.connamespace WHERE c.contype = 'c' AND n.nspname = 'public'"
                    )
                )
            }
        assert esperadas, "nenhum CHECK declarado nos modelos?"
        assert esperadas == existentes
    finally:
        motor.dispose()


def test_rotulos_dos_enums_sao_os_nomes_dos_membros_do_dominio(engine):
    with engine.connect() as con:
        for tipo, enum_python in ENUMS.items():
            rotulos = [
                r[0]
                for r in con.execute(
                    text(
                        "SELECT e.enumlabel FROM pg_enum e JOIN pg_type t ON t.oid=e.enumtypid"
                        " WHERE t.typname = :t ORDER BY e.enumsortorder"
                    ),
                    {"t": tipo},
                )
            ]
            assert rotulos == [m.name for m in enum_python], tipo


def test_todo_enum_do_dominio_esta_no_banco_ou_tem_motivo_para_nao_estar():
    do_dominio = {
        obj
        for obj in vars(tipos).values()
        if isinstance(obj, type) and issubclass(obj, Enum) and obj is not Enum
    }
    assert do_dominio == set(ENUMS.values()) | set(ENUMS_FORA_DO_BANCO)


def test_toda_data_e_timestamptz(engine):
    do_modelo = {
        (tabela.name, coluna.name)
        for tabela in Base.metadata.tables.values()
        for coluna in tabela.columns
        if isinstance(coluna.type, InstanteUTC)
    }
    with engine.connect() as con:
        tipos_de_data = {
            tuple(r)
            for r in con.execute(
                text(
                    "SELECT table_name, column_name, data_type FROM information_schema.columns"
                    " WHERE table_schema='public' AND data_type LIKE 'timestamp%'"
                    " AND table_name <> 'alembic_version'"
                )
            )
        }
    assert do_modelo and {(t, c) for t, c, _ in tipos_de_data} == do_modelo
    assert {d for _, _, d in tipos_de_data} == {"timestamp with time zone"}


def test_indices_parciais_chave_existem_com_o_predicado_certo(engine):
    with engine.connect() as con:
        definicoes = dict(
            con.execute(
                text("SELECT indexname, indexdef FROM pg_indexes WHERE schemaname='public'")
            ).all()
        )
    assert "WHERE (estado <> 'FINALIZADO'" in definicoes["uq_operacao_ativa_por_caminhao"]
    for nome in (
        "uq_alocacao_vaga_aberta",
        "uq_alocacao_doca_aberta",
        "uq_alocacao_equipamento_aberto",
    ):
        assert "UNIQUE" in definicoes[nome] and "WHERE (liberada_em IS NULL)" in definicoes[nome]
    assert "UNIQUE" in definicoes["uq_interrupcao_aberta_por_operacao"]


def test_gera_o_sql_offline(banco_vazio, capsys):
    """``alembic upgrade head --sql`` (sem conectar para executar) produz o DDL."""
    command.upgrade(configuracao(banco_vazio), "head", sql=True)
    sql = capsys.readouterr().out
    assert "CREATE TYPE estado_caminhao" in sql
    assert "uq_operacao_ativa_por_caminhao" in sql
    assert "CREATE TRIGGER trg_alocacao_historico" in sql


def test_a_inspecao_do_banco_ve_as_17_tabelas(engine):
    assert set(inspect(engine).get_table_names()) - {"alembic_version"} == TABELAS


@pytest.mark.parametrize("tabela", sorted(TABELAS))
def test_toda_tabela_tem_chave_primaria(engine, tabela):
    assert inspect(engine).get_pk_constraint(tabela)["constrained_columns"]
