"""Engine e sessão do SQLAlchemy (modo síncrono, decisão da B1)."""

from __future__ import annotations

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

# Segundos para abrir uma conexão com o banco. Sem limite, um banco inalcançável deixaria a
# requisição esperando o tempo de rede do sistema operacional.
TEMPO_MAXIMO_PARA_CONECTAR_S = 5


def criar_engine(database_url: str, **opcoes: object) -> Engine:
    """Engine do PostgreSQL com a sessão em UTC.

    ``timezone=UTC`` na conexão faz o servidor devolver e interpretar instantes em UTC. As colunas
    são ``TIMESTAMPTZ`` (instante absoluto) e ``InstanteUTC`` recusa datas sem fuso.
    """
    return create_engine(
        database_url,
        pool_pre_ping=True,
        connect_args={
            "options": "-c timezone=UTC",
            "connect_timeout": TEMPO_MAXIMO_PARA_CONECTAR_S,
        },
        **opcoes,
    )


def criar_fabrica_de_sessoes(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)
