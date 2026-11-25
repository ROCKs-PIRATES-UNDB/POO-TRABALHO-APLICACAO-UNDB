"""Registrar a chegada de um caminhão (B5, fluxo 5.1; B5.1: D3-T, D4-M, B-13).

O que decide e de onde vem:

- **Caminhão (D7.2, B-13)**: procurado pela placa canônica (``normalizar_placa``: maiúsculas e sem
  separadores); se não existe, é cadastrado agora, com a transportadora informada. Se existe, o
  cadastro dele é reaproveitado e **não é alterado**.
- **Transportadora (D3-T)**: pertence à **operação**. Reaproveita-se a que já tem o mesmo nome
  (sem distinguir maiúsculas nem espaços repetidos) ou cria-se uma. A transportadora informada
  nunca é descartada: se difere da do cadastro do caminhão, a operação guarda a informada e o
  evento de chegada registra a diferença. Operações anteriores não mudam.
- **Motorista (D7.1, D4-M)**: pertence à operação, mas o CADASTRO é único por documento
  (``normalizar_documento``). Mesmo documento reaproveita o cadastro existente (o nome já
  gravado permanece); sem documento igual, cria-se outro. O nome nunca identifica o motorista.
- **Operação ativa (D7.3)**: se o caminhão já tem uma, a chegada é recusada com a mensagem do
  domínio. Numa corrida entre duas chegadas, a garantia final é o índice único do banco
  (``OperacaoAtivaJaExiste``).
- **Etapa inicial**: do domínio (``FabricaOperacao``), a partir de ``documentacao_regular`` e
  ``exige_inspecao``, que chegam prontos de quem registra. O critério para exigir inspeção (D9)
  não é decidido aqui. Com inspeção exigida, nenhum caminho leva à entrada sem inspeção aprovada
  (D1).
- **Responsável**: o funcionário autenticado, entregue por quem chama (D5-R); nunca o cliente.
- **Instante**: o do relógio injetado (a chegada acontece agora; não há data vinda de fora).

Se duas chegadas cadastram a MESMA placa, transportadora ou documento ao mesmo tempo, a segunda
recebe o erro de duplicidade do banco; como a transação já está interrompida, o caso de uso a
refaz do início (agora o cadastro existe e é reaproveitado), até três tentativas.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from uuid import UUID

from app.application.casos_de_uso.visao import VisaoDaOperacao, visao_da
from app.application.erros import (
    MotoristaJaCadastrado,
    PlacaJaCadastrada,
    TransportadoraJaCadastrada,
)
from app.application.invariantes import confirmar_se_consistente
from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho
from app.core.tempo import Relogio
from app.domain.cadastro import Caminhao, Carga, Motorista, Transportadora, normalizar_placa
from app.domain.contexto import Contexto
from app.domain.operacao import verificar_sem_operacao_ativa
from app.domain.permissoes import (
    POLITICA_VIGENTE,
    REGISTRAR_CHEGADA,
    PoliticaDeFuncoes,
    ServicoDeTriagemComControleDeFuncao,
)
from app.domain.tipos import CaracteristicaCarga, TipoOperacao
from app.domain.triagem import ServicoDeTriagem


@dataclass(frozen=True)
class DadosDoMotorista:
    nome: str
    documento: str


@dataclass(frozen=True)
class ComandoRegistrarChegada:
    placa: str
    transportadora: str
    motorista: DadosDoMotorista
    descricao_carga: str
    caracteristicas: Collection[CaracteristicaCarga]
    tipo: TipoOperacao
    documentacao_regular: bool
    exige_inspecao: bool
    responsavel_id: UUID


@dataclass(frozen=True)
class ResultadoDaChegada:
    visao: VisaoDaOperacao
    caminhao_ja_cadastrado: bool
    motorista_ja_cadastrado: bool = False
    transportadora_difere_do_cadastro: bool = False


_CADASTROS_CONCORRENTES = (PlacaJaCadastrada, TransportadoraJaCadastrada, MotoristaJaCadastrado)
_TENTATIVAS = 3


class RegistrarChegada:
    def __init__(
        self,
        fabrica: FabricaDeUnidadeDeTrabalho,
        relogio: Relogio,
        triagem: ServicoDeTriagem | ServicoDeTriagemComControleDeFuncao | None = None,
        politica: PoliticaDeFuncoes = POLITICA_VIGENTE,
    ) -> None:
        self._fabrica = fabrica
        self._relogio = relogio
        self._politica = politica
        self._triagem = triagem or ServicoDeTriagemComControleDeFuncao(politica=politica)

    def executar(self, comando: ComandoRegistrarChegada) -> ResultadoDaChegada:
        for tentativa in range(_TENTATIVAS):
            try:
                return self._registrar(comando)
            except _CADASTROS_CONCORRENTES:
                # Outra chegada cadastrou a mesma placa, transportadora ou motorista entre a nossa
                # busca e a nossa gravação: refazer do início reaproveita o cadastro dela.
                if tentativa == _TENTATIVAS - 1:
                    raise
        raise AssertionError("inalcançável")  # pragma: no cover

    def _registrar(self, comando: ComandoRegistrarChegada) -> ResultadoDaChegada:
        ctx = Contexto(instante=self._relogio.agora())
        with self._fabrica() as uow:
            responsavel = uow.funcionarios.obter(comando.responsavel_id)
            self._politica.verificar(
                REGISTRAR_CHEGADA, responsavel
            )  # antes de gravar qualquer coisa
            # Valida e monta o que é só do domínio ANTES de gravar qualquer coisa.
            carga = Carga(comando.descricao_carga, frozenset(comando.caracteristicas))
            novo_motorista = Motorista(
                ctx.novo_id(), comando.motorista.nome, comando.motorista.documento
            )
            nova_transportadora = Transportadora(ctx.novo_id(), comando.transportadora)
            placa = normalizar_placa(comando.placa)

            transportadora = uow.transportadoras.buscar_por_nome(nova_transportadora.nome)
            if transportadora is None:
                transportadora = nova_transportadora
                uow.transportadoras.adicionar(transportadora)
            motorista = uow.motoristas.buscar_por_documento(novo_motorista.documento)
            motorista_ja_cadastrado = motorista is not None
            if motorista is None:
                motorista = novo_motorista
                uow.motoristas.adicionar(motorista)

            caminhao = uow.caminhoes.buscar_por_placa(placa)
            ja_cadastrado = caminhao is not None
            if caminhao is None:
                caminhao = Caminhao(ctx.novo_id(), placa, transportadora)
                uow.caminhoes.adicionar(caminhao)
            else:
                ativa = uow.operacoes.buscar_ativa_do_caminhao(caminhao.id)
                verificar_sem_operacao_ativa(caminhao, [] if ativa is None else [ativa])

            operacao = self._triagem.criar_operacao(
                caminhao,
                motorista,
                carga,
                comando.tipo,
                responsavel,
                ctx,
                documentacao_regular=comando.documentacao_regular,
                exige_inspecao=comando.exige_inspecao,
                transportadora=transportadora,
            )
            uow.operacoes.adicionar(operacao)
            recursos = uow.recursos.carregar()
            confirmar_se_consistente(uow, [operacao], recursos)
        return ResultadoDaChegada(
            visao_da(operacao, recursos),
            ja_cadastrado,
            motorista_ja_cadastrado,
            transportadora != caminhao.transportadora,
        )
