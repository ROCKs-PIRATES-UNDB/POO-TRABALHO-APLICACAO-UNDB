"""Manutenção e interdição (B7): supervisão e administração mudam a disponibilidade dos recursos.

- Manutenção: vaga, doca ou equipamento LIVRE/DISPONÍVEL entra e sai de manutenção. Recurso
  OCUPADO não pode (o domínio recusa): primeiro encerra-se ou interrompe-se a operação.
- Interdição: a área é interditada com motivo (recusada se houver recurso ocupado nela) ou
  reaberta. Área interditada não recebe vaga nem doca para novas alocações.

Os recursos são travados em ordem fixa (``carregar(bloquear=True)``), como nos demais casos de
uso, então a mudança não corre contra uma alocação em andamento. A permissão é checada antes.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from app.application.invariantes import confirmar_se_consistente
from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho
from app.core.tempo import Relogio
from app.domain.contexto import Contexto
from app.domain.permissoes import (
    ALTERAR_INTERDICAO,
    ALTERAR_MANUTENCAO,
    POLITICA_VIGENTE,
    PoliticaDeFuncoes,
    ServicoComControleDeFuncao,
)
from app.domain.recursos import Area, Recursos
from app.domain.servico import ServicoDominioTerminal
from app.domain.tipos import TipoRecurso


@dataclass(frozen=True)
class ComandoManutencao:
    responsavel_id: UUID
    tipo: TipoRecurso
    recurso_id: UUID
    em_manutencao: bool


@dataclass(frozen=True)
class ComandoInterdicao:
    responsavel_id: UUID
    area_id: UUID
    interditada: bool
    motivo: str | None = None


class AlterarManutencao:
    def __init__(
        self,
        fabrica: FabricaDeUnidadeDeTrabalho,
        relogio: Relogio,
        politica: PoliticaDeFuncoes = POLITICA_VIGENTE,
    ) -> None:
        self._fabrica = fabrica
        self._relogio = relogio
        self._politica = politica

    def executar(self, comando: ComandoManutencao) -> Recursos:
        ctx = Contexto(instante=self._relogio.agora())
        with self._fabrica() as uow:
            responsavel = uow.funcionarios.obter(comando.responsavel_id)
            self._politica.verificar(ALTERAR_MANUTENCAO, responsavel)  # antes de travar nada
            recursos = uow.recursos.carregar(bloquear=True)
            servico = ServicoComControleDeFuncao(ServicoDominioTerminal(recursos), self._politica)
            servico.alterar_manutencao(
                comando.tipo, comando.recurso_id, comando.em_manutencao, responsavel
            )
            uow.recursos.salvar(recursos, ctx.instante)
            confirmar_se_consistente(uow, [], recursos)
        return recursos


class AlterarInterdicao:
    def __init__(
        self,
        fabrica: FabricaDeUnidadeDeTrabalho,
        relogio: Relogio,
        politica: PoliticaDeFuncoes = POLITICA_VIGENTE,
    ) -> None:
        self._fabrica = fabrica
        self._relogio = relogio
        self._politica = politica

    def executar(self, comando: ComandoInterdicao) -> Area:
        ctx = Contexto(instante=self._relogio.agora())
        with self._fabrica() as uow:
            responsavel = uow.funcionarios.obter(comando.responsavel_id)
            self._politica.verificar(ALTERAR_INTERDICAO, responsavel)  # antes de travar nada
            recursos = uow.recursos.carregar(bloquear=True)
            servico = ServicoComControleDeFuncao(ServicoDominioTerminal(recursos), self._politica)
            area = servico.alterar_interdicao(
                comando.area_id, comando.interditada, responsavel, comando.motivo
            )
            uow.recursos.salvar(recursos, ctx.instante)
            confirmar_se_consistente(uow, [], recursos)
        return area
