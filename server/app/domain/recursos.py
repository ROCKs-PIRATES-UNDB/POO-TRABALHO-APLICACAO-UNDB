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

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from uuid import UUID

from app.domain.contexto import Contexto
from app.domain.erros import ErroDeDominio, ErroDeValidacao, NaoEncontrado
from app.domain.tipos import CategoriaEquipamento, EstadoRecurso, TipoOperacao, TipoRecurso

# Travas de sanidade do RF10 (não são regra do cliente): um pedido cria no máximo 50 recursos e o
# terminal não passa de 200 de cada tipo ativos. Evitam o erro de digitação que criaria milhares.
MAXIMO_POR_PEDIDO = 50
MAXIMO_ATIVOS_POR_TIPO = 200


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
    categoria: CategoriaEquipamento | None = None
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
        categoria: CategoriaEquipamento | None = None,
        estado: EstadoRecurso = EstadoRecurso.DISPONIVEL,
        operacao_id: UUID | None = None,
    ) -> Equipamento:
        equipamento = cls(
            id=id,
            nome=nome,
            tipos_compativeis=tipos_compativeis,
            aceita_carga_fragil=aceita_carga_fragil,
            categoria=categoria,
        )
        equipamento._reconstituir_estado(estado, operacao_id)
        return equipamento


@dataclass(frozen=True)
class ContagemDeRecursos:
    """Quantos recursos ativos de um grupo há e em que situação estão.

    Cada recurso cai em UMA só situação, na ordem ocupado, em manutenção, interditado; por isso
    ``total = livres + ocupados + em_manutencao + interditados``:

    - ``ocupados``: em uso por uma operação;
    - ``em_manutencao``: fora de uso por manutenção (mesmo que a área esteja interditada);
    - ``interditados``: vaga ou doca desocupada e fora de manutenção, mas em área interditada, que
      não recebe alocação (equipamento não tem área: sempre 0);
    - ``livres``: os que o terminal pode alocar agora.
    """

    total: int
    livres: int
    ocupados: int
    em_manutencao: int
    interditados: int


@dataclass(frozen=True)
class Capacidade:
    """A capacidade do terminal (RF10): recursos ativos por grupo.

    Empilhadeiras e guindastes são as categorias do enunciado; ``outros_equipamentos`` guarda o
    equipamento sem categoria, para a soma dos três fechar com o total de equipamentos.
    """

    vagas: ContagemDeRecursos
    docas: ContagemDeRecursos
    empilhadeiras: ContagemDeRecursos
    guindastes: ContagemDeRecursos
    outros_equipamentos: ContagemDeRecursos


def _em_area_interditada(recurso: Vaga | Doca | Equipamento) -> bool:
    return isinstance(recurso, (Vaga, Doca)) and recurso.area.interditada


def _contar(itens: Sequence[Vaga | Doca | Equipamento]) -> ContagemDeRecursos:
    ocupados = sum(1 for r in itens if r.estado is EstadoRecurso.OCUPADO)
    manutencao = sum(1 for r in itens if r.estado is EstadoRecurso.EM_MANUTENCAO)
    interditados = sum(1 for r in itens if r.livre and _em_area_interditada(r))
    return ContagemDeRecursos(
        total=len(itens),
        livres=len(itens) - ocupados - manutencao - interditados,
        ocupados=ocupados,
        em_manutencao=manutencao,
        interditados=interditados,
    )


def normalizar_identificador(texto: str) -> str:
    """A mesma chave de unicidade do banco (``upper(btrim(...))``)."""
    return texto.strip().upper()


def _exigir_quantidade(quantidade: object) -> int:
    if (
        isinstance(quantidade, bool)
        or not isinstance(quantidade, int)
        or not 1 <= quantidade <= MAXIMO_POR_PEDIDO
    ):
        raise ErroDeValidacao(
            f"A quantidade deve ser um número inteiro de 1 a {MAXIMO_POR_PEDIDO}."
        )
    return quantidade


