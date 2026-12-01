"""Porta da verificação de prontidão (readiness): "o banco responde agora?".

A aplicação só conhece esta porta; quem fala com o PostgreSQL é a infraestrutura
(``app.infrastructure.db.sonda``). A verificação não grava nada e nunca devolve detalhes do erro.
"""

from __future__ import annotations

from typing import Protocol


class SondaDoBanco(Protocol):
    def verificar(self) -> None:
        """Retorna se o banco respondeu a uma consulta trivial; levanta qualquer exceção se não."""
        ...
