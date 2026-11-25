"""Apoio dos testes da B4: gravar um terminal de teste no banco e consultar o estado real.

Os testes montam o cenário com o ``Terminal`` dos testes de domínio (ele executa as regras de
verdade: chegada, entrada, início, interrupção...) e usam os repositórios para gravá-lo. Quem
confere é sempre uma consulta SQL em conexão própria (o que ficou confirmado) ou uma nova
unidade de trabalho (o que o domínio enxerga ao reler).
"""

from __future__ import annotations

import copy
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Engine, text

from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho
from app.domain.operacao import Operacao
from app.domain.recursos import Recursos
from app.domain.tipos import EstadoRecurso
from tests.unit.domain.fabrica import T0, Terminal, montar_terminal

__all__ = ["T0", "Terminal", "montar_terminal", "gravar_terminal", "consultar", "visao", "livres"]

INSTANTE_DA_GRAVACAO = T0 + timedelta(hours=1)


def consultar(engine: Engine, sql: str, **parametros: Any) -> list[Any]:
    """Linhas confirmadas no banco, lidas em conexão própria (fora de qualquer unidade)."""
    with engine.connect() as con:
        return list(con.execute(text(sql), parametros).all())


def livres(recursos: Recursos) -> Recursos:
    """Cópia dos recursos com tudo livre (ponto de partida para gravar a ocupação depois)."""
    copia = copy.deepcopy(recursos)
    for recurso in (*copia.vagas, *copia.docas, *copia.equipamentos):
        recurso.liberar()
        if recurso.estado is EstadoRecurso.EM_MANUTENCAO:
            recurso.alterar_manutencao(False)
    return copia


def _copiar_ocupacao(origem, destino) -> None:
    """Leva ao ``destino`` (livre) a ocupação ou a manutenção de ``origem``, pelo domínio."""
    if origem.estado is EstadoRecurso.OCUPADO:
        destino.ocupar(origem.operacao_id)
    elif origem.estado is EstadoRecurso.EM_MANUTENCAO:
        destino.alterar_manutencao(True)


def visao(recursos: Recursos) -> dict[str, dict[Any, Any]]:
    """Os recursos indexados por id (a ordem das listas não importa para comparar)."""
    return {
        "areas": {a.id: a for a in recursos.areas},
        "vagas": {v.id: v for v in recursos.vagas},
        "docas": {d.id: d for d in recursos.docas},
        "equipamentos": {e.id: e for e in recursos.equipamentos},
    }


def gravar_terminal(
    fabrica: FabricaDeUnidadeDeTrabalho,
    t: Terminal,
    operacoes: Sequence[Operacao] | None = None,
    *,
    instante: datetime = INSTANTE_DA_GRAVACAO,
) -> None:
    """Grava equipe, recursos, cadastro e operações do terminal de teste, com a ocupação atual.

    Ordem: recursos livres → cadastro e operações → ocupação real (as alocações apontam para
    operações, e as ocorrências para recursos, então um lado precisa existir antes do outro).
    """
    operacoes = list(t.operacoes if operacoes is None else operacoes)
    with fabrica() as uow:
        for f in (
            t.recepcao,
            t.inspetor,
            t.operador,
            t.operador_so_carga,
            t.supervisor,
            t.administrador,
        ):
            uow.funcionarios.adicionar(f)
        recursos = uow.recursos.carregar()
        base = livres(t.recursos)
        recursos.areas.extend(base.areas)
        recursos.vagas.extend(base.vagas)
        recursos.docas.extend(base.docas)
        recursos.equipamentos.extend(base.equipamentos)
        uow.recursos.salvar(recursos, instante)
        transportadoras: set[Any] = set()
        for op in operacoes:
            for transp in (op.caminhao.transportadora, op.transportadora):
                if transp.id not in transportadoras:
                    transportadoras.add(transp.id)
                    uow.transportadoras.adicionar(transp)
            uow.motoristas.adicionar(op.motorista)
            uow.caminhoes.adicionar(op.caminhao)
            uow.operacoes.adicionar(op)
        for v in t.recursos.vagas:
            alvo = recursos.obter_vaga(v.id)
            _copiar_ocupacao(v, alvo)
        for d in t.recursos.docas:
            alvo_d = recursos.obter_doca(d.id)
            _copiar_ocupacao(d, alvo_d)
        for e in t.recursos.equipamentos:
            alvo_e = recursos.obter_equipamento(e.id)
            _copiar_ocupacao(e, alvo_e)
        uow.recursos.salvar(recursos, instante)
        uow.commit()


def ocupados(recursos: Recursos) -> int:
    itens = (*recursos.vagas, *recursos.docas, *recursos.equipamentos)
    return sum(1 for r in itens if r.estado is EstadoRecurso.OCUPADO)


# --- concorrência ---------------------------------------------------------------------------
import threading  # noqa: E402
import time  # noqa: E402
from collections.abc import Callable  # noqa: E402


def pid_de(uow: Any) -> int:
    """Processo do PostgreSQL que atende a unidade de trabalho (para saber se ela está presa)."""
    return uow._sessao.execute(text("SELECT pg_backend_pid()")).scalar_one()


def esperar_preso(engine: Engine, pid: int, limite: float = 10.0) -> None:
    """Espera o processo ``pid`` ficar parado numa trava, esperando outra transação."""
    fim = time.monotonic() + limite
    with engine.connect() as con:
        while time.monotonic() < fim:
            espera = con.execute(
                text("SELECT wait_event_type FROM pg_stat_activity WHERE pid = :p"), {"p": pid}
            ).scalar()
            if espera == "Lock":
                return
            time.sleep(0.02)
    raise AssertionError("a segunda unidade de trabalho não ficou presa esperando a primeira")


class Paralela:
    """Roda ``acao(avisar_pid)`` em outra thread e guarda o resultado ou o erro.

    ``acao`` recebe uma função ``avisar(uow)``; chamá-la informa o pid do banco da unidade e libera
    ``esperar_pid``. Assim o teste sabe QUAL processo vigiar e prova que a segunda unidade
    realmente ficou esperando (não basta "rodou depois").
    """

    def __init__(self, acao: Callable[[Callable[[Any], None]], Any]) -> None:
        self.resultado: Any = None
        self.erro: BaseException | None = None
        self._pid: int | None = None
        self._pronto = threading.Event()

        def avisar(uow: Any) -> None:
            self._pid = pid_de(uow)
            self._pronto.set()

        def rodar() -> None:
            try:
                self.resultado = acao(avisar)
            except BaseException as erro:  # noqa: BLE001
                self.erro = erro
            finally:
                self._pronto.set()

        self._thread = threading.Thread(target=rodar, daemon=True)
        self._thread.start()

    def esperar_presa(self, engine: Engine) -> None:
        assert self._pronto.wait(10), "a thread não chegou a abrir a unidade de trabalho"
        assert self._pid is not None, f"a thread falhou antes de abrir: {self.erro!r}"
        esperar_preso(engine, self._pid)

    def terminar(self, limite: float = 15.0) -> None:
        self._thread.join(limite)
        assert not self._thread.is_alive(), "a thread não terminou (travada?)"
