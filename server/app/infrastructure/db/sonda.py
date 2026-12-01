"""Sonda de prontidão do PostgreSQL: uma consulta trivial, somente leitura, em conexão própria."""

from __future__ import annotations

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.pool import NullPool

TEMPO_MAXIMO_DA_CONSULTA_MS = 2_000
TEMPO_MAXIMO_PARA_CONECTAR_S = 2


class SondaPostgres:
    """``SELECT 1`` numa conexão **independente do pool operacional**.

    Por que independente: com o pool das requisições saturado, ``engine.connect()`` esperaria até
    o ``pool_timeout`` (30 s) e a readiness responderia 503 com o banco saudável. Aqui o engine é
    próprio e sem pool (``NullPool``): cada verificação abre uma conexão nova, executa e fecha. O
    custo é uma conexão curta por sondagem, aceitável na frequência de uma checagem de saúde.

    O tempo total de uma verificação é limitado por duas coisas, e só por elas:

    - ``connect_timeout`` (``TEMPO_MAXIMO_PARA_CONECTAR_S``): abrir a conexão, incluindo o
      handshake. É o que protege contra banco inalcançável ou que aceita e não responde.
    - ``statement_timeout`` (``TEMPO_MAXIMO_DA_CONSULTA_MS``, local à transação): interrompe a
      consulta no servidor. Para um ``SELECT 1`` é só uma salvaguarda; ela **não** limita a
      aquisição da conexão nem a abertura dela.

    Em condições normais (um único endereço de banco, DNS respondendo) a verificação leva, no
    máximo, cerca da soma dos dois. Não é um teto absoluto: a resolução de nomes (DNS) acontece
    antes e não é coberta pelo ``connect_timeout``, e vários endereços para o mesmo host
    multiplicariam a espera. Não grava, não cria nada e não devolve o erro original (quem chama
    decide o que mostrar).
    """

    def __init__(
        self, engine: Engine, *, tempo_maximo_ms: int = TEMPO_MAXIMO_DA_CONSULTA_MS
    ) -> None:
        self._engine = engine
        self._tempo_maximo_ms = int(tempo_maximo_ms)

    @classmethod
    def para_url(
        cls,
        database_url: str,
        *,
        tempo_para_conectar_s: int = TEMPO_MAXIMO_PARA_CONECTAR_S,
        tempo_maximo_ms: int = TEMPO_MAXIMO_DA_CONSULTA_MS,
    ) -> SondaPostgres:
        """Sonda com engine próprio, sem pool, para a mesma ``DATABASE_URL`` da aplicação."""
        engine = create_engine(
            database_url,
            poolclass=NullPool,
            connect_args={"connect_timeout": tempo_para_conectar_s},
        )
        return cls(engine, tempo_maximo_ms=tempo_maximo_ms)

    def verificar(self) -> None:
        with self._engine.connect() as conexao:
            conexao.execute(text(f"SET LOCAL statement_timeout = {self._tempo_maximo_ms}"))
            conexao.execute(text("SELECT 1"))

    def encerrar(self) -> None:
        self._engine.dispose()