def _descricao(recurso: Vaga | Doca | Equipamento) -> str:
    if isinstance(recurso, Vaga):
        return f"A vaga {recurso.codigo}"
    if isinstance(recurso, Doca):
        return f"A doca {recurso.codigo}"
    return f"O equipamento {recurso.nome}"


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
    # Códigos (vaga, doca) e nomes (equipamento) de recursos JÁ DESATIVADOS, em forma normalizada.
    # Um recurso desativado sai das listas acima, mas o histórico ainda aponta para ele: o código
    # continua reservado e nenhum recurso novo o reutiliza.
    retirados: dict[TipoRecurso, frozenset[str]] = field(default_factory=dict)
    _desativados: list[Vaga | Doca | Equipamento] = field(
        default_factory=list, init=False, repr=False
    )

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

    # --- capacidade (RF10, administração) --------------------------------------------------
    @property
    def desativados(self) -> tuple[Vaga | Doca | Equipamento, ...]:
        """Os recursos desativados nesta unidade de trabalho (o repositório os grava como tais)."""
        return tuple(self._desativados)

    def capacidade(self) -> Capacidade:
        equipamentos = self.equipamentos
        por_categoria = {
            categoria: [e for e in equipamentos if e.categoria is categoria]
            for categoria in CategoriaEquipamento
        }
        sem_categoria = [e for e in equipamentos if e.categoria is None]
        return Capacidade(
            vagas=_contar(self.vagas),
            docas=_contar(self.docas),
            empilhadeiras=_contar(por_categoria[CategoriaEquipamento.EMPILHADEIRA]),
            guindastes=_contar(por_categoria[CategoriaEquipamento.GUINDASTE]),
            outros_equipamentos=_contar(sem_categoria),
        )

    def _proximos_nomes(
        self,
        tipo: TipoRecurso,
        ativos: Sequence[str],
        prefixo: str,
        separador: str,
        largura: int,
        quantidade: int,
    ) -> list[str]:
        """``quantidade`` nomes novos (``V-21``, ``Empilhadeira 4``…) depois do MAIOR número já
        usado por ativos ou desativados: um número nunca é reaproveitado, porque o histórico
        ainda aponta para o recurso que o tinha."""
        usados = {normalizar_identificador(n) for n in ativos} | self.retirados.get(
            tipo, frozenset()
        )
        padrao = re.compile(rf"^{re.escape(prefixo)}{re.escape(separador)}(\d+)$", re.IGNORECASE)
        ultimo = max((int(m.group(1)) for n in usados if (m := padrao.match(n))), default=0)
        nomes: list[str] = []
        while len(nomes) < quantidade:
            ultimo += 1
            nome = f"{prefixo}{separador}{ultimo:0{largura}d}"
            if normalizar_identificador(nome) not in usados:
                nomes.append(nome)
        return nomes

    @staticmethod
    def _exigir_espaco(rotulo: str, ativos: int, quantidade: int) -> None:
        if ativos + quantidade > MAXIMO_ATIVOS_POR_TIPO:
            raise ErroDeDominio(
                f"O terminal comporta até {MAXIMO_ATIVOS_POR_TIPO} {rotulo} ativas; "
                f"há {ativos} e o pedido acrescentaria {quantidade}."
            )

    def adicionar_vagas(self, area_id: UUID, quantidade: int, ctx: Contexto) -> list[Vaga]:
        quantidade = _exigir_quantidade(quantidade)
        area = self.obter_area(area_id)
        self._exigir_espaco("vagas", len(self.vagas), quantidade)
        codigos = self._proximos_nomes(
            TipoRecurso.VAGA, [v.codigo for v in self.vagas], "V", "-", 2, quantidade
        )
        novas = [Vaga(ctx.novo_id(), codigo, area) for codigo in codigos]
        self.vagas.extend(novas)
        return novas

    def adicionar_docas(
        self, area_id: UUID, quantidade: int, ctx: Contexto, tipo: TipoOperacao | None = None
    ) -> list[Doca]:
        quantidade = _exigir_quantidade(quantidade)
        if tipo is not None and not isinstance(tipo, TipoOperacao):
            raise ErroDeValidacao("Tipo de doca inválido.")
        area = self.obter_area(area_id)
        self._exigir_espaco("docas", len(self.docas), quantidade)
        codigos = self._proximos_nomes(
            TipoRecurso.DOCA, [d.codigo for d in self.docas], "D", "-", 2, quantidade
        )
        novas = [Doca(ctx.novo_id(), codigo, area, tipo=tipo) for codigo in codigos]
        self.docas.extend(novas)
        return novas

    def adicionar_equipamentos(
        self,
        categoria: CategoriaEquipamento,
        quantidade: int,
        ctx: Contexto,
        tipos_compativeis: frozenset[TipoOperacao] | None = None,
        aceita_carga_fragil: bool = False,
    ) -> list[Equipamento]:
        quantidade = _exigir_quantidade(quantidade)
        if not isinstance(categoria, CategoriaEquipamento):
            raise ErroDeValidacao("Categoria de equipamento inválida.")
        compativeis = frozenset(
            tipos_compativeis if tipos_compativeis is not None else set(TipoOperacao)
        )
        if not compativeis or not all(isinstance(t, TipoOperacao) for t in compativeis):
            raise ErroDeValidacao("O equipamento precisa atender carga, descarga ou ambas.")
        self._exigir_espaco("equipamentos", len(self.equipamentos), quantidade)
        rotulo = categoria.name.capitalize()
        nomes = self._proximos_nomes(
            TipoRecurso.EQUIPAMENTO, [e.nome for e in self.equipamentos], rotulo, " ", 1, quantidade
        )
        novos = [
            Equipamento(
                ctx.novo_id(),
                nome,
                tipos_compativeis=compativeis,
                aceita_carga_fragil=bool(aceita_carga_fragil),
                categoria=categoria,
            )
            for nome in nomes
        ]
        self.equipamentos.extend(novos)
        return novos

    def desativar(self, tipo: TipoRecurso, id_: UUID) -> Vaga | Doca | Equipamento:
        """Tira o recurso da operação do terminal SEM apagá-lo: ele deixa de ser alocado, mas as
        alocações, ocorrências e eventos que o citam continuam válidos.

        Só recurso LIVRE (ou DISPONÍVEL), fora de manutenção e, para vaga e doca, em área não
        interditada. Qualquer outro caso é recusado sem alterar nada.
        """
        recurso: Vaga | Doca | Equipamento
        if tipo is TipoRecurso.VAGA:
            recurso = self.obter_vaga(id_)
        elif tipo is TipoRecurso.DOCA:
            recurso = self.obter_doca(id_)
        elif tipo is TipoRecurso.EQUIPAMENTO:
            recurso = self.obter_equipamento(id_)
        else:
            raise ErroDeValidacao("Só vaga, doca ou equipamento podem ser desativados.")
        quem = _descricao(recurso)
        if recurso.estado is EstadoRecurso.OCUPADO:
            raise ErroDeDominio(
                f"{quem} está ocupado por uma operação: conclua ou interrompa a operação antes."
            )
        if recurso.estado is EstadoRecurso.EM_MANUTENCAO:
            raise ErroDeDominio(f"{quem} está em manutenção: encerre a manutenção antes.")
        if isinstance(recurso, (Vaga, Doca)) and recurso.area.interditada:
            raise ErroDeDominio(
                f"{quem} está na área {recurso.area.nome}, interditada: reabra a área antes."
            )
        chave = normalizar_identificador(
            recurso.nome if isinstance(recurso, Equipamento) else recurso.codigo
        )
        if tipo is TipoRecurso.VAGA:
            self.vagas.remove(recurso)  # type: ignore[arg-type]
        elif tipo is TipoRecurso.DOCA:
            self.docas.remove(recurso)  # type: ignore[arg-type]
        else:
            self.equipamentos.remove(recurso)  # type: ignore[arg-type]
        self.retirados[tipo] = self.retirados.get(tipo, frozenset()) | {chave}
        self._desativados.append(recurso)
        return recurso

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
