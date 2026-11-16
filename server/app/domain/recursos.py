"""Recursos do terminal: áreas, vagas, docas e equipamentos.

Decisão de projeto: a ocupação tem UMA fonte de verdade, o lado do recurso (``estado`` +
``operacao_id``). A operação não guarda ids de vaga/doca/equipamento; pergunta ao container
``Recursos`` (``vaga_da``, ``doca_da``, ``equipamento_da``). Assim não existe o risco de a operação
dizer uma coisa e o recurso outra (o Front verifica isso em ``VINCULO_ASSIMETRICO`` e
``RECURSO_ORFAO``; aqui o vínculo assimétrico não tem como ser representado).

Estados: vaga e doca usam ``LIVRE``; equipamento usa ``DISPONIVEL``; todos usam ``OCUPADO`` e
``EM_MANUTENCAO``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from uuid import UUID

from app.domain.erros import ErroDeDominio, ErroDeValidacao, NaoEncontrado
from app.domain.tipos import EstadoRecurso, TipoOperacao, TipoRecurso


@dataclass
class Area:
    id: UUID
    nome: str
    refrigerada: bool = False
    autorizada_carga_perigosa: bool = False
    interditada: bool = False
    motivo_interdicao: str | None = None


class _Ocupavel:
    """Comportamento comum de vaga, doca e equipamento (ocupar, liberar, manutenção)."""

    estado: EstadoRecurso
    operacao_id: UUID | None
    ESTADO_LIVRE: EstadoRecurso = EstadoRecurso.LIVRE

    @property
    def livre(self) -> bool:
        return self.estado is self.ESTADO_LIVRE

    def ocupar(self, operacao_id: UUID) -> None:
        if not self.livre:
            raise ErroDeDominio("Recurso indisponível.")
        self.estado = EstadoRecurso.OCUPADO
        self.operacao_id = operacao_id

    def liberar(self) -> None:
        """Devolve o recurso ao estado livre. Só age se estiver ocupado."""
        if self.estado is EstadoRecurso.OCUPADO:
            self.estado = self.ESTADO_LIVRE
            self.operacao_id = None

    def alterar_manutencao(self, em_manutencao: bool) -> None:
        if self.estado is EstadoRecurso.OCUPADO:
            raise ErroDeDominio("Não é possível alterar manutenção de recurso ocupado.")
        self.estado = EstadoRecurso.EM_MANUTENCAO if em_manutencao else self.ESTADO_LIVRE


@dataclass
class Vaga(_Ocupavel):
    id: UUID
    codigo: str
    area: Area
    estado: EstadoRecurso = EstadoRecurso.LIVRE
    operacao_id: UUID | None = None


@dataclass
class Doca(_Ocupavel):
    id: UUID
    codigo: str
    area: Area
    tipo: TipoOperacao | None = None  # None = aceita carga e descarga
    estado: EstadoRecurso = EstadoRecurso.LIVRE
    operacao_id: UUID | None = None


@dataclass
class Equipamento(_Ocupavel):
    id: UUID
    nome: str
    tipos_compativeis: frozenset[TipoOperacao] = frozenset(
        {TipoOperacao.CARGA, TipoOperacao.DESCARGA}
    )
    aceita_carga_fragil: bool = False
    estado: EstadoRecurso = EstadoRecurso.DISPONIVEL
    operacao_id: UUID | None = None

    ESTADO_LIVRE = EstadoRecurso.DISPONIVEL

    def __post_init__(self) -> None:
        self.tipos_compativeis = frozenset(self.tipos_compativeis)


def _ids_unicos(itens: list, rotulo: str) -> None:
    ids = [item.id for item in itens]
    if len(ids) != len(set(ids)):
        raise ErroDeValidacao(f"Há {rotulo} com identificador repetido.")


@dataclass
class Recursos:
    """Conjunto de recursos do terminal e consultas por operação."""

    areas: list[Area] = field(default_factory=list)
    vagas: list[Vaga] = field(default_factory=list)
    docas: list[Doca] = field(default_factory=list)
    equipamentos: list[Equipamento] = field(default_factory=list)

    def __post_init__(self) -> None:
        _ids_unicos(self.areas, "áreas")
        _ids_unicos(self.vagas, "vagas")
        _ids_unicos(self.docas, "docas")
        _ids_unicos(self.equipamentos, "equipamentos")

    # --- consulta por id -------------------------------------------------------------------
    @staticmethod
    def _achar(itens: list, id_: UUID, mensagem: str):  # noqa: ANN205
        for item in itens:
            if item.id == id_:
                return item
        raise NaoEncontrado(mensagem)

    def obter_area(self, id_: UUID) -> Area:
        return self._achar(self.areas, id_, "Área não encontrada.")

    def obter_vaga(self, id_: UUID) -> Vaga:
        return self._achar(self.vagas, id_, "Vaga não encontrada.")

    def obter_doca(self, id_: UUID) -> Doca:
        return self._achar(self.docas, id_, "Doca não encontrada.")

    def obter_equipamento(self, id_: UUID) -> Equipamento:
        return self._achar(self.equipamentos, id_, "Equipamento não encontrado.")

    def existe(self, tipo: TipoRecurso, id_: UUID) -> bool:
        colecoes: dict[TipoRecurso, Sequence[Area | Vaga | Doca | Equipamento]] = {
            TipoRecurso.AREA: self.areas,
            TipoRecurso.VAGA: self.vagas,
            TipoRecurso.DOCA: self.docas,
            TipoRecurso.EQUIPAMENTO: self.equipamentos,
        }
        return any(item.id == id_ for item in colecoes[tipo])

    # --- o que a operação ocupa ------------------------------------------------------------
    def vaga_da(self, operacao_id: UUID) -> Vaga | None:
        return next(
            (
                v
                for v in self.vagas
                if v.operacao_id == operacao_id and v.estado is EstadoRecurso.OCUPADO
            ),
            None,
        )

    def doca_da(self, operacao_id: UUID) -> Doca | None:
        return next(
            (
                d
                for d in self.docas
                if d.operacao_id == operacao_id and d.estado is EstadoRecurso.OCUPADO
            ),
            None,
        )

    def equipamento_da(self, operacao_id: UUID) -> Equipamento | None:
        return next(
            (
                e
                for e in self.equipamentos
                if e.operacao_id == operacao_id and e.estado is EstadoRecurso.OCUPADO
            ),
            None,
        )

    def liberar_da_operacao(
        self,
        operacao_id: UUID,
        *,
        manter_vaga: bool = False,
        equipamento_em_manutencao: bool = False,
    ) -> None:
        """Libera doca, equipamento e (salvo ``manter_vaga``) a vaga ocupados pela operação.

        ``equipamento_em_manutencao`` deixa o equipamento liberado em ``EM_MANUTENCAO`` (quebra).
        """
        doca = self.doca_da(operacao_id)
        if doca is not None:
            doca.liberar()
        equipamento = self.equipamento_da(operacao_id)
        if equipamento is not None:
            equipamento.liberar()
            if equipamento_em_manutencao:
                equipamento.alterar_manutencao(True)
        if not manter_vaga:
            vaga = self.vaga_da(operacao_id)
            if vaga is not None:
                vaga.liberar()

    # --- manutenção e interdição (supervisão) ----------------------------------------------
    def alterar_manutencao(self, tipo: TipoRecurso, id_: UUID, em_manutencao: bool) -> None:
        if tipo is TipoRecurso.VAGA:
            self.obter_vaga(id_).alterar_manutencao(em_manutencao)
        elif tipo is TipoRecurso.DOCA:
            self.obter_doca(id_).alterar_manutencao(em_manutencao)
        elif tipo is TipoRecurso.EQUIPAMENTO:
            self.obter_equipamento(id_).alterar_manutencao(em_manutencao)
        else:
            raise ErroDeValidacao("Manutenção só se aplica a vaga, doca ou equipamento.")

    def alterar_interdicao(
        self, area_id: UUID, interditada: bool, motivo: str | None = None
    ) -> Area:
        area = self.obter_area(area_id)
        com_area: list[Vaga | Doca] = [*self.vagas, *self.docas]
        if interditada and any(
            r.area.id == area.id and r.estado is EstadoRecurso.OCUPADO for r in com_area
        ):
            raise ErroDeDominio("Libere os recursos ocupados antes de interditar a área.")
        area.interditada = interditada
        area.motivo_interdicao = (motivo or "").strip() or None if interditada else None
        return area
