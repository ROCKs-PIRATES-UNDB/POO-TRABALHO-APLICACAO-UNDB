"""Unidade de trabalho (Unit of Work): uma transação, vários repositórios.

Quem faz o quê:

- **O caso de uso abre** (``with fabrica() as uow``), **lê e decide** pelos repositórios e
  **confirma** com ``uow.commit()``. Sem ``commit``, tudo é desfeito ao sair do bloco.
- **A unidade de trabalho encerra.** Ao sair do ``with`` (com ou sem erro) a transação é desfeita se
  não foi confirmada e a sessão é fechada. Depois disso nada mais pode ser feito com ela.
- **A API (B5) não toca em sessão nem em transação.** Ela chama o caso de uso.

Uma unidade de trabalho = uma transação = um uso. Para outra transação, pede-se outra à fábrica.
"""

from __future__ import annotations

from collections.abc import Callable
from types import TracebackType
from typing import Protocol

from app.application.repositorios import (
    RepositorioDeCaminhoes,
    RepositorioDeCredenciais,
    RepositorioDeFuncionarios,
    RepositorioDeMotoristas,
    RepositorioDeOperacoes,
    RepositorioDePoliticaFila,
    RepositorioDeRecursos,
    RepositorioDeTransportadoras,
)


class UnidadeDeTrabalho(Protocol):
    # Propriedades somente leitura: a implementação pode expor um repositório mais específico.
    @property
    def transportadoras(self) -> RepositorioDeTransportadoras: ...

    @property
    def motoristas(self) -> RepositorioDeMotoristas: ...

    @property
    def caminhoes(self) -> RepositorioDeCaminhoes: ...

    @property
    def funcionarios(self) -> RepositorioDeFuncionarios: ...

    @property
    def credenciais(self) -> RepositorioDeCredenciais: ...

    @property
    def recursos(self) -> RepositorioDeRecursos: ...

    @property
    def operacoes(self) -> RepositorioDeOperacoes: ...

    @property
    def politica_fila(self) -> RepositorioDePoliticaFila: ...

    def __enter__(self) -> UnidadeDeTrabalho: ...

    def __exit__(
        self,
        tipo: type[BaseException] | None,
        erro: BaseException | None,
        pilha: TracebackType | None,
    ) -> None: ...

    def commit(self) -> None:
        """Confirma a transação. Em caso de recusa do banco, desfaz e levanta um
        ``ErroDePersistencia``; depois do commit a unidade está encerrada."""
        ...

    def rollback(self) -> None:
        """Desfaz a transação e encerra a unidade."""
        ...


FabricaDeUnidadeDeTrabalho = Callable[[], UnidadeDeTrabalho]
