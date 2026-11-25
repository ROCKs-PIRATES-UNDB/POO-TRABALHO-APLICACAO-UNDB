"""Cenário determinístico para os testes do domínio.

Nada aqui lê o relógio nem sorteia UUID: instantes saem de ``T0`` + minutos e os ids vêm de
um contador. Os testes descrevem situações do terminal (caminhão, vaga, doca) sem repetir
montagem.
"""

from __future__ import annotations

import copy
import itertools
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from uuid import UUID

from app.domain.cadastro import Caminhao, Carga, Funcionario, Motorista, Transportadora
from app.domain.contexto import Contexto
from app.domain.erros import ErroDeDominio
from app.domain.operacao import Operacao
from app.domain.recursos import Area, Doca, Equipamento, Recursos, Vaga
from app.domain.servico import ServicoDominioTerminal
from app.domain.tipos import (
    CaracteristicaCarga as C,
)
from app.domain.tipos import (
    EstadoCaminhao,
    FuncaoFuncionario,
    TipoOperacao,
)
from app.domain.triagem import ServicoDeTriagem

T0 = datetime(2026, 1, 5, 8, 0, tzinfo=timezone.utc)
CARGA, DESCARGA = TipoOperacao.CARGA, TipoOperacao.DESCARGA


def corromper(objeto, **campos) -> None:
    """Grava ``campos`` direto no objeto, contornando as regras (só para testes).

    Estado de ``Operacao``, ``Area``, ``Vaga``, ``Doca`` e ``Equipamento`` é somente leitura e só
    muda por métodos que validam. Os testes de ``verificar_invariantes`` e de persistência
    precisam de objetos JÁ corrompidos (como dados gravados por fora do sistema); este é o único
    ponto que faz isso, para ficar óbvio e fácil de achar.
    """
    for nome, valor in campos.items():
        privado = f"_{nome}"
        setattr(objeto, privado if hasattr(objeto, privado) else nome, valor)


def uid(n: int) -> UUID:
    """Id fixo de recurso/funcionário (faixa separada da dos ids gerados pelo contexto)."""
    return UUID(int=10_000 + n)


def _gerador() -> Callable[[], UUID]:
    contador = itertools.count(1)
    return lambda: UUID(int=next(contador))


