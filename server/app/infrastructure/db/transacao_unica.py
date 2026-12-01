"""Transação única para a carga de demonstração completa.

Os casos de uso do sistema confirmam a própria transação (``uow.commit()``). A carga de
demonstração executa centenas deles em sequência e **não pode deixar a base pela metade** se algo
falhar no meio. Aqui as unidades de trabalho passam a viver dentro de UMA transação externa:

- cada ``commit`` dos casos de uso vira um *savepoint* liberado (``join_transaction_mode=
  "create_savepoint"``): o caso de uso funciona como sempre, mas nada é confirmado de verdade;
- só ``TransacaoUnica.confirmar()`` grava; qualquer erro (ou ``desfazer()``) descarta tudo;
- um bloqueio consultivo (``pg_advisory_xact_lock``) impede duas cargas simultâneas: a segunda
  espera a primeira terminar e então enxerga o resultado dela (e a recusa por já estar carregada).

Nenhum caso de uso é alterado, e a API não usa este módulo.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from sqlalchemy import Engine, text
from sqlalchemy.engine import RootTransaction
from sqlalchemy.orm import sessionmaker

from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho
from app.infrastructure.db.uow import UnidadeDeTrabalhoSqlAlchemy

# "DEMO" em ASCII; só precisa ser estável e não colidir com outro uso do bloqueio consultivo.
CHAVE_DO_BLOQUEIO_DA_DEMONSTRACAO = 0x44454D4F


@dataclass(frozen=True)
class TransacaoUnica:
    fabrica: FabricaDeUnidadeDeTrabalho
    _externa: RootTransaction

    def confirmar(self) -> None:
        self._externa.commit()

    def desfazer(self) -> None:
        if self._externa.is_active:
            self._externa.rollback()


@contextmanager
def transacao_unica(engine: Engine) -> Iterator[TransacaoUnica]:
    """Abre a transação externa e o bloqueio. Ao sair sem ``confirmar()``, tudo é desfeito."""
    with engine.connect() as conexao:
        externa = conexao.begin()
        try:
            conexao.execute(
                text("SELECT pg_advisory_xact_lock(:chave)"),
                {"chave": CHAVE_DO_BLOQUEIO_DA_DEMONSTRACAO},
            )
            sessoes = sessionmaker(
                bind=conexao, join_transaction_mode="create_savepoint", expire_on_commit=False
            )

            def fabrica() -> UnidadeDeTrabalhoSqlAlchemy:
                return UnidadeDeTrabalhoSqlAlchemy(sessoes)

            yield TransacaoUnica(fabrica, externa)
        finally:
            if externa.is_active:
                externa.rollback()
