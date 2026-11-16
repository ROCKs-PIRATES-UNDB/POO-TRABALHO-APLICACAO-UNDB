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
    """Área do pátio. ``interditada`` e o motivo só mudam por ``alterar_interdicao``."""

    id: UUID
    nome: str
    refrigerada: bool = False
    autorizada_carga_perigosa: bool = False
    _interditada: bool = field(default=False, init=False)
    _motivo_interdicao: str | None = field(default=None, init=False)

    @classmethod
    def reconstituir(
        cls,
        *,
        id: UUID,  # noqa: A002
        nome: str,
        refrigerada: bool = False,
        autorizada_carga_perigosa: bool = False,
        interditada: bool = False,
        motivo_interdicao: str | None = None,
    ) -> Area:
        """Reconstrói uma área já existente (dados lidos do banco), sem passar pela regra de
        interdição, mas recusando o que não faz sentido (motivo sem interdição)."""
        if motivo_interdicao is not None and not interditada:
            raise ErroDeValidacao("Área não interditada não pode ter motivo de interdição.")
        area = cls(
            id=id,
            nome=nome,
            refrigerada=refrigerada,
            autorizada_carga_perigosa=autorizada_carga_perigosa,
        )
        area._interditada = interditada
        area._motivo_interdicao = motivo_interdicao
        return area

    @property
    def interditada(self) -> bool:
        return self._interditada

    @property
    def motivo_interdicao(self) -> str | None:
        return self._motivo_interdicao

    def alterar_interdicao(
        self, interditada: bool, motivo: str | None = None, *, ha_recurso_ocupado: bool = False
    ) -> None:
        """Interdita ou reabre a área. A área não conhece suas vagas e docas: quem pergunta (o
        ``Recursos``) informa se há recurso ocupado nela, e interditar assim é recusado."""
        if interditada and ha_recurso_ocupado:
            raise ErroDeDominio("Libere os recursos ocupados antes de interditar a área.")
        self._interditada = interditada
        self._motivo_interdicao = (motivo or "").strip() or None if interditada else None


class _Ocupavel:
    """Comportamento comum de vaga, doca e equipamento (ocupar, liberar, manutenção).

    O estado e a operação ocupante só mudam pelos métodos abaixo (``estado`` e ``operacao_id``
    são somente leitura); dados vindos do banco entram por ``reconstituir``.
    """

    _estado: EstadoRecurso
    _operacao_id: UUID | None
    ESTADO_LIVRE: EstadoRecurso = EstadoRecurso.LIVRE

    @property
    def estado(self) -> EstadoRecurso:
        return self._estado

    @property
    def operacao_id(self) -> UUID | None:
        return self._operacao_id

    @property
    def livre(self) -> bool:
        return self._estado is self.ESTADO_LIVRE

    def _reconstituir_estado(self, estado: EstadoRecurso, operacao_id: UUID | None) -> None:
        """Aplica o estado lido do banco, recusando combinações impossíveis: ocupado exige a
        operação ocupante, e só o ocupado tem operação."""
        if estado not in (self.ESTADO_LIVRE, EstadoRecurso.OCUPADO, EstadoRecurso.EM_MANUTENCAO):
            raise ErroDeValidacao(f"Estado {estado.value} não existe para este tipo de recurso.")
        if estado is EstadoRecurso.OCUPADO and operacao_id is None:
            raise ErroDeValidacao("Recurso ocupado precisa da operação que o ocupa.")
        if estado is not EstadoRecurso.OCUPADO and operacao_id is not None:
            raise ErroDeValidacao("Só um recurso ocupado pode ter operação.")
        self._estado = estado
        self._operacao_id = operacao_id

    def ocupar(self, operacao_id: UUID) -> None:
        if not self.livre:
            raise ErroDeDominio("Recurso indisponível.")
        self._estado = EstadoRecurso.OCUPADO
        self._operacao_id = operacao_id

    def liberar(self) -> None:
        """Devolve o recurso ao estado livre. Só age se estiver ocupado."""
        if self._estado is EstadoRecurso.OCUPADO:
            self._estado = self.ESTADO_LIVRE
            self._operacao_id = None

    def alterar_manutencao(self, em_manutencao: bool) -> None:
        if self._estado is EstadoRecurso.OCUPADO:
            raise ErroDeDominio("Não é possível alterar manutenção de recurso ocupado.")
        self._estado = EstadoRecurso.EM_MANUTENCAO if em_manutencao else self.ESTADO_LIVRE


@dataclass
class Vaga(_Ocupavel):
    id: UUID
    codigo: str
    area: Area
    _estado: EstadoRecurso = field(default=EstadoRecurso.LIVRE, init=False)
    _operacao_id: UUID | None = field(default=None, init=False)

    @classmethod
    def reconstituir(
        cls,
        *,
        id: UUID,  # noqa: A002
        codigo: str,
        area: Area,
        estado: EstadoRecurso = EstadoRecurso.LIVRE,
        operacao_id: UUID | None = None,
    ) -> Vaga:
        vaga = cls(id=id, codigo=codigo, area=area)
        vaga._reconstituir_estado(estado, operacao_id)
        return vaga


@dataclass
class Doca(_Ocupavel):
    id: UUID
    codigo: str
    area: Area
    tipo: TipoOperacao | None = None  # None = aceita carga e descarga
    _estado: EstadoRecurso = field(default=EstadoRecurso.LIVRE, init=False)
    _operacao_id: UUID | None = field(default=None, init=False)

    @classmethod
    def reconstituir(
        cls,
        *,
        id: UUID,  # noqa: A002
        codigo: str,
        area: Area,
        tipo: TipoOperacao | None = None,
        estado: EstadoRecurso = EstadoRecurso.LIVRE,
        operacao_id: UUID | None = None,
    ) -> Doca:
        doca = cls(id=id, codigo=codigo, area=area, tipo=tipo)
        doca._reconstituir_estado(estado, operacao_id)
        return doca


@dataclass
class Equipamento(_Ocupavel):
    id: UUID
    nome: str
    tipos_compativeis: frozenset[TipoOperacao] = frozenset(
        {TipoOperacao.CARGA, TipoOperacao.DESCARGA}
    )
    aceita_carga_fragil: bool = False
    _estado: EstadoRecurso = field(default=EstadoRecurso.DISPONIVEL, init=False)
    _operacao_id: UUID | None = field(default=None, init=False)

    ESTADO_LIVRE = EstadoRecurso.DISPONIVEL

    def __post_init__(self) -> None:
        self.tipos_compativeis = frozenset(self.tipos_compativeis)

    @classmethod
    def reconstituir(
        cls,
        *,
        id: UUID,  # noqa: A002
        nome: str,
        tipos_compativeis: frozenset[TipoOperacao] = frozenset(
            {TipoOperacao.CARGA, TipoOperacao.DESCARGA}
        ),
        aceita_carga_fragil: bool = False,
        estado: EstadoRecurso = EstadoRecurso.DISPONIVEL,
        operacao_id: UUID | None = None,
    ) -> Equipamento:
        equipamento = cls(
            id=id,
            nome=nome,
            tipos_compativeis=tipos_compativeis,
            aceita_carga_fragil=aceita_carga_fragil,
        )
        equipamento._reconstituir_estado(estado, operacao_id)
        return equipamento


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
        ocupado = any(r.area.id == area.id and r.estado is EstadoRecurso.OCUPADO for r in com_area)
        area.alterar_interdicao(interditada, motivo, ha_recurso_ocupado=ocupado)
        return area
