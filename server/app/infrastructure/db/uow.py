"""Unidade de trabalho sobre SQLAlchemy (ver ``application.unidade_de_trabalho``).

Ciclo de vida (uma transação, um uso)::

    nova --__enter__--> aberta --commit()--> confirmada
                          |  \\--rollback()/erro/sair sem commit--> desfeita
                          \\--sair do bloco--> (qualquer estado final) fechada

- ``__enter__`` abre a sessão e a transação e fixa o tempo máximo de espera por trava.
- ``commit`` confirma; se o banco recusar, traduz o erro, desfaz e fecha.
- sair do ``with`` sem ``commit`` (ou com exceção) desfaz. A sessão é sempre fechada.
- depois de confirmada, desfeita ou fechada, qualquer uso (repositório, ``commit``, novo
  ``__enter__``) levanta ``UnidadeDeTrabalhoEncerrada``. Nada de sessão reaproveitada.
"""

from __future__ import annotations

from enum import Enum
from types import TracebackType

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.application.erros import UnidadeDeTrabalhoEncerrada
from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho
from app.infrastructure.db.engine import criar_fabrica_de_sessoes
from app.infrastructure.db.repositorios._contexto import ContextoDeSessao
from app.infrastructure.db.repositorios.cadastro import (
    RepositorioDeCaminhoesSql,
    RepositorioDeCredenciaisSql,
    RepositorioDeFuncionariosSql,
    RepositorioDeMotoristasSql,
    RepositorioDeTransportadorasSql,
)
from app.infrastructure.db.repositorios.operacoes import RepositorioDeOperacoesSql
from app.infrastructure.db.repositorios.politica_fila import RepositorioDePoliticaFilaSql
from app.infrastructure.db.repositorios.recursos import RepositorioDeRecursosSql
from app.infrastructure.db.traducao_de_erros import traduzindo_erros

TEMPO_MAXIMO_DE_ESPERA_POR_TRAVA_MS = 5_000


class _Estado(Enum):
    NOVA = "nova"
    ABERTA = "aberta"
    CONFIRMADA = "confirmada"
    DESFEITA = "desfeita"
    FECHADA = "fechada"


class UnidadeDeTrabalhoSqlAlchemy:
    def __init__(
        self,
        fabrica: sessionmaker[Session],
        *,
        tempo_maximo_de_espera_por_trava_ms: int | None = TEMPO_MAXIMO_DE_ESPERA_POR_TRAVA_MS,
    ) -> None:
        self._fabrica = fabrica
        self._espera_ms = tempo_maximo_de_espera_por_trava_ms
        self._estado = _Estado.NOVA
        self._sessao: Session | None = None
        self._contexto = ContextoDeSessao()
        self.transportadoras = RepositorioDeTransportadorasSql(self._contexto)
        self.motoristas = RepositorioDeMotoristasSql(self._contexto)
        self.caminhoes = RepositorioDeCaminhoesSql(self._contexto)
        self.funcionarios = RepositorioDeFuncionariosSql(self._contexto)
        self.credenciais = RepositorioDeCredenciaisSql(self._contexto)
        self.recursos = RepositorioDeRecursosSql(self._contexto)
        self.operacoes = RepositorioDeOperacoesSql(self._contexto)
        self.politica_fila = RepositorioDePoliticaFilaSql(self._contexto)

    # --- ciclo de vida ---------------------------------------------------------------------
    def __enter__(self) -> UnidadeDeTrabalhoSqlAlchemy:
        if self._estado is not _Estado.NOVA:
            raise UnidadeDeTrabalhoEncerrada(
                "Esta unidade de trabalho já foi usada; peça outra à fábrica."
            )
        sessao = self._fabrica()
        try:
            if self._espera_ms is not None:
                # ``true`` = vale só nesta transação; ao fim, a conexão volta ao pool limpa.
                sessao.execute(
                    text("SELECT set_config('lock_timeout', :ms, true)"),
                    {"ms": f"{int(self._espera_ms)}ms"},
                )
        except BaseException:
            sessao.close()
            raise
        self._sessao = sessao
        self._contexto.abrir(sessao)
        self._estado = _Estado.ABERTA
        return self

    def __exit__(
        self,
        tipo: type[BaseException] | None,
        erro: BaseException | None,
        pilha: TracebackType | None,
    ) -> None:
        if self._estado is _Estado.ABERTA:
            self._finalizar(_Estado.DESFEITA, "A unidade de trabalho foi desfeita.")
        self._fechar_sessao()
        self._estado = _Estado.FECHADA

    def commit(self) -> None:
        sessao = self._exigir_aberta("confirmar")
        if self._contexto.falhou:
            self._finalizar(_Estado.DESFEITA, "A unidade de trabalho foi desfeita por um erro.")
            raise UnidadeDeTrabalhoEncerrada(
                "Um erro anterior interrompeu a transação; ela foi desfeita e não pode ser "
                "confirmada."
            )
        try:
            with traduzindo_erros():
                sessao.commit()
        except BaseException:
            self._finalizar(_Estado.DESFEITA, "A unidade de trabalho foi desfeita por um erro.")
            raise
        self._finalizar(_Estado.CONFIRMADA, "A unidade de trabalho já foi confirmada.", commit=True)

    def rollback(self) -> None:
        if self._estado in (_Estado.DESFEITA, _Estado.FECHADA):
            return
        self._exigir_aberta("desfazer")
        self._finalizar(_Estado.DESFEITA, "A unidade de trabalho foi desfeita.")

    # --- internos --------------------------------------------------------------------------
    def _exigir_aberta(self, acao: str) -> Session:
        if self._estado is not _Estado.ABERTA or self._sessao is None:
            raise UnidadeDeTrabalhoEncerrada(
                f"Não é possível {acao}: a unidade de trabalho está {self._estado.value}."
            )
        return self._sessao

    def _finalizar(self, estado: _Estado, motivo: str, *, commit: bool = False) -> None:
        """Encerra a transação (desfaz, se ainda aberta) e impede qualquer uso posterior."""
        try:
            if not commit and self._sessao is not None:
                self._sessao.rollback()
        finally:
            self._contexto.encerrar(motivo)
            self._fechar_sessao()
            self._estado = estado

    def _fechar_sessao(self) -> None:
        sessao, self._sessao = self._sessao, None
        if sessao is not None:
            sessao.close()


def criar_fabrica_de_uow(
    engine: Engine,
    *,
    tempo_maximo_de_espera_por_trava_ms: int | None = TEMPO_MAXIMO_DE_ESPERA_POR_TRAVA_MS,
) -> FabricaDeUnidadeDeTrabalho:
    """Fábrica para os casos de uso: cada chamada devolve uma unidade de trabalho nova."""
    sessoes = criar_fabrica_de_sessoes(engine)

    def fabrica() -> UnidadeDeTrabalhoSqlAlchemy:
        return UnidadeDeTrabalhoSqlAlchemy(
            sessoes, tempo_maximo_de_espera_por_trava_ms=tempo_maximo_de_espera_por_trava_ms
        )

    return fabrica
