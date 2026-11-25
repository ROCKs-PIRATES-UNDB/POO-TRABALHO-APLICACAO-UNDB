"""Autorizar a entrada do caminhão no pátio (B5, fluxo 5.4).

Entrada no pátio NÃO é início da operação: o caminhão sai de ``AGUARDANDO_ENTRADA`` para
``NO_PATIO`` e ocupa a vaga que quem autoriza escolheu (``vaga_id``). Não há escolha automática
de vaga, nem doca, nem equipamento (isso é da B6).

As regras são do domínio, pela porta única (``ServicoDominioTerminal.autorizar_entrada``, atrás
do proxy de funções): a operação precisa estar em ``AGUARDANDO_ENTRADA``; a vaga precisa existir,
estar livre e ser adequada à carga (área não interditada; carga refrigerada exige área
refrigerada, D6; carga perigosa exige área autorizada). Se não houver vaga adequada, a recusa não
muda nada e a operação segue em ``AGUARDANDO_ENTRADA``.

Ordem de bloqueio (B4): a operação primeiro e, depois, os recursos. Por isso duas entradas
disputando a mesma vaga se enfileiram e a segunda é recusada. A política de funções (D4-P) é
consultada ANTES de qualquer trava: quem não pode autorizar a entrada não enfileira ninguém.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from app.application.casos_de_uso.visao import VisaoDaOperacao, visao_da
from app.application.invariantes import confirmar_se_consistente
from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho
from app.core.tempo import Relogio
from app.domain.contexto import Contexto
from app.domain.permissoes import (
    AUTORIZAR_ENTRADA,
    POLITICA_VIGENTE,
    PoliticaDeFuncoes,
    ServicoComControleDeFuncao,
)
from app.domain.servico import ServicoDominioTerminal


@dataclass(frozen=True)
class ComandoAutorizarEntrada:
    operacao_id: UUID
    vaga_id: UUID
    responsavel_id: UUID


class AutorizarEntrada:
    def __init__(
        self,
        fabrica: FabricaDeUnidadeDeTrabalho,
        relogio: Relogio,
        politica: PoliticaDeFuncoes = POLITICA_VIGENTE,
    ) -> None:
        self._fabrica = fabrica
        self._relogio = relogio
        self._politica = politica

    def executar(self, comando: ComandoAutorizarEntrada) -> VisaoDaOperacao:
        ctx = Contexto(instante=self._relogio.agora())
        with self._fabrica() as uow:
            responsavel = uow.funcionarios.obter(comando.responsavel_id)
            self._politica.verificar(AUTORIZAR_ENTRADA, responsavel)  # antes de travar nada
            operacao = uow.operacoes.obter(comando.operacao_id, bloquear=True)
            recursos = uow.recursos.carregar(bloquear=True)
            servico = ServicoComControleDeFuncao(ServicoDominioTerminal(recursos), self._politica)
            servico.autorizar_entrada(operacao, comando.vaga_id, responsavel, ctx)
            uow.operacoes.salvar(operacao)
            uow.recursos.salvar(recursos, ctx.instante)
            confirmar_se_consistente(uow, [operacao], recursos)
        return visao_da(operacao, recursos)
