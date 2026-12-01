"""Escolha e reserva de recursos para iniciar (ou retomar) uma operação.

Regra central da D2: a alocação é **atômica**. Ou a operação recebe vaga, doca e equipamento
juntos, ou não reserva nenhum. Nada é reservado antes de o conjunto estar completo, então
não há como sobrar recurso preso por uma operação que não chegou a começar (defeito B-01).

A escolha é determinística: vaga atual da operação (se ainda serve) ou a primeira vaga livre
adequada na ordem de preferência (M8.2: as de área sem característica especial vêm antes, ver
``vagas_em_ordem_de_preferencia``); primeira doca adequada na ordem de preferência (área sem
característica especial primeiro e, dentro do nível, doca do tipo da operação antes da sem tipo, ver
``docas_em_ordem_de_preferencia``); primeiro equipamento compatível, na ordem em que ``Recursos``
guarda a lista.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.cadastro import Funcionario
from app.domain.compatibilidade import (
    area_adequada,
    doca_adequada,
    docas_em_ordem_de_preferencia,
    equipamento_compativel,
    vaga_adequada,
    vagas_em_ordem_de_preferencia,
)
from app.domain.contexto import Contexto
from app.domain.erros import ErroDeDominio
from app.domain.operacao import Operacao
from app.domain.recursos import Doca, Equipamento, Recursos, Vaga
from app.domain.tipos import FuncaoFuncionario


@dataclass(frozen=True)
class SelecaoDeRecursos:
    """O conjunto que seria reservado agora. Cada item é ``None`` quando não há candidato."""

    vaga: Vaga | None
    doca: Doca | None
    equipamento: Equipamento | None

    @property
    def completa(self) -> bool:
        return not self.faltando

    @property
    def faltando(self) -> tuple[str, ...]:
        itens = (("vaga", self.vaga), ("doca", self.doca), ("equipamento", self.equipamento))
        return tuple(nome for nome, recurso in itens if recurso is None)


@dataclass(frozen=True)
class ResultadoInicio:
    """``iniciada=False`` não é erro: a operação ficou aguardando recurso (``selecao.faltando``)."""

    iniciada: bool
    retomada: bool
    selecao: SelecaoDeRecursos


class AlocadorDeRecursos:
    def __init__(self, recursos: Recursos) -> None:
        self._recursos = recursos

    def selecionar(self, operacao: Operacao) -> SelecaoDeRecursos:
        """Prévia sem efeito colateral. É a mesma escolha que ``iniciar`` faz."""
        recursos, carga, tipo = self._recursos, operacao.carga, operacao.tipo
        atual = recursos.vaga_da(operacao.id)
        if atual is not None and area_adequada(atual.area, carga):
            vaga: Vaga | None = atual
        else:
            vaga = next(
                (
                    v
                    for v in vagas_em_ordem_de_preferencia(recursos.vagas)
                    if vaga_adequada(v, carga)
                ),
                None,
            )
        return SelecaoDeRecursos(
            vaga=vaga,
            doca=next(
                (
                    d
                    for d in docas_em_ordem_de_preferencia(recursos.docas, tipo)
                    if doca_adequada(d, carga, tipo)
                ),
                None,
            ),
            equipamento=next(
                (e for e in recursos.equipamentos if equipamento_compativel(e, carga, tipo)), None
            ),
        )

    @staticmethod
    def verificar_operador(operador: Funcionario, operacao: Operacao) -> None:
        """RF03: quem inicia é operador habilitado para o tipo (carga/descarga) da operação."""
        if operador.funcao is not FuncaoFuncionario.OPERADOR:
            raise ErroDeDominio("Funcionário não tem função de operador.")
        if not operador.habilitado_para(operacao.tipo):
            raise ErroDeDominio(f"Funcionário não está habilitado para {operacao.tipo.value}.")

    def iniciar(self, operacao: Operacao, operador: Funcionario, ctx: Contexto) -> ResultadoInicio:
        """Inicia ou retoma. Sem conjunto completo: não reserva nada e deixa aguardando recurso."""
        operacao.verificar_pode_iniciar()
        self.verificar_operador(operador, operacao)

        selecao = self.selecionar(operacao)
        if not selecao.completa:
            operacao.registrar_espera_por_recurso(ctx, operador.id)
            return ResultadoInicio(iniciada=False, retomada=False, selecao=selecao)

        vaga, doca, equipamento = selecao.vaga, selecao.doca, selecao.equipamento
        assert vaga is not None and doca is not None and equipamento is not None  # noqa: S101
        vaga_atual = self._recursos.vaga_da(operacao.id)
        # Valida e registra primeiro; as reservas abaixo não falham porque a seleção só traz livres.
        retomada = operacao.registrar_inicio(ctx, operador.id)
        if vaga_atual is not None and vaga_atual is not vaga:
            vaga_atual.liberar()  # a vaga mantida deixou de servir (ex.: área interditada)
        if vaga_atual is not vaga:
            vaga.ocupar(operacao.id)
        doca.ocupar(operacao.id)
        equipamento.ocupar(operacao.id)
        return ResultadoInicio(iniciada=True, retomada=retomada, selecao=selecao)
