"""Uma viagem (a vida de uma operação) escrita como passos sobre a linha do tempo.

``Viagem`` guarda o que identifica a operação (placa, motorista, carga) e o que só se sabe durante
a carga (o id da operação criada). ``Trilha`` é o construtor: cada método avança o cursor de tempo
e registra UM passo, que chama o caso de uso correspondente. As trilhas só descrevem; quem executa
é o ``Roteiro`` (em ordem de instante).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from app.application.casos_de_uso import (
    ComandoAutorizarEntrada,
    ComandoCancelar,
    ComandoDaOperacao,
    ComandoInterromper,
    ComandoManutencao,
    ComandoRegistrarChegada,
    ComandoRegistrarInspecao,
    ComandoRegistrarOcorrencia,
    ComandoResolverOcorrencia,
    ComandoValidarDocumentacao,
    DadosDoMotorista,
)
from app.application.demonstracao_completa.catalogo import CargaDeDemonstracao
from app.application.demonstracao_completa.linha_do_tempo import ErroDaDemonstracao, Roteiro
from app.application.demonstracao_completa.maquina import Maquina
from app.domain.tipos import ImpactoOcorrencia, SeveridadeOcorrencia, TipoOcorrencia, TipoRecurso


@dataclass
class Viagem:
    cenario: str
    placa: str
    transportadora: str
    motorista_nome: str
    motorista_documento: str
    carga: CargaDeDemonstracao
    exige_inspecao: bool = False
    # só preenchidos durante a carga:
    operacao_id: UUID | None = None
    ocorrencia_pendente_id: UUID | None = None
    equipamentos_quebrados: list[UUID] = field(default_factory=list)

    @property
    def id(self) -> UUID:
        if self.operacao_id is None:
            raise ErroDaDemonstracao(f"{self.placa}: a chegada ainda não foi registrada.")
        return self.operacao_id


class Trilha:
    """Passos de UMA viagem. ``depois`` é o intervalo, em minutos, desde o passo anterior."""

    def __init__(self, roteiro: Roteiro, viagem: Viagem, inicio: datetime) -> None:
        self._roteiro = roteiro
        self.viagem = viagem
        self.agora = inicio

    def _passo(self, depois: int, descricao: str, acao) -> Trilha:  # noqa: ANN001
        self.agora += timedelta(minutes=max(1, depois))
        self._roteiro.adicionar(
            self.agora, self.viagem.cenario, f"{self.viagem.placa}: {descricao}", acao
        )
        return self

    # --- triagem --------------------------------------------------------------------------------
    def chegar(self, por: str, *, regular: bool = True) -> Trilha:
        v = self.viagem

        def acao(m: Maquina) -> None:
            resultado = m.chegada.executar(
                ComandoRegistrarChegada(
                    placa=v.placa,
                    transportadora=v.transportadora,
                    motorista=DadosDoMotorista(v.motorista_nome, v.motorista_documento),
                    descricao_carga=v.carga.descricao,
                    caracteristicas=v.carga.caracteristicas,
                    tipo=v.carga.tipo,
                    documentacao_regular=regular,
                    exige_inspecao=v.exige_inspecao,
                    responsavel_id=m.quem(por),
                )
            )
            v.operacao_id = resultado.visao.operacao.id

        # A chegada acontece no instante inicial: o cursor não avança antes dela.
        self._roteiro.adicionar(self.agora, v.cenario, f"{v.placa}: chegada", acao)
        return self

    def validar_documentacao(
        self, regular: bool, por: str, observacao: str | None = None, *, depois: int = 1
    ) -> Trilha:
        v = self.viagem
        return self._passo(
            depois,
            f"documentação {'regular' if regular else 'irregular'}",
            lambda m: m.documentacao.executar(
                ComandoValidarDocumentacao(v.id, regular, m.quem(por), observacao)
            ),
        )

    def inspecionar(self, aprovada: bool, por: str, resultado: str, *, depois: int = 1) -> Trilha:
        v = self.viagem
        return self._passo(
            depois,
            f"inspeção {'aprovada' if aprovada else 'reprovada'}",
            lambda m: m.inspecao.executar(
                ComandoRegistrarInspecao(v.id, resultado, aprovada, m.quem(por))
            ),
        )

    # --- pátio e execução -----------------------------------------------------------------------
    def entrar(
        self, por: str, *, vaga: str | None = None, indice: int = 0, depois: int = 1
    ) -> Trilha:
        v = self.viagem

        def acao(m: Maquina) -> None:
            vaga_id = m.escolher_vaga(v.id, por, v.carga, preferida=vaga, indice=indice)
            m.entrada.executar(ComandoAutorizarEntrada(v.id, vaga_id, m.quem(por)))

        return self._passo(depois, "entrada no pátio", acao)

    def iniciar(self, por: str, *, aguardando: bool = False, depois: int = 1) -> Trilha:
        """Inicia (ou retoma). ``aguardando=True`` espera que falte recurso e a operação fique em
        ``AGUARDANDO_RECURSO``; o contrário é uma falha do roteiro, que desfaz a carga."""
        v = self.viagem

        def acao(m: Maquina) -> None:
            r = m.iniciar.executar(ComandoDaOperacao(v.id, m.quem(por)))
            if r.iniciada == aguardando:
                esperado = "aguardar recurso" if aguardando else "iniciar"
                raise ErroDaDemonstracao(
                    f"{v.placa}: o roteiro esperava {esperado}, mas faltou/sobrou recurso "
                    f"({', '.join(r.faltando) or 'nada faltou'})."
                )

        return self._passo(depois, "aguardar recurso" if aguardando else "iniciar", acao)

    def parar(
        self,
        por: str,
        descricao: str,
        *,
        quebrado: bool = False,
        severidade: SeveridadeOcorrencia | None = None,
        impacto: ImpactoOcorrencia | None = None,
        depois: int = 1,
    ) -> Trilha:
        v = self.viagem

        def acao(m: Maquina) -> None:
            visao = m.interromper.executar(
                ComandoInterromper(v.id, m.quem(por), descricao, quebrado, severidade, impacto)
            )
            aberta = visao.operacao.ocorrencias[-1]
            if quebrado and aberta.recurso_id is not None:
                v.equipamentos_quebrados.append(aberta.recurso_id)

        return self._passo(
            depois, "interrupção por equipamento quebrado" if quebrado else "interrupção", acao
        )

    def cancelar(self, por: str, motivo: str, *, depois: int = 1) -> Trilha:
        v = self.viagem
        return self._passo(
            depois,
            "cancelamento",
            lambda m: m.cancelar.executar(ComandoCancelar(v.id, m.quem(por), motivo)),
        )

    def finalizar(self, por: str, *, depois: int = 1) -> Trilha:
        v = self.viagem
        return self._passo(
            depois,
            "finalização",
            lambda m: m.finalizar.executar(ComandoDaOperacao(v.id, m.quem(por))),
        )

    def liberar(self, por: str, *, depois: int = 1) -> Trilha:
        v = self.viagem
        return self._passo(
            depois,
            "liberação",
            lambda m: m.liberar.executar(ComandoDaOperacao(v.id, m.quem(por))),
        )

    # --- ocorrências ----------------------------------------------------------------------------
    def ocorrencia(
        self,
        por: str,
        tipo: TipoOcorrencia,
        descricao: str,
        severidade: SeveridadeOcorrencia,
        impacto: ImpactoOcorrencia,
        *,
        pendente: bool = False,
        depois: int = 1,
    ) -> Trilha:
        """Ocorrência avulsa. ``pendente=True`` a deixa aberta mesmo depois da operação liberada
        (a varredura diária da supervisão não a resolve)."""
        v = self.viagem

        def acao(m: Maquina) -> None:
            visao = m.ocorrencia.executar(
                ComandoRegistrarOcorrencia(v.id, m.quem(por), tipo, descricao, severidade, impacto)
            )
            if pendente:
                v.ocorrencia_pendente_id = visao.operacao.ocorrencias[-1].id

        return self._passo(depois, f"ocorrência {tipo.value}", acao)


def resolver_e_devolver(m: Maquina, viagens: list[Viagem], supervisao: str) -> None:
    """Varredura da supervisão: resolve as ocorrências abertas das viagens (menos a deixada
    pendente de propósito) e devolve ao uso o equipamento que quebrou nelas."""
    quem = m.quem(supervisao)
    for v in viagens:
        operacao = m.consultar.executar(v.id).operacao
        for ocorrencia in operacao.ocorrencias:
            if ocorrencia.aberta and ocorrencia.id != v.ocorrencia_pendente_id:
                m.resolver.executar(ComandoResolverOcorrencia(operacao.id, ocorrencia.id, quem))
        for equipamento_id in v.equipamentos_quebrados:
            m.manutencao.executar(
                ComandoManutencao(quem, TipoRecurso.EQUIPAMENTO, equipamento_id, False)
            )


def varredura(viagens: list[Viagem]) -> Callable[[Maquina], None]:
    """Passo que resolve o que sobrou aberto nas viagens dadas e devolve o que quebrou."""

    def passo(m: Maquina) -> None:
        resolver_e_devolver(m, viagens, "supervisora")

    return passo


def manutencao(
    tipo: TipoRecurso, resolver_id: str, referencia: str, em_manutencao: bool
) -> Callable[[Maquina], None]:
    """Passo que põe (ou tira) de manutenção o recurso achado por ``resolver_id(referencia)``."""

    def passo(m: Maquina) -> None:
        recurso_id = getattr(m, resolver_id)(referencia)
        m.manutencao.executar(
            ComandoManutencao(m.quem("supervisora"), tipo, recurso_id, em_manutencao)
        )

    return passo
