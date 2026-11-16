"""O que os repositórios de uma mesma unidade de trabalho compartilham: a sessão e o estado."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy.orm import Session

from app.application.erros import UnidadeDeTrabalhoEncerrada
from app.infrastructure.db.traducao_de_erros import traduzindo_erros

_MOTIVO_FALHA = (
    "Um erro anterior interrompeu esta transação; ela só pode ser desfeita. "
    "Abra outra unidade de trabalho."
)


class ContextoDeSessao:
    """Guarda a sessão enquanto a unidade de trabalho está aberta e recusa uso fora disso."""

    def __init__(self) -> None:
        self._sessao: Session | None = None
        self._motivo = "A unidade de trabalho ainda não foi aberta (use `with`)."
        self.falhou = False
        # Convenção de bloqueio: operação antes de recursos (evita deadlock entre casos de uso).
        self.recursos_bloqueados = False

    def abrir(self, sessao: Session) -> None:
        self._sessao = sessao

    def encerrar(self, motivo: str) -> None:
        self._sessao = None
        self._motivo = motivo

    @property
    def sessao(self) -> Session:
        if self._sessao is None:
            raise UnidadeDeTrabalhoEncerrada(self._motivo)
        if self.falhou:
            raise UnidadeDeTrabalhoEncerrada(_MOTIVO_FALHA)
        return self._sessao

    @contextmanager
    def operando(self) -> Iterator[None]:
        """Envolve a escrita no banco: traduz as recusas conhecidas (ver ``traducao_de_erros``) e,
        se qualquer coisa falhar no meio, marca a transação como interrompida.

        Validações de entrada devem ser feitas ANTES do bloco: um dado inválido não deve inutilizar
        a unidade de trabalho, só uma falha no meio de uma escrita.

        Depois de uma falha o que já foi escrito nesta transação pode estar pela metade (ou o
        PostgreSQL já a abortou, e um ``COMMIT`` nela seria um ``ROLLBACK`` silencioso). Por isso a
        unidade deixa de aceitar novas operações e de confirmar: só resta desfazer.
        """
        try:
            with traduzindo_erros():
                yield
        except Exception:
            self.falhou = True
            raise
