"""Capacidade do terminal (RF10): a administração acrescenta e desativa vagas, docas e equipamentos.

- Acrescentar cria recursos NOVOS e ativos, com código ou nome gerado depois do maior já usado
  (ativo ou desativado), na área e com os atributos informados.
- "Reduzir" é DESATIVAR recursos escolhidos, um a um. O recurso não é apagado: alocações,
  ocorrências e eventos que o citam continuam apontando para ele. Só recurso livre, fora de
  manutenção e (vaga e doca) em área não interditada pode ser desativado; o domínio recusa o resto.

Quem escolhe o que sai é a pessoa, e não o sistema: vagas e docas diferem por área (refrigerada,
perigosa) e por tipo, então "tirar duas vagas" sem dizer quais poderia eliminar a única vaga
refrigerada.

Os recursos são travados em ordem fixa (``carregar(bloquear=True)``), como nos demais casos de
uso, então a mudança não corre contra uma alocação em andamento. A permissão é checada antes.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from app.application.invariantes import confirmar_se_consistente
from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho
from app.core.tempo import Relogio
from app.domain.cadastro import Funcionario
from app.domain.contexto import Contexto
from app.domain.permissoes import (
    ADICIONAR_DOCAS,
    ADICIONAR_EQUIPAMENTOS,
    ADICIONAR_VAGAS,
    DESATIVAR_RECURSO,
    POLITICA_VIGENTE,
    PoliticaDeFuncoes,
    ServicoComControleDeFuncao,
)
from app.domain.recursos import Capacidade, Doca, Equipamento, Vaga
from app.domain.servico import ServicoDominioTerminal
from app.domain.tipos import CategoriaEquipamento, TipoOperacao, TipoRecurso


@dataclass(frozen=True)
class ComandoAdicionarVagas:
    responsavel_id: UUID
    area_id: UUID
    quantidade: int


@dataclass(frozen=True)
class ComandoAdicionarDocas:
    responsavel_id: UUID
    area_id: UUID
    quantidade: int
    tipo: TipoOperacao | None = None  # None = aceita carga e descarga


@dataclass(frozen=True)
class ComandoAdicionarEquipamentos:
    responsavel_id: UUID
    categoria: CategoriaEquipamento
    quantidade: int
    tipos_compativeis: frozenset[TipoOperacao] | None = None  # None = carga e descarga
    aceita_carga_fragil: bool = False


@dataclass(frozen=True)
class ComandoDesativarRecurso:
    responsavel_id: UUID
    tipo: TipoRecurso
    recurso_id: UUID


@dataclass(frozen=True)
class ResultadoDaCapacidade:
    """``afetados``: códigos (vaga, doca) ou nomes (equipamento) dos recursos criados ou
    desativados. ``capacidade``: a contagem depois da mudança."""

    afetados: tuple[str, ...]
    capacidade: Capacidade


def _rotulo(recurso: Vaga | Doca | Equipamento) -> str:
    return recurso.nome if isinstance(recurso, Equipamento) else recurso.codigo


class _CasoDeCapacidade:
    def __init__(
        self,
        fabrica: FabricaDeUnidadeDeTrabalho,
        relogio: Relogio,
        politica: PoliticaDeFuncoes = POLITICA_VIGENTE,
    ) -> None:
        self._fabrica = fabrica
        self._relogio = relogio
        self._politica = politica

    def _alterar(
        self,
        responsavel_id: UUID,
        permissao: str,
        acao: Callable[
            [ServicoComControleDeFuncao, Funcionario, Contexto],
            list[Vaga] | list[Doca] | list[Equipamento] | Vaga | Doca | Equipamento,
        ],
    ) -> ResultadoDaCapacidade:
        ctx = Contexto(instante=self._relogio.agora())
        with self._fabrica() as uow:
            responsavel = uow.funcionarios.obter(responsavel_id)
            self._politica.verificar(permissao, responsavel)  # antes de travar nada
            recursos = uow.recursos.carregar(bloquear=True)
            servico = ServicoComControleDeFuncao(ServicoDominioTerminal(recursos), self._politica)
            resultado = acao(servico, responsavel, ctx)
            afetados = resultado if isinstance(resultado, list) else [resultado]
            uow.recursos.salvar(recursos, ctx.instante)
            confirmar_se_consistente(uow, [], recursos)
            return ResultadoDaCapacidade(
                afetados=tuple(_rotulo(r) for r in afetados), capacidade=recursos.capacidade()
            )


class AdicionarVagas(_CasoDeCapacidade):
    def executar(self, comando: ComandoAdicionarVagas) -> ResultadoDaCapacidade:
        return self._alterar(
            comando.responsavel_id,
            ADICIONAR_VAGAS,
            lambda servico, responsavel, ctx: servico.adicionar_vagas(
                comando.area_id, comando.quantidade, responsavel, ctx
            ),
        )


class AdicionarDocas(_CasoDeCapacidade):
    def executar(self, comando: ComandoAdicionarDocas) -> ResultadoDaCapacidade:
        return self._alterar(
            comando.responsavel_id,
            ADICIONAR_DOCAS,
            lambda servico, responsavel, ctx: servico.adicionar_docas(
                comando.area_id, comando.quantidade, responsavel, ctx, comando.tipo
            ),
        )


class AdicionarEquipamentos(_CasoDeCapacidade):
    def executar(self, comando: ComandoAdicionarEquipamentos) -> ResultadoDaCapacidade:
        return self._alterar(
            comando.responsavel_id,
            ADICIONAR_EQUIPAMENTOS,
            lambda servico, responsavel, ctx: servico.adicionar_equipamentos(
                comando.categoria,
                comando.quantidade,
                responsavel,
                ctx,
                comando.tipos_compativeis,
                comando.aceita_carga_fragil,
            ),
        )


class DesativarRecurso(_CasoDeCapacidade):
    def executar(self, comando: ComandoDesativarRecurso) -> ResultadoDaCapacidade:
        return self._alterar(
            comando.responsavel_id,
            DESATIVAR_RECURSO,
            lambda servico, responsavel, _ctx: servico.desativar_recurso(
                comando.tipo, comando.recurso_id, responsavel
            ),
        )
