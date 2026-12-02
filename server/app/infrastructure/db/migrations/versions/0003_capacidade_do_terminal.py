"""Capacidade do terminal (RF10): recurso desativado e categoria do equipamento.

O que esta revisão faz:

- ``vaga.ativo``, ``doca.ativo`` e ``equipamento.ativo`` (padrão ``true``): reduzir a capacidade é
  DESATIVAR o recurso, nunca apagá-lo. Alocações, ocorrências e eventos continuam apontando para
  ele. Os índices de código único continuam valendo para os desativados (um código não é
  reaproveitado).
- ``equipamento.categoria`` (enum ``categoria_equipamento``: ``EMPILHADEIRA``, ``GUINDASTE``;
  ``NULL`` = sem categoria). Equipamentos existentes cujo nome começa por "Empilhadeira" ou
  "Guindaste" recebem a categoria correspondente; os demais (por exemplo "Ponte rolante 1")
  ficam sem categoria, porque classificá-los seria inventar um dado.
- Gatilhos que o banco aplica mesmo a quem escreve por fora da aplicação: recurso desativado não
  recebe alocação, e recurso ocupado ou em manutenção não pode ser desativado.

``downgrade`` desfaz SÓ O ESQUEMA e NÃO restaura dados: recursos desativados voltam a constar como
ativos e a categoria dos equipamentos é perdida. Faça cópia do banco antes de reverter.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-01
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RECURSOS = (("vaga", "vaga_id"), ("doca", "doca_id"), ("equipamento", "equipamento_id"))

FN_ALOCACAO_NOVA = """
CREATE OR REPLACE FUNCTION fn_alocacao_exige_recurso_em_servico() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    manutencao boolean;
    ativo boolean;
BEGIN
    IF NEW.liberada_em IS NOT NULL THEN
        RETURN NEW;
    END IF;
    IF NEW.vaga_id IS NOT NULL THEN
        SELECT em_manutencao, vaga.ativo INTO manutencao, ativo
            FROM vaga WHERE id = NEW.vaga_id FOR SHARE;
    ELSIF NEW.doca_id IS NOT NULL THEN
        SELECT em_manutencao, doca.ativo INTO manutencao, ativo
            FROM doca WHERE id = NEW.doca_id FOR SHARE;
    ELSIF NEW.equipamento_id IS NOT NULL THEN
        SELECT em_manutencao, equipamento.ativo INTO manutencao, ativo
            FROM equipamento WHERE id = NEW.equipamento_id FOR SHARE;
    END IF;
    IF manutencao THEN
        RAISE EXCEPTION 'Recurso em manutenção não pode ser alocado.'
            USING ERRCODE = 'check_violation', CONSTRAINT = TG_NAME;
    END IF;
    IF NOT ativo THEN
        RAISE EXCEPTION 'Recurso desativado não pode ser alocado.'
            USING ERRCODE = 'check_violation', CONSTRAINT = TG_NAME;
    END IF;
    RETURN NEW;
END;
$$
"""

FN_ALOCACAO_ANTIGA = """
CREATE OR REPLACE FUNCTION fn_alocacao_exige_recurso_em_servico() RETURNS trigger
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
"""

# Desativar exige recurso livre e fora de manutenção. TG_ARGV[0] = coluna de ``alocacao``.
FN_DESATIVAR = """
CREATE FUNCTION fn_recurso_desativar_livre() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    ocupado boolean;
BEGIN
    IF OLD.ativo AND NOT NEW.ativo THEN
        EXECUTE format(
            'SELECT EXISTS (SELECT 1 FROM alocacao WHERE %I = $1 AND liberada_em IS NULL)',
            TG_ARGV[0]
        ) INTO ocupado USING NEW.id;
        IF ocupado THEN
            RAISE EXCEPTION 'Recurso ocupado não pode ser desativado.'
                USING ERRCODE = 'check_violation', CONSTRAINT = TG_NAME;
        END IF;
        IF NEW.em_manutencao THEN
            RAISE EXCEPTION 'Recurso em manutenção não pode ser desativado.'
                USING ERRCODE = 'check_violation', CONSTRAINT = TG_NAME;
        END IF;
    END IF;
    RETURN NEW;
END;
$$
"""


def upgrade() -> None:
    op.execute("CREATE TYPE categoria_equipamento AS ENUM ('EMPILHADEIRA', 'GUINDASTE')")
    for tabela, _ in RECURSOS:
        op.add_column(
            tabela,
            sa.Column("ativo", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        )
    op.add_column(
        "equipamento",
        sa.Column(
            "categoria",
            postgresql.ENUM(name="categoria_equipamento", create_type=False),
            nullable=True,
        ),
    )
    op.execute("UPDATE equipamento SET categoria = 'EMPILHADEIRA' WHERE nome ILIKE 'empilhadeira%'")
    op.execute("UPDATE equipamento SET categoria = 'GUINDASTE' WHERE nome ILIKE 'guindaste%'")

    op.execute(FN_ALOCACAO_NOVA)
    op.execute(FN_DESATIVAR)
    for tabela, coluna in RECURSOS:
        op.execute(
            f"CREATE TRIGGER trg_{tabela}_desativar BEFORE UPDATE OF ativo ON {tabela}"
            f" FOR EACH ROW EXECUTE FUNCTION fn_recurso_desativar_livre('{coluna}')"
        )


def downgrade() -> None:
    for tabela, _ in RECURSOS:
        op.execute(f"DROP TRIGGER trg_{tabela}_desativar ON {tabela}")
    op.execute("DROP FUNCTION fn_recurso_desativar_livre()")
    op.execute(FN_ALOCACAO_ANTIGA)
    op.drop_column("equipamento", "categoria")
    for tabela, _ in RECURSOS:
        op.drop_column(tabela, "ativo")
    op.execute("DROP TYPE categoria_equipamento")
