"""Esquema inicial do terminal portuário (B3).

Cria os tipos enumerados, as 16 tabelas, as restrições e os gatilhos de integridade.

Esta revisão é autocontida de propósito: não importa nada de ``app`` (o histórico de migrações não
pode mudar quando o código muda). Os rótulos dos enums são os NOMES dos membros dos enums do
domínio; ``tests/integration/test_migracao.py`` confere que continuam iguais.

Gatilhos (o que CHECK e índices não alcançam):

- ``trg_*_imutavel``: ``historico_evento``, ``inspecao`` e a política de fila são somente de
  inserção (UPDATE e DELETE são recusados).
- ``trg_alocacao_historico`` e ``trg_interrupcao_historico``: nunca se apaga; só se *fecha* uma vez.
- ``trg_alocacao_recurso_em_servico`` e ``trg_*_manutencao``: recurso em manutenção não recebe
  alocação e recurso com alocação aberta não entra em manutenção (a trava ``FOR SHARE`` fecha a
  corrida entre as duas ações).

Revision ID: 0001
Revises:
Create Date: 2026-11-13
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _enum(nome: str) -> postgresql.ENUM:
    """Referência a um tipo que já existe (criado em ``_criar_tipos``)."""
    return postgresql.ENUM(name=nome, create_type=False)


TIPOS = {
    "tipo_operacao": ("CARGA", "DESCARGA"),
    "caracteristica_carga": ("COMUM", "FRAGIL", "REFRIGERADA", "PERIGOSA", "PRIORITARIA"),
    "estado_caminhao": (
        "AGUARDANDO_DOCUMENTACAO",
        "AGUARDANDO_INSPECAO",
        "AGUARDANDO_ENTRADA",
        "NO_PATIO",
        "AGUARDANDO_RECURSO",
        "EM_OPERACAO",
        "AGUARDANDO_LIBERACAO",
        "FINALIZADO",
    ),
    "estado_ocorrencia": ("ABERTA", "RESOLVIDA"),
    "severidade_ocorrencia": ("BAIXA", "MEDIA", "ALTA", "CRITICA"),
    "impacto_ocorrencia": ("OPERACAO", "RECURSO", "SEGURANCA", "AMBIENTAL", "OUTRO"),
    "tipo_ocorrencia": (
        "EQUIPAMENTO_QUEBRADO",
        "DOCUMENTACAO_IRREGULAR",
        "CARGA_DIVERGENTE",
        "ACIDENTE",
        "AREA_INTERDITADA",
        "ATRASO",
        "CANCELAMENTO",
    ),
    "funcao_funcionario": ("RECEPCAO", "INSPETOR", "OPERADOR", "SUPERVISOR", "ADMINISTRADOR"),
    "tipo_evento": (
        "MUDANCA_ESTADO",
        "ALOCACAO_RECURSO",
        "OCORRENCIA",
        "INSPECAO",
        "OPERACAO_INICIADA",
        "OPERACAO_FINALIZADA",
        "CHEGADA",
    ),
    "desfecho_interrupcao": ("RETOMADA", "CANCELAMENTO"),
}

FUNCOES = (
    "fn_historico_imutavel",
    "fn_historico_so_fecha",
    "fn_alocacao_exige_recurso_em_servico",
    "fn_recurso_manutencao_sem_alocacao",
)

SQL_FUNCOES = [
    # Somente inserção.
    """
    CREATE FUNCTION fn_historico_imutavel() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'A tabela % é somente de inserção: % recusado.', TG_TABLE_NAME, TG_OP
            USING ERRCODE = 'restrict_violation', CONSTRAINT = TG_NAME;
    END;
    $$
    """,
    # Inserção + fechamento único. Argumentos do gatilho: colunas de fechamento; a primeira
    # indica se o registro já foi fechado.
    """
    CREATE FUNCTION fn_historico_so_fecha() RETURNS trigger
    LANGUAGE plpgsql AS $$
    DECLARE
        antigo jsonb;
        novo jsonb;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'A tabela % guarda histórico: DELETE recusado.', TG_TABLE_NAME
                USING ERRCODE = 'restrict_violation', CONSTRAINT = TG_NAME;
        END IF;
        antigo := to_jsonb(OLD);
        novo := to_jsonb(NEW);
        IF (antigo - TG_ARGV) IS DISTINCT FROM (novo - TG_ARGV) THEN
            RAISE EXCEPTION 'A tabela % só permite alterar % (fechamento).', TG_TABLE_NAME, TG_ARGV
                USING ERRCODE = 'restrict_violation', CONSTRAINT = TG_NAME;
        END IF;
        IF antigo ->> TG_ARGV[0] IS NOT NULL THEN
            RAISE EXCEPTION 'Registro de % já fechado: não pode mais ser alterado.', TG_TABLE_NAME
                USING ERRCODE = 'restrict_violation', CONSTRAINT = TG_NAME;
        END IF;
        RETURN NEW;
    END;
    $$
    """,
    # Alocação aberta em recurso em manutenção é recusada. FOR SHARE trava a linha do recurso até
    # o fim da transação: uma manutenção concorrente espera e então enxerga a alocação.
    """
    CREATE FUNCTION fn_alocacao_exige_recurso_em_servico() RETURNS trigger
    LANGUAGE plpgsql AS $$
    DECLARE
        manutencao boolean;
    BEGIN
        IF NEW.liberada_em IS NOT NULL THEN
            RETURN NEW;
        END IF;
        IF NEW.vaga_id IS NOT NULL THEN
            SELECT em_manutencao INTO manutencao FROM vaga WHERE id = NEW.vaga_id FOR SHARE;
        ELSIF NEW.doca_id IS NOT NULL THEN
            SELECT em_manutencao INTO manutencao FROM doca WHERE id = NEW.doca_id FOR SHARE;
        ELSIF NEW.equipamento_id IS NOT NULL THEN
            SELECT em_manutencao INTO manutencao
                FROM equipamento WHERE id = NEW.equipamento_id FOR SHARE;
        END IF;
        IF manutencao THEN
            RAISE EXCEPTION 'Recurso em manutenção não pode ser alocado.'
                USING ERRCODE = 'check_violation', CONSTRAINT = TG_NAME;
        END IF;
        RETURN NEW;
    END;
    $$
    """,
    # Recurso com alocação aberta não entra em manutenção. TG_ARGV[0] = coluna de ``alocacao``.
    """
    CREATE FUNCTION fn_recurso_manutencao_sem_alocacao() RETURNS trigger
    LANGUAGE plpgsql AS $$
    DECLARE
        ocupado boolean;
    BEGIN
        IF NEW.em_manutencao AND NOT OLD.em_manutencao THEN
            EXECUTE format(
                'SELECT EXISTS (SELECT 1 FROM alocacao WHERE %I = $1 AND liberada_em IS NULL)',
                TG_ARGV[0]
            ) INTO ocupado USING NEW.id;
            IF ocupado THEN
                RAISE EXCEPTION 'Recurso ocupado não pode entrar em manutenção.'
                    USING ERRCODE = 'check_violation', CONSTRAINT = TG_NAME;
            END IF;
        END IF;
        RETURN NEW;
    END;
    $$
    """,
]

SQL_GATILHOS = [
    "CREATE TRIGGER trg_historico_evento_imutavel BEFORE UPDATE OR DELETE ON historico_evento"
    " FOR EACH ROW EXECUTE FUNCTION fn_historico_imutavel()",
    "CREATE TRIGGER trg_inspecao_imutavel BEFORE UPDATE OR DELETE ON inspecao"
    " FOR EACH ROW EXECUTE FUNCTION fn_historico_imutavel()",
    "CREATE TRIGGER trg_politica_fila_imutavel BEFORE UPDATE OR DELETE ON politica_fila"
    " FOR EACH ROW EXECUTE FUNCTION fn_historico_imutavel()",
    "CREATE TRIGGER trg_politica_fila_peso_imutavel BEFORE UPDATE OR DELETE ON politica_fila_peso"
    " FOR EACH ROW EXECUTE FUNCTION fn_historico_imutavel()",
    "CREATE TRIGGER trg_alocacao_historico BEFORE UPDATE OR DELETE ON alocacao"
    " FOR EACH ROW EXECUTE FUNCTION fn_historico_so_fecha('liberada_em')",
    "CREATE TRIGGER trg_interrupcao_historico BEFORE UPDATE OR DELETE ON interrupcao"
    " FOR EACH ROW EXECUTE FUNCTION fn_historico_so_fecha('encerrada_em', 'desfecho')",
    "CREATE TRIGGER trg_alocacao_recurso_em_servico BEFORE INSERT ON alocacao"
    " FOR EACH ROW EXECUTE FUNCTION fn_alocacao_exige_recurso_em_servico()",
    "CREATE TRIGGER trg_vaga_manutencao BEFORE UPDATE OF em_manutencao ON vaga"
    " FOR EACH ROW EXECUTE FUNCTION fn_recurso_manutencao_sem_alocacao('vaga_id')",
    "CREATE TRIGGER trg_doca_manutencao BEFORE UPDATE OF em_manutencao ON doca"
    " FOR EACH ROW EXECUTE FUNCTION fn_recurso_manutencao_sem_alocacao('doca_id')",
    "CREATE TRIGGER trg_equipamento_manutencao BEFORE UPDATE OF em_manutencao ON equipamento"
    " FOR EACH ROW EXECUTE FUNCTION fn_recurso_manutencao_sem_alocacao('equipamento_id')",
]

# Ordem inversa de dependência (filhas antes das mães).
TABELAS = (
    "interrupcao",
    "ocorrencia",
    "inspecao",
    "historico_evento",
    "alocacao",
    "politica_fila_peso",
    "operacao",
    "politica_fila",
    "vaga",
    "doca",
    "caminhao",
    "transportadora",
    "motorista",
    "funcionario",
    "equipamento",
    "area",
)


def upgrade() -> None:
    for nome, rotulos in TIPOS.items():
        lista = ", ".join(f"'{rotulo}'" for rotulo in rotulos)
        op.execute(f"CREATE TYPE {nome} AS ENUM ({lista})")

    op.create_table(
        "area",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("nome", sa.Text(), nullable=False),
        sa.Column("refrigerada", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "autorizada_carga_perigosa",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("interditada", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("motivo_interdicao", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "motivo_interdicao IS NULL OR motivo_interdicao ~ '\\S'",
            name=op.f("ck_area_motivo_preenchido"),
        ),
        sa.CheckConstraint(
            "interditada OR motivo_interdicao IS NULL",
            name=op.f("ck_area_motivo_so_se_interditada"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_area")),
    )
    op.create_table(
        "equipamento",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("nome", sa.Text(), nullable=False),
        sa.Column(
            "tipos_compativeis",
            postgresql.ARRAY(_enum("tipo_operacao")),
            server_default=sa.text("ARRAY['CARGA','DESCARGA']::tipo_operacao[]"),
            nullable=False,
        ),
        sa.Column(
            "aceita_carga_fragil", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("em_manutencao", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_equipamento")),
    )
    op.create_table(
        "funcionario",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("nome", sa.Text(), nullable=False),
        sa.Column("funcao", _enum("funcao_funcionario"), nullable=False),
        sa.Column(
            "habilitacoes",
            postgresql.ARRAY(_enum("tipo_operacao")),
            server_default=sa.text("'{}'::tipo_operacao[]"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_funcionario")),
    )
    op.create_table(
        "motorista",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("nome", sa.Text(), nullable=False),
        sa.Column("documento", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "nome ~ '\\S' AND documento ~ '\\S'", name=op.f("ck_motorista_dados_preenchidos")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_motorista")),
    )
    op.create_table(
        "transportadora",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("nome", sa.Text(), nullable=False),
        sa.CheckConstraint("nome ~ '\\S'", name=op.f("ck_transportadora_nome_preenchido")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transportadora")),
    )
    op.create_table(
        "caminhao",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("placa", sa.Text(), nullable=False),
        sa.Column("transportadora_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            r"placa <> '' AND placa = upper(placa) AND placa !~ '^\s|\s$'",
            name=op.f("ck_caminhao_placa_normalizada"),
        ),
        sa.ForeignKeyConstraint(
            ["transportadora_id"],
            ["transportadora.id"],
            name=op.f("fk_caminhao_transportadora_id_transportadora"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_caminhao")),
        sa.UniqueConstraint("placa", name=op.f("uq_caminhao_placa")),
    )
    op.create_index(
        op.f("ix_caminhao_transportadora_id"), "caminhao", ["transportadora_id"], unique=False
    )
    op.create_table(
        "doca",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("codigo", sa.Text(), nullable=False),
        sa.Column("area_id", sa.Uuid(), nullable=False),
        sa.Column("tipo", _enum("tipo_operacao"), nullable=True),
        sa.Column("em_manutencao", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.ForeignKeyConstraint(
            ["area_id"], ["area.id"], name=op.f("fk_doca_area_id_area"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_doca")),
    )
    op.create_index(op.f("ix_doca_area_id"), "doca", ["area_id"], unique=False)
    op.create_table(
        "politica_fila",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("ordem", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("bonus_por_minuto", sa.Double(), nullable=False),
        sa.Column("definida_em", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("definida_por", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "bonus_por_minuto > 0 AND bonus_por_minuto < 'Infinity'::double precision",
            name=op.f("ck_politica_fila_bonus_positivo"),
        ),
        sa.ForeignKeyConstraint(
            ["definida_por"],
            ["funcionario.id"],
            name=op.f("fk_politica_fila_definida_por_funcionario"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_politica_fila")),
    )
    op.create_table(
        "vaga",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("codigo", sa.Text(), nullable=False),
        sa.Column("area_id", sa.Uuid(), nullable=False),
        sa.Column("em_manutencao", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.ForeignKeyConstraint(
            ["area_id"], ["area.id"], name=op.f("fk_vaga_area_id_area"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_vaga")),
    )
    op.create_index(op.f("ix_vaga_area_id"), "vaga", ["area_id"], unique=False)
    op.create_table(
        "operacao",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("caminhao_id", sa.Uuid(), nullable=False),
        sa.Column("motorista_id", sa.Uuid(), nullable=False),
        sa.Column("tipo", _enum("tipo_operacao"), nullable=False),
        sa.Column("descricao_carga", sa.Text(), nullable=False),
        sa.Column(
            "caracteristicas", postgresql.ARRAY(_enum("caracteristica_carga")), nullable=False
        ),
        sa.Column("chegada_em", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("estado", _enum("estado_caminhao"), nullable=False),
        sa.Column("documentacao_regular", sa.Boolean(), nullable=False),
        sa.Column("exige_inspecao", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("responsavel_id", sa.Uuid(), nullable=True),
        sa.Column("iniciada_em", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("finalizada_em", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("cancelada", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("motivo_cancelamento", sa.Text(), nullable=True),
        sa.Column(
            "tempo_operado", sa.Interval(), server_default=sa.text("interval '0'"), nullable=False
        ),
        sa.Column("trecho_iniciado_em", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("versao", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.CheckConstraint(
            "(estado = 'EM_OPERACAO') = (trecho_iniciado_em IS NOT NULL)",
            name=op.f("ck_operacao_trecho_so_em_operacao"),
        ),
        sa.CheckConstraint(
            "NOT (caracteristicas @> ARRAY['COMUM']::caracteristica_carga[]"
            " AND cardinality(caracteristicas) > 1)",
            name=op.f("ck_operacao_comum_e_exclusiva"),
        ),
        sa.CheckConstraint(
            "NOT cancelada OR (motivo_cancelamento IS NOT NULL AND motivo_cancelamento ~ '\\S')",
            name=op.f("ck_operacao_cancelamento_com_motivo"),
        ),
        sa.CheckConstraint(
            "descricao_carga ~ '\\S'", name=op.f("ck_operacao_descricao_carga_preenchida")
        ),
        sa.CheckConstraint(
            "estado <> 'EM_OPERACAO' OR iniciada_em IS NOT NULL",
            name=op.f("ck_operacao_em_operacao_tem_inicio"),
        ),
        sa.CheckConstraint(
            "tempo_operado >= interval '0'", name=op.f("ck_operacao_tempo_operado_nao_negativo")
        ),
        sa.CheckConstraint(
            "cardinality(caracteristicas) >= 1", name=op.f("ck_operacao_caracteristica_obrigatoria")
        ),
        sa.ForeignKeyConstraint(
            ["caminhao_id"],
            ["caminhao.id"],
            name=op.f("fk_operacao_caminhao_id_caminhao"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["motorista_id"],
            ["motorista.id"],
            name=op.f("fk_operacao_motorista_id_motorista"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["responsavel_id"],
            ["funcionario.id"],
            name=op.f("fk_operacao_responsavel_id_funcionario"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_operacao")),
    )
    op.create_index(
        "ix_operacao_caminhao_chegada", "operacao", ["caminhao_id", "chegada_em"], unique=False
    )
    op.create_index(op.f("ix_operacao_motorista_id"), "operacao", ["motorista_id"], unique=False)
    op.create_index(
        "ix_operacao_na_fila",
        "operacao",
        ["chegada_em"],
        unique=False,
        postgresql_where=sa.text(
            "estado IN ('AGUARDANDO_ENTRADA', 'NO_PATIO', 'AGUARDANDO_RECURSO')"
        ),
    )
    op.create_index(
        op.f("ix_operacao_responsavel_id"), "operacao", ["responsavel_id"], unique=False
    )
    op.create_index(
        "uq_operacao_ativa_por_caminhao",
        "operacao",
        ["caminhao_id"],
        unique=True,
        postgresql_where=sa.text("estado <> 'FINALIZADO'"),
    )
    op.create_table(
        "politica_fila_peso",
        sa.Column("politica_id", sa.Uuid(), nullable=False),
        sa.Column("caracteristica", _enum("caracteristica_carga"), nullable=False),
        sa.Column("peso", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["politica_id"],
            ["politica_fila.id"],
            name=op.f("fk_politica_fila_peso_politica_id_politica_fila"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint(
            "politica_id", "caracteristica", name=op.f("pk_politica_fila_peso")
        ),
    )
    op.create_table(
        "alocacao",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("operacao_id", sa.Uuid(), nullable=False),
        sa.Column("vaga_id", sa.Uuid(), nullable=True),
        sa.Column("doca_id", sa.Uuid(), nullable=True),
        sa.Column("equipamento_id", sa.Uuid(), nullable=True),
        sa.Column("alocada_em", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("liberada_em", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.CheckConstraint(
            "num_nonnulls(vaga_id, doca_id, equipamento_id) = 1",
            name=op.f("ck_alocacao_exatamente_um_recurso"),
        ),
        sa.ForeignKeyConstraint(
            ["doca_id"], ["doca.id"], name=op.f("fk_alocacao_doca_id_doca"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["equipamento_id"],
            ["equipamento.id"],
            name=op.f("fk_alocacao_equipamento_id_equipamento"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["operacao_id"],
            ["operacao.id"],
            name=op.f("fk_alocacao_operacao_id_operacao"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["vaga_id"], ["vaga.id"], name=op.f("fk_alocacao_vaga_id_vaga"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_alocacao")),
    )
    op.create_index(
        "ix_alocacao_operacao_alocada_em", "alocacao", ["operacao_id", "alocada_em"], unique=False
    )
    op.create_index(
        "uq_alocacao_doca_aberta",
        "alocacao",
        ["doca_id"],
        unique=True,
        postgresql_where=sa.text("liberada_em IS NULL"),
    )
    op.create_index(
        "uq_alocacao_equipamento_aberto",
        "alocacao",
        ["equipamento_id"],
        unique=True,
        postgresql_where=sa.text("liberada_em IS NULL"),
    )
    op.create_index(
        "uq_alocacao_operacao_doca_aberta",
        "alocacao",
        ["operacao_id"],
        unique=True,
        postgresql_where=sa.text("liberada_em IS NULL AND doca_id IS NOT NULL"),
    )
    op.create_index(
        "uq_alocacao_operacao_equipamento_aberto",
        "alocacao",
        ["operacao_id"],
        unique=True,
        postgresql_where=sa.text("liberada_em IS NULL AND equipamento_id IS NOT NULL"),
    )
    op.create_index(
        "uq_alocacao_operacao_vaga_aberta",
        "alocacao",
        ["operacao_id"],
        unique=True,
        postgresql_where=sa.text("liberada_em IS NULL AND vaga_id IS NOT NULL"),
    )
    op.create_index(
        "uq_alocacao_vaga_aberta",
        "alocacao",
        ["vaga_id"],
        unique=True,
        postgresql_where=sa.text("liberada_em IS NULL"),
    )
    op.create_table(
        "historico_evento",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("operacao_id", sa.Uuid(), nullable=False),
        sa.Column("ordem", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("tipo", _enum("tipo_evento"), nullable=False),
        sa.Column("descricao", sa.Text(), nullable=False),
        sa.Column("ocorrido_em", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("responsavel_id", sa.Uuid(), nullable=True),
        sa.Column("estado_anterior", _enum("estado_caminhao"), nullable=True),
        sa.Column("estado_novo", _enum("estado_caminhao"), nullable=True),
        sa.ForeignKeyConstraint(
            ["operacao_id"],
            ["operacao.id"],
            name=op.f("fk_historico_evento_operacao_id_operacao"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["responsavel_id"],
            ["funcionario.id"],
            name=op.f("fk_historico_evento_responsavel_id_funcionario"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_historico_evento")),
    )
    op.create_index(
        "ix_historico_evento_operacao_ordem",
        "historico_evento",
        ["operacao_id", "ordem"],
        unique=False,
    )
    op.create_table(
        "inspecao",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("operacao_id", sa.Uuid(), nullable=False),
        sa.Column("ordem", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("resultado", sa.Text(), nullable=False),
        sa.Column("aprovado", sa.Boolean(), nullable=False),
        sa.Column("realizada_em", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("responsavel_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint("resultado ~ '\\S'", name=op.f("ck_inspecao_resultado_preenchido")),
        sa.ForeignKeyConstraint(
            ["operacao_id"],
            ["operacao.id"],
            name=op.f("fk_inspecao_operacao_id_operacao"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["responsavel_id"],
            ["funcionario.id"],
            name=op.f("fk_inspecao_responsavel_id_funcionario"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inspecao")),
    )
    op.create_index(
        "ix_inspecao_operacao_ordem", "inspecao", ["operacao_id", "ordem"], unique=False
    )
    op.create_table(
        "ocorrencia",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("operacao_id", sa.Uuid(), nullable=False),
        sa.Column("ordem", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("tipo", _enum("tipo_ocorrencia"), nullable=False),
        sa.Column("descricao", sa.Text(), nullable=False),
        sa.Column("criada_em", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("responsavel_id", sa.Uuid(), nullable=True),
        sa.Column("severidade", _enum("severidade_ocorrencia"), nullable=False),
        sa.Column("impacto", _enum("impacto_ocorrencia"), nullable=False),
        sa.Column("area_id", sa.Uuid(), nullable=True),
        sa.Column("vaga_id", sa.Uuid(), nullable=True),
        sa.Column("doca_id", sa.Uuid(), nullable=True),
        sa.Column("equipamento_id", sa.Uuid(), nullable=True),
        sa.Column(
            "estado", _enum("estado_ocorrencia"), server_default=sa.text("'ABERTA'"), nullable=False
        ),
        sa.Column("resolvida_em", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("resolvida_por", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "(estado = 'RESOLVIDA') = (resolvida_em IS NOT NULL)",
            name=op.f("ck_ocorrencia_resolucao_consistente"),
        ),
        sa.CheckConstraint("descricao ~ '\\S'", name=op.f("ck_ocorrencia_descricao_preenchida")),
        sa.CheckConstraint(
            "resolvida_por IS NULL OR estado = 'RESOLVIDA'",
            name=op.f("ck_ocorrencia_resolvida_por_so_se_resolvida"),
        ),
        sa.CheckConstraint(
            "num_nonnulls(area_id, vaga_id, doca_id, equipamento_id) <= 1",
            name=op.f("ck_ocorrencia_no_maximo_um_recurso"),
        ),
        sa.ForeignKeyConstraint(
            ["area_id"], ["area.id"], name=op.f("fk_ocorrencia_area_id_area"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["doca_id"], ["doca.id"], name=op.f("fk_ocorrencia_doca_id_doca"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["equipamento_id"],
            ["equipamento.id"],
            name=op.f("fk_ocorrencia_equipamento_id_equipamento"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["operacao_id"],
            ["operacao.id"],
            name=op.f("fk_ocorrencia_operacao_id_operacao"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["resolvida_por"],
            ["funcionario.id"],
            name=op.f("fk_ocorrencia_resolvida_por_funcionario"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["responsavel_id"],
            ["funcionario.id"],
            name=op.f("fk_ocorrencia_responsavel_id_funcionario"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["vaga_id"], ["vaga.id"], name=op.f("fk_ocorrencia_vaga_id_vaga"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ocorrencia")),
        sa.UniqueConstraint("id", "operacao_id", name=op.f("uq_ocorrencia_id_operacao_id")),
    )
    op.create_index("ix_ocorrencia_estado", "ocorrencia", ["estado"], unique=False)
    op.create_index(
        "ix_ocorrencia_operacao_ordem", "ocorrencia", ["operacao_id", "ordem"], unique=False
    )
    op.create_table(
        "interrupcao",
        sa.Column("ocorrencia_id", sa.Uuid(), nullable=False),
        sa.Column("operacao_id", sa.Uuid(), nullable=False),
        sa.Column("interrompida_em", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("minutos_operados", sa.Integer(), nullable=False),
        sa.Column("doca_id", sa.Uuid(), nullable=True),
        sa.Column("encerrada_em", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("desfecho", _enum("desfecho_interrupcao"), nullable=True),
        sa.CheckConstraint(
            "(encerrada_em IS NULL) = (desfecho IS NULL)",
            name=op.f("ck_interrupcao_encerramento_completo"),
        ),
        sa.CheckConstraint(
            "minutos_operados >= 0", name=op.f("ck_interrupcao_minutos_nao_negativos")
        ),
        sa.ForeignKeyConstraint(
            ["doca_id"], ["doca.id"], name=op.f("fk_interrupcao_doca_id_doca"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["ocorrencia_id", "operacao_id"],
            ["ocorrencia.id", "ocorrencia.operacao_id"],
            name=op.f("fk_interrupcao_ocorrencia_id_operacao_id_ocorrencia"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["operacao_id"],
            ["operacao.id"],
            name=op.f("fk_interrupcao_operacao_id_operacao"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("ocorrencia_id", name=op.f("pk_interrupcao")),
    )
    op.create_index(
        "uq_interrupcao_aberta_por_operacao",
        "interrupcao",
        ["operacao_id"],
        unique=True,
        postgresql_where=sa.text("encerrada_em IS NULL"),
    )

    for sql in SQL_FUNCOES:
        op.execute(sql)
    for sql in SQL_GATILHOS:
        op.execute(sql)


def downgrade() -> None:
    # Dropar a tabela leva índices, restrições e gatilhos junto.
    for tabela in TABELAS:
        op.drop_table(tabela)
    for funcao in FUNCOES:
        op.execute(f"DROP FUNCTION {funcao}()")
    for nome in reversed(list(TIPOS)):
        op.execute(f"DROP TYPE {nome}")
