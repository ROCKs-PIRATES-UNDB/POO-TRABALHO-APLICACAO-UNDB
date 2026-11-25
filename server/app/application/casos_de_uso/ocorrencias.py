"""Ocorrências avulsas e resolução (B7).

- ``RegistrarOcorrencia``: qualquer funcionário ATIVO registra uma ocorrência numa operação
  (matriz: ``registrar_ocorrencia`` é de todas as funções). Não muda o estado da operação nem toca
  em recurso: ``interromper`` é o caminho de quem para a operação. Isso vale também para o tipo
  ``CAMINHAO_COM_PROBLEMA`` (D3-O), que é só registro.
- ``ResolverOcorrencia``: supervisão e administração. Não altera estado nem recursos.

Mesmo roteiro da B5/B6: permissão antes da trava, operação travada, gravação na mesma transação.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from app.application.casos_de_uso.visao import VisaoDaOperacao, visao_da
from app.application.invariantes import confirmar_se_consistente
from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho
from app.core.tempo import Relogio
from app.domain.contexto import Contexto
from app.domain.erros import NaoEncontrado
from app.domain.permissoes import (
    POLITICA_VIGENTE,
    REGISTRAR_OCORRENCIA,
    RESOLVER_OCORRENCIA,
    PoliticaDeFuncoes,
    ServicoComControleDeFuncao,
)
from app.domain.servico import ServicoDominioTerminal
from app.domain.tipos import ImpactoOcorrencia, SeveridadeOcorrencia, TipoOcorrencia, TipoRecurso


@dataclass(frozen=True)
class ComandoRegistrarOcorrencia:
    operacao_id: UUID
    responsavel_id: UUID
    tipo: TipoOcorrencia
    descricao: str
    severidade: SeveridadeOcorrencia = SeveridadeOcorrencia.MEDIA
    impacto: ImpactoOcorrencia = ImpactoOcorrencia.OPERACAO
    recurso_tipo: TipoRecurso | None = None
    recurso_id: UUID | None = None


@dataclass(frozen=True)
class ComandoResolverOcorrencia:
    operacao_id: UUID
    ocorrencia_id: UUID
    responsavel_id: UUID


class RegistrarOcorrencia:
    def __init__(
        self,
        fabrica: FabricaDeUnidadeDeTrabalho,
        relogio: Relogio,
        politica: PoliticaDeFuncoes = POLITICA_VIGENTE,
    ) -> None:
        self._fabrica = fabrica
        self._relogio = relogio
        self._politica = politica

    def executar(self, comando: ComandoRegistrarOcorrencia) -> VisaoDaOperacao:
        ctx = Contexto(instante=self._relogio.agora())
        with self._fabrica() as uow:
            responsavel = uow.funcionarios.obter(comando.responsavel_id)
            self._politica.verificar(REGISTRAR_OCORRENCIA, responsavel)  # antes de travar nada
            operacao = uow.operacoes.obter(comando.operacao_id, bloquear=True)
            recursos = uow.recursos.carregar()
            if comando.recurso_tipo is not None and comando.recurso_id is not None:
                if not recursos.existe(comando.recurso_tipo, comando.recurso_id):
                    raise NaoEncontrado("Recurso não encontrado.")
            operacao.registrar_ocorrencia(
                comando.tipo,
                comando.descricao,
                ctx,
                responsavel.id,
                severidade=comando.severidade,
                impacto=comando.impacto,
                recurso_tipo=comando.recurso_tipo,
                recurso_id=comando.recurso_id,
            )
            uow.operacoes.salvar(operacao)
            confirmar_se_consistente(uow, [operacao], recursos)
        return visao_da(operacao, recursos)


class ResolverOcorrencia:
    def __init__(
        self,
        fabrica: FabricaDeUnidadeDeTrabalho,
        relogio: Relogio,
        politica: PoliticaDeFuncoes = POLITICA_VIGENTE,
    ) -> None:
        self._fabrica = fabrica
        self._relogio = relogio
        self._politica = politica

    def executar(self, comando: ComandoResolverOcorrencia) -> VisaoDaOperacao:
        ctx = Contexto(instante=self._relogio.agora())
        with self._fabrica() as uow:
            responsavel = uow.funcionarios.obter(comando.responsavel_id)
            self._politica.verificar(RESOLVER_OCORRENCIA, responsavel)  # antes de travar nada
            operacao = uow.operacoes.obter(comando.operacao_id, bloquear=True)
            recursos = uow.recursos.carregar()
            servico = ServicoComControleDeFuncao(ServicoDominioTerminal(recursos), self._politica)
            servico.resolver_ocorrencia(operacao, comando.ocorrencia_id, responsavel, ctx)
            uow.operacoes.salvar(operacao)
            confirmar_se_consistente(uow, [operacao], recursos)
        return visao_da(operacao, recursos)
