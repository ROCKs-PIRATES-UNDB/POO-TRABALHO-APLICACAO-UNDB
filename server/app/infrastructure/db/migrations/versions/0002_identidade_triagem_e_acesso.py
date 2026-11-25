"""Identidade dos cadastros, triagem sem atalhos e acesso autenticado (B5.1).

O que esta revisão faz, e por quê:

- **D3-T** ``operacao.transportadora_id``: a transportadora da viagem pertence à operação. Operações
  existentes recebem a transportadora do caminhão (a única que havia).
- **D3-T** unicidade do nome da transportadora (sem distinguir maiúsculas nem espaços repetidos).
- **D4-M** unicidade do documento do motorista (só letras e dígitos, maiúsculas).
- **B-13** placa canônica (sem separadores, 5 a 8 letras ou dígitos) e única.
- **D8** unicidade dos códigos de vaga e de doca (pendência da B3, §9.4).
- **D2** índice único parcial: uma ocorrência de documentação irregular ABERTA por operação.
- **D3-O** valor ``CAMINHAO_COM_PROBLEMA`` em ``tipo_ocorrencia`` e ``DOCUMENTACAO`` em
  ``tipo_evento`` (D2: cada verificação da documentação fica no histórico).
- **D5-R** ``funcionario.ativo`` e a tabela ``credencial`` (login, hash da senha, bloqueio por
  tentativas).

Dados existentes (a migração os trata, não os apaga às cegas):

- transportadoras com o mesmo nome normalizado são fundidas na de menor ``id``; caminhões e
  operações passam a apontar para ela;
- motoristas com o mesmo documento normalizado são fundidos do mesmo jeito (o nome do cadastro que
  permanece é o do mais antigo por ``id``);
- placas são normalizadas; as que passam a coincidir são fundidas (as operações vão para o caminhão
  de menor ``id``). Se dois deles tinham operação ativa, o índice de operação ativa recusa a fusão
  e a migração para com essa mensagem: é uma decisão que precisa de pessoa;
- dados que não cabem nas novas regras (placa fora de 5 a 8 caracteres, códigos de vaga ou doca
  repetidos, documento sem letras nem dígitos) fazem a migração parar, sem alterar nada
  (cada revisão roda numa transação).

``downgrade`` desfaz SÓ O ESQUEMA e NÃO restaura dados. O que ele perde, de propósito e sem volta:

- fusões de transportadora, motorista e caminhão (e a normalização de placas, nomes e documentos):
  a informação original foi descartada na subida; os cadastros continuam fundidos;
- ocorrências de documentação repetidas que a subida passou a RESOLVIDA continuam resolvidas;
- ``operacao.transportadora_id``: a transportadora de cada viagem é descartada (volta a valer a do
  caminhão);
- a tabela ``credencial``: TODOS os logins e hashes de senha são apagados (os funcionários
  precisarão de novas credenciais se a ``0002`` for aplicada de novo);
- ``funcionario.ativo``: funcionários desativados voltam a ser indistinguíveis dos ativos.

Os valores novos dos enums só saem se nenhuma linha os usar (senão a reversão é recusada com uma
mensagem clara). Faça cópia do banco antes de reverter em qualquer ambiente com dados reais.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NOME_NORMALIZADO = "lower(regexp_replace(btrim(nome), '\\s+', ' ', 'g'))"
DOCUMENTO_NORMALIZADO = "upper(regexp_replace(documento, '[^0-9A-Za-z]', '', 'g'))"
PLACA_CANONICA = "upper(regexp_replace(placa, '[\\s._-]', '', 'g'))"

TIPOS_ANTIGOS = {
    "tipo_ocorrencia": (
        "EQUIPAMENTO_QUEBRADO",
        "DOCUMENTACAO_IRREGULAR",
        "CARGA_DIVERGENTE",
        "ACIDENTE",
        "AREA_INTERDITADA",
        "ATRASO",
        "CANCELAMENTO",
    ),
    "tipo_evento": (
        "MUDANCA_ESTADO",
        "ALOCACAO_RECURSO",
        "OCORRENCIA",
        "INSPECAO",
        "OPERACAO_INICIADA",
        "OPERACAO_FINALIZADA",
        "CHEGADA",
    ),
}
# (tipo, tabela, coluna, valor novo)
VALORES_NOVOS = (
    ("tipo_ocorrencia", "ocorrencia", "tipo", "CAMINHAO_COM_PROBLEMA"),
    ("tipo_evento", "historico_evento", "tipo", "DOCUMENTACAO"),
)


def _fundir(tabela: str, chave: str, dependentes: Sequence[tuple[str, str]]) -> None:
    """Funde linhas de ``tabela`` com a mesma ``chave`` na de menor ``id``.

    Os ``dependentes`` (tabela, coluna) passam a apontar para a que permanece; as outras são
    apagadas. Tudo antes de criar a restrição de unicidade.
    """
    cte = f"""
        WITH grupos AS (
            SELECT id, first_value(id) OVER (PARTITION BY {chave} ORDER BY id) AS sobrevivente
            FROM {tabela}
        )
    """
    for dep_tabela, dep_coluna in dependentes:
        op.execute(
            cte
            + f"""
            UPDATE {dep_tabela} d SET {dep_coluna} = g.sobrevivente
            FROM grupos g WHERE d.{dep_coluna} = g.id AND g.id <> g.sobrevivente
            """
        )
    op.execute(
        cte
        + f"""
        DELETE FROM {tabela} t USING grupos g WHERE t.id = g.id AND g.id <> g.sobrevivente
        """
    )


def upgrade() -> None:
    # --- enums (PostgreSQL 12+: ADD VALUE cabe na transação; o valor novo só é usado depois) ----
    for tipo, _tabela, _coluna, valor in VALORES_NOVOS:
        op.execute(f"ALTER TYPE {tipo} ADD VALUE IF NOT EXISTS '{valor}'")

    # --- transportadora: nome único e transportadora por operação (D3-T) ----------------------
    op.add_column("operacao", sa.Column("transportadora_id", sa.Uuid(), nullable=True))
    op.execute(
        "UPDATE operacao o SET transportadora_id = c.transportadora_id "
        "FROM caminhao c WHERE c.id = o.caminhao_id"
    )
    op.execute("UPDATE transportadora SET nome = btrim(regexp_replace(nome, '\\s+', ' ', 'g'))")
    _fundir(
        "transportadora",
        NOME_NORMALIZADO,
        [("caminhao", "transportadora_id"), ("operacao", "transportadora_id")],
    )
    op.alter_column("operacao", "transportadora_id", nullable=False)
    op.create_foreign_key(
        op.f("fk_operacao_transportadora_id_transportadora"),
        "operacao",
        "transportadora",
        ["transportadora_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_operacao_transportadora_id", "operacao", ["transportadora_id"])
    op.execute(
        f"CREATE UNIQUE INDEX uq_transportadora_nome_normalizado ON transportadora "
        f"({NOME_NORMALIZADO})"
    )

    # --- motorista: documento canônico e único (D4-M) -----------------------------------------
    op.execute(f"UPDATE motorista SET documento = {DOCUMENTO_NORMALIZADO}")
    _fundir("motorista", "documento", [("operacao", "motorista_id")])
    op.drop_constraint(op.f("ck_motorista_dados_preenchidos"), "motorista", type_="check")
    op.create_check_constraint(op.f("ck_motorista_nome_preenchido"), "motorista", "nome ~ '\\S'")
    op.create_check_constraint(
        op.f("ck_motorista_documento_canonico"), "motorista", "documento ~ '^[0-9A-Z]+$'"
    )
    op.create_unique_constraint(op.f("uq_motorista_documento"), "motorista", ["documento"])

    # --- caminhão: placa canônica (B-13) ------------------------------------------------------
    _fundir("caminhao", PLACA_CANONICA, [("operacao", "caminhao_id")])
    op.execute(f"UPDATE caminhao SET placa = {PLACA_CANONICA}")
    op.drop_constraint(op.f("ck_caminhao_placa_normalizada"), "caminhao", type_="check")
    op.create_check_constraint(
        op.f("ck_caminhao_placa_canonica"),
        "caminhao",
        "placa ~ '^[A-Z0-9]{5,8}$' AND placa ~ '[A-Z]' AND placa ~ '[0-9]'",
    )

    # --- códigos de vaga e de doca únicos (D8) ------------------------------------------------
    for tabela in ("vaga", "doca"):
        op.create_check_constraint(op.f(f"ck_{tabela}_codigo_preenchido"), tabela, "codigo ~ '\\S'")
        op.execute(
            f"CREATE UNIQUE INDEX uq_{tabela}_codigo_normalizado ON {tabela} (upper(btrim(codigo)))"
        )

    # --- D2: uma ocorrência de documentação irregular aberta por operação --------------------
    # Ocorrências abertas duplicadas já existentes (o defeito B-04) ficam com a mais antiga; as
    # demais passam a RESOLVIDA, com a data e sem responsável (``resolvida_por`` nulo), para o
    # índice poder existir sem apagar histórico.
    op.execute(
        """
        WITH repetidas AS (
            SELECT id, row_number() OVER (PARTITION BY operacao_id ORDER BY ordem) AS posicao
            FROM ocorrencia
            WHERE tipo = 'DOCUMENTACAO_IRREGULAR' AND estado = 'ABERTA'
        )
        UPDATE ocorrencia o SET estado = 'RESOLVIDA', resolvida_em = now()
        FROM repetidas r WHERE o.id = r.id AND r.posicao > 1
        """
    )
    op.create_index(
        "uq_ocorrencia_documentacao_aberta",
        "ocorrencia",
        ["operacao_id"],
        unique=True,
        postgresql_where=sa.text("tipo = 'DOCUMENTACAO_IRREGULAR' AND estado = 'ABERTA'"),
    )

    # --- funcionário ativo e credencial (D5-R) ------------------------------------------------
    op.add_column(
        "funcionario",
        sa.Column("ativo", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )
    op.create_table(
        "credencial",
        sa.Column("funcionario_id", sa.Uuid(), nullable=False),
        sa.Column("login", sa.Text(), nullable=False),
        sa.Column("senha_hash", sa.Text(), nullable=False),
        sa.Column("senha_alterada_em", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("falhas_consecutivas", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("bloqueada_ate", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("criada_em", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.CheckConstraint(
            "login = lower(login) AND login ~ '^[a-z0-9._@-]{3,64}$'",
            name=op.f("ck_credencial_login_valido"),
        ),
        sa.CheckConstraint("senha_hash ~ '\\S'", name=op.f("ck_credencial_senha_hash_preenchido")),
        sa.CheckConstraint(
            "falhas_consecutivas >= 0", name=op.f("ck_credencial_falhas_nao_negativas")
        ),
        sa.ForeignKeyConstraint(
            ["funcionario_id"],
            ["funcionario.id"],
            name=op.f("fk_credencial_funcionario_id_funcionario"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("funcionario_id", name=op.f("pk_credencial")),
        sa.UniqueConstraint("login", name=op.f("uq_credencial_login")),
    )


def _remover_valor_do_enum(tipo: str, tabela: str, coluna: str, valor: str) -> None:
    usados = (
        op.get_bind()
        .execute(sa.text(f"SELECT count(*) FROM {tabela} WHERE {coluna}::text = :v"), {"v": valor})
        .scalar_one()
    )
    if usados:
        raise RuntimeError(
            f"Não é possível reverter: {usados} linha(s) de {tabela} usam {tipo}.{valor}. "
            "Um valor de enum só sai do PostgreSQL se nada o usar."
        )


def downgrade() -> None:
    op.drop_table("credencial")
    op.drop_column("funcionario", "ativo")

    op.drop_index("uq_ocorrencia_documentacao_aberta", table_name="ocorrencia")

    for tabela in ("doca", "vaga"):
        op.execute(f"DROP INDEX uq_{tabela}_codigo_normalizado")
        op.drop_constraint(op.f(f"ck_{tabela}_codigo_preenchido"), tabela, type_="check")

    op.drop_constraint(op.f("ck_caminhao_placa_canonica"), "caminhao", type_="check")
    op.create_check_constraint(
        op.f("ck_caminhao_placa_normalizada"),
        "caminhao",
        "placa <> '' AND placa = upper(placa) AND placa !~ '^\\s|\\s$'",
    )

    op.drop_constraint(op.f("uq_motorista_documento"), "motorista", type_="unique")
    op.drop_constraint(op.f("ck_motorista_documento_canonico"), "motorista", type_="check")
    op.drop_constraint(op.f("ck_motorista_nome_preenchido"), "motorista", type_="check")
    op.create_check_constraint(
        op.f("ck_motorista_dados_preenchidos"), "motorista", "nome ~ '\\S' AND documento ~ '\\S'"
    )

    op.execute("DROP INDEX uq_transportadora_nome_normalizado")
    op.drop_index("ix_operacao_transportadora_id", table_name="operacao")
    op.drop_constraint(
        op.f("fk_operacao_transportadora_id_transportadora"), "operacao", type_="foreignkey"
    )
    op.drop_column("operacao", "transportadora_id")

    for tipo, tabela, coluna, valor in VALORES_NOVOS:
        _remover_valor_do_enum(tipo, tabela, coluna, valor)
        antigos = ", ".join(f"'{v}'" for v in TIPOS_ANTIGOS[tipo])
        op.execute(f"ALTER TYPE {tipo} RENAME TO {tipo}_novo")
        op.execute(f"CREATE TYPE {tipo} AS ENUM ({antigos})")
        op.execute(
            f"ALTER TABLE {tabela} ALTER COLUMN {coluna} TYPE {tipo} USING {coluna}::text::{tipo}"
        )
        op.execute(f"DROP TYPE {tipo}_novo")