@dataclass
class Terminal:
    """Terminal de teste: 3 áreas, 3 vagas, 3 docas, 2 equipamentos e uma equipe."""

    recursos: Recursos
    servico: ServicoDominioTerminal
    triagem: ServicoDeTriagem
    recepcao: Funcionario
    inspetor: Funcionario
    operador: Funcionario
    operador_so_carga: Funcionario
    supervisor: Funcionario
    administrador: Funcionario
    operacoes: list[Operacao] = field(default_factory=list)
    _novo_id: Callable[[], UUID] = field(default_factory=_gerador)
    _placas: itertools.count = field(default_factory=lambda: itertools.count(1))
    _transportadoras: dict[str, Transportadora] = field(default_factory=dict)

    def transportadora(self, nome: str = "Transportadora Teste") -> Transportadora:
        """Uma só instância por nome (D3-T: a transportadora é reaproveitada, não duplicada)."""
        if nome not in self._transportadoras:
            self._transportadoras[nome] = Transportadora(self._novo_id(), nome)
        return self._transportadoras[nome]

    # --- atalhos de recurso -----------------------------------------------------------------
    @property
    def area_comum(self) -> Area:
        return self.recursos.areas[0]

    @property
    def area_fria(self) -> Area:
        return self.recursos.areas[1]

    @property
    def area_perigosa(self) -> Area:
        return self.recursos.areas[2]

    @property
    def vaga_comum(self) -> Vaga:
        return self.recursos.vagas[0]

    @property
    def vaga_fria(self) -> Vaga:
        return self.recursos.vagas[1]

    @property
    def vaga_perigosa(self) -> Vaga:
        return self.recursos.vagas[2]

    @property
    def doca_comum(self) -> Doca:
        return self.recursos.docas[0]

    @property
    def doca_fria(self) -> Doca:
        return self.recursos.docas[1]

    @property
    def doca_perigosa(self) -> Doca:
        return self.recursos.docas[2]

    @property
    def equip_geral(self) -> Equipamento:
        return self.recursos.equipamentos[0]

    @property
    def equip_fragil(self) -> Equipamento:
        return self.recursos.equipamentos[1]

    # --- contexto e operações ---------------------------------------------------------------
    def ctx(self, minutos: float = 0) -> Contexto:
        return Contexto(instante=T0 + timedelta(minutes=minutos), novo_id=self._novo_id)

    def chegar(
        self,
        *caracteristicas: C,
        tipo: TipoOperacao = DESCARGA,
        documentacao_regular: bool = True,
        exige_inspecao: bool = False,
        minutos: float = 0,
        placa: str | None = None,
    ) -> Operacao:
        n = next(self._placas)
        caminhao = Caminhao(
            id=self._novo_id(),
            placa=placa or f"TST{n:04d}",
            transportadora=self.transportadora(),
        )
        motorista = Motorista(self._novo_id(), f"Motorista {n}", f"DOC{n}")
        carga = Carga("Carga de teste", frozenset(caracteristicas or (C.COMUM,)))
        operacao = self.triagem.criar_operacao(
            caminhao,
            motorista,
            carga,
            tipo,
            self.recepcao,
            self.ctx(minutos),
            documentacao_regular=documentacao_regular,
            exige_inspecao=exige_inspecao,
        )
        self.operacoes.append(operacao)
        return operacao

    def levar_a(
        self,
        operacao: Operacao,
        estado: EstadoCaminhao,
        *,
        minutos: float = 0,
    ) -> Operacao:
        """Leva a operação, pelo caminho normal, até ``estado`` (sem sair da etapa pedida)."""
        s, ctx = self.servico, self.ctx(minutos)
        E = EstadoCaminhao
        if operacao.estado is E.AGUARDANDO_DOCUMENTACAO and estado is not E.AGUARDANDO_DOCUMENTACAO:
            self.triagem.validar_documentacao(operacao, True, self.recepcao, ctx)
        if operacao.estado is E.AGUARDANDO_INSPECAO and estado is not E.AGUARDANDO_INSPECAO:
            self.triagem.registrar_inspecao(operacao, "Aprovada", True, self.inspetor, ctx)
        if operacao.estado is E.AGUARDANDO_ENTRADA and estado is not E.AGUARDANDO_ENTRADA:
            vaga = s.previa_alocacao(operacao).vaga
            assert vaga is not None, "sem vaga livre para levar ao pátio"
            s.autorizar_entrada(operacao, vaga.id, self.recepcao, ctx)
        if operacao.estado is E.NO_PATIO and estado in (
            E.AGUARDANDO_RECURSO,
            E.EM_OPERACAO,
            E.AGUARDANDO_LIBERACAO,
            E.FINALIZADO,
        ):
            s.iniciar_operacao(operacao, self.operador, ctx)
        if operacao.estado is E.EM_OPERACAO and estado in (E.AGUARDANDO_LIBERACAO, E.FINALIZADO):
            s.finalizar_operacao(operacao, self.operador, ctx)
        if operacao.estado is E.AGUARDANDO_LIBERACAO and estado is E.FINALIZADO:
            s.liberar_caminhao(operacao, self.recepcao, ctx)
        assert operacao.estado is estado, f"esperava {estado}, ficou em {operacao.estado}"
        return operacao

    def eventos(self, operacao: Operacao) -> list[str]:
        return [e.tipo.value for e in operacao.historico]

    def instantaneo(self) -> tuple:
        """Cópia profunda do que pode mudar (operações e recursos) para comparar depois."""
        return copy.deepcopy((self.operacoes, self.recursos))

    def estado_igual_a(self, antes: tuple) -> bool:
        return (self.operacoes, self.recursos) == antes

    def exigir_recusa_sem_efeito(
        self, chamada: Callable[[], object], erro: type[ErroDeDominio] = ErroDeDominio
    ) -> ErroDeDominio:
        """Executa ``chamada``, exige que levante ``erro`` e que NADA tenha mudado."""
        antes = self.instantaneo()
        try:
            chamada()
        except erro as exc:
            assert self.estado_igual_a(antes), "a recusa deixou efeito parcial"
            return exc
        raise AssertionError(f"esperava {erro.__name__}")


def montar_terminal() -> Terminal:
    comum = Area(uid(1), "Pátio A")
    fria = Area(uid(2), "Câmara fria", refrigerada=True)
    perigosa = Area(uid(3), "Área de perigosos", autorizada_carga_perigosa=True)
    recursos = Recursos(
        areas=[comum, fria, perigosa],
        vagas=[
            Vaga(uid(11), "V-01", comum),
            Vaga(uid(12), "V-02", fria),
            Vaga(uid(13), "V-03", perigosa),
        ],
        docas=[
            Doca(uid(21), "D-01", comum),
            Doca(uid(22), "D-02", fria, tipo=DESCARGA),
            Doca(uid(23), "D-03", perigosa),
        ],
        equipamentos=[
            Equipamento(uid(31), "Empilhadeira 1"),
            Equipamento(uid(32), "Empilhadeira 2", aceita_carga_fragil=True),
        ],
    )

    def func(n: int, nome: str, funcao: FuncaoFuncionario, *hab: TipoOperacao) -> Funcionario:
        return Funcionario(uid(n), nome, funcao, frozenset(hab))

    F = FuncaoFuncionario
    return Terminal(
        recursos=recursos,
        servico=ServicoDominioTerminal(recursos),
        triagem=ServicoDeTriagem(),
        recepcao=func(41, "Rita", F.RECEPCAO),
        inspetor=func(42, "Iago", F.INSPETOR),
        operador=func(43, "Otávio", F.OPERADOR, CARGA, DESCARGA),
        operador_so_carga=func(44, "Olga", F.OPERADOR, CARGA),
        supervisor=func(45, "Sônia", F.SUPERVISOR),
        administrador=func(46, "Adriano", F.ADMINISTRADOR),
    )
