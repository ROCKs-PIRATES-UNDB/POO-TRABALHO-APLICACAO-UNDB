"""Esquemas HTTP da B7 e da B8: ocorrências, recursos, fila, painel e relatório.

Entradas recusam campo desconhecido e nenhuma traz ``responsavel_id`` (D5-R). Saídas são leitura:
números e listas calculados pelos casos de uso, sem meta nem semáforo inventado.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.v1.esquemas_operacao import (
    DocaResposta,
    EquipamentoResposta,
    OcorrenciaResposta,
    VagaResposta,
    ocorrencia_resposta,
)
from app.application.casos_de_uso import (
    FinalizadasNoPeriodo,
    Painel,
    Relatorio,
    ResultadoDaCapacidade,
)
from app.application.repositorios import (
    OcorrenciaComOperacao,
    OperacaoAnterior,
    PaginaDeOcorrencias,
    PaginaDeOperacoesAnteriores,
)
from app.domain.fila import ItemFila
from app.domain.operacao import Operacao
from app.domain.recursos import (
    MAXIMO_ATIVOS_POR_TIPO,
    MAXIMO_POR_PEDIDO,
    Area,
    Capacidade,
    ContagemDeRecursos,
    Recursos,
)
from app.domain.tipos import (
    AcaoOperacao,
    CaracteristicaCarga,
    CategoriaEquipamento,
    EstadoCaminhao,
    EstadoOcorrencia,
    EstadoRecurso,
    ImpactoOcorrencia,
    SeveridadeOcorrencia,
    TipoOcorrencia,
    TipoOperacao,
    TipoRecurso,
)


class _Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- entradas ---------------------------------------------------------------------------------
class OcorrenciaEntrada(_Entrada):
    tipo: TipoOcorrencia
    descricao: str = Field(min_length=1, max_length=500)
    severidade: SeveridadeOcorrencia = SeveridadeOcorrencia.MEDIA
    impacto: ImpactoOcorrencia = ImpactoOcorrencia.OPERACAO
    # Recurso afetado: os dois juntos ou nenhum.
    recurso_tipo: TipoRecurso | None = None
    recurso_id: UUID | None = None

    @field_validator("descricao")
    @classmethod
    def _descricao_nao_pode_ser_so_espacos(cls, valor: str) -> str:
        if not valor.strip():
            raise ValueError("Informe a descrição da ocorrência.")
        return valor


class ManutencaoEntrada(_Entrada):
    em_manutencao: bool


class InterdicaoEntrada(_Entrada):
    interditada: bool
    motivo: str | None = Field(default=None, max_length=300)


class _AcrescimoDeCapacidade(_Entrada):
    quantidade: int = Field(ge=1, le=MAXIMO_POR_PEDIDO, description="Quantos recursos criar")


class VagasEntrada(_AcrescimoDeCapacidade):
    area_id: UUID


class DocasEntrada(_AcrescimoDeCapacidade):
    area_id: UUID
    # Ausente = a doca aceita carga e descarga.
    tipo: TipoOperacao | None = None


class EquipamentosEntrada(_AcrescimoDeCapacidade):
    categoria: CategoriaEquipamento
    # Ausente ou vazio = carga e descarga.
    tipos_compativeis: list[TipoOperacao] | None = None
    aceita_carga_fragil: bool = False


# --- saídas -----------------------------------------------------------------------------------
class OperacaoResumo(BaseModel):
    id: UUID
    placa: str
    transportadora: str
    motorista: str
    tipo: TipoOperacao
    caracteristicas: list[CaracteristicaCarga]
    estado: EstadoCaminhao
    chegada_em: datetime
    ocorrencias_abertas: int
    acoes_permitidas: list[AcaoOperacao]


class OperacaoAnteriorResposta(BaseModel):
    """Uma operação já liberada da placa. ``estado`` é sempre ``FINALIZADO``; o resultado é
    ``cancelada`` (concluída quando falso)."""

    id: UUID
    placa: str
    transportadora: str
    tipo: TipoOperacao
    estado: EstadoCaminhao = Field(description="Sempre FINALIZADO nesta consulta.")
    chegada_em: datetime
    iniciada_em: datetime | None = Field(
        description="Primeiro início; nulo se a operação nunca iniciou (cancelada antes)."
    )
    liberada_em: datetime | None = Field(description="Instante da liberação (fim da operação).")
    cancelada: bool
    motivo_cancelamento: str | None
    espera_minutos: float | None = Field(
        description="Da chegada ao PRIMEIRO início; nulo se nunca iniciou. Não inclui esperas "
        "posteriores a interrupções."
    )


class OperacoesAnterioresResposta(BaseModel):
    """``itens`` é a página (mais recentes primeiro); ``total`` vale para toda a placa."""

    itens: list[OperacaoAnteriorResposta]
    total: int
    limite: int
    deslocamento: int


class OperacaoDaOcorrencia(BaseModel):
    """A operação a que a ocorrência pertence (``estado`` pode ser ``FINALIZADO``)."""

    id: UUID
    placa: str
    transportadora: str
    tipo: TipoOperacao
    estado: EstadoCaminhao
    cancelada: bool


class OcorrenciaGlobalResposta(BaseModel):
    ocorrencia: OcorrenciaResposta
    operacao: OperacaoDaOcorrencia


class OcorrenciasResposta(BaseModel):
    """``itens`` é a página; ``total`` respeita todos os filtros; ``abertas`` e ``resolvidas``
    respeitam todos menos o ``estado`` (contadores das abas)."""

    itens: list[OcorrenciaGlobalResposta]
    total: int
    abertas: int
    resolvidas: int
    limite: int
    deslocamento: int


class AreaResposta(BaseModel):
    id: UUID
    nome: str
    refrigerada: bool
    autorizada_carga_perigosa: bool
    interditada: bool
    motivo_interdicao: str | None


class VagaStatus(VagaResposta):
    estado: EstadoRecurso
    operacao_id: UUID | None


class DocaStatus(DocaResposta):
    tipo: TipoOperacao | None
    estado: EstadoRecurso
    operacao_id: UUID | None


class EquipamentoStatus(EquipamentoResposta):
    aceita_carga_fragil: bool
    # Ausente (null) = equipamento cadastrado sem categoria.
    categoria: CategoriaEquipamento | None
    estado: EstadoRecurso
    operacao_id: UUID | None


class RecursosResposta(BaseModel):
    areas: list[AreaResposta]
    vagas: list[VagaStatus]
    docas: list[DocaStatus]
    equipamentos: list[EquipamentoStatus]


class ContagemResposta(BaseModel):
    """Recursos ATIVOS de um grupo, cada um em uma só situação:
    ``total = livres + ocupados + em_manutencao + interditados``.

    ``livres`` são os que o terminal pode alocar agora. ``interditados`` são vagas e docas
    desocupadas e fora de manutenção, mas em área interditada (não recebem alocação); equipamento
    não tem área, então é sempre 0.
    """

    total: int
    livres: int
    ocupados: int
    em_manutencao: int
    interditados: int


class LimitesDeCapacidade(BaseModel):
    maximo_por_pedido: int
    maximo_ativos_por_tipo: int


class CapacidadeResposta(BaseModel):
    vagas: ContagemResposta
    docas: ContagemResposta
    empilhadeiras: ContagemResposta
    guindastes: ContagemResposta
    outros_equipamentos: ContagemResposta
    limites: LimitesDeCapacidade


class AlteracaoDeCapacidadeResposta(BaseModel):
    """O que a alteração criou ou desativou (códigos/nomes) e a capacidade depois dela."""

    afetados: list[str]
    capacidade: CapacidadeResposta


class FatorResposta(BaseModel):
    origem: str
    pontos: float


class ItemDaFila(BaseModel):
    posicao: int
    operacao: OperacaoResumo
    espera_minutos: float
    pontuacao: float
    fatores: list[FatorResposta]


class ResumoRecursosResposta(BaseModel):
    total: int
    por_estado: dict[str, int]


class PainelResposta(BaseModel):
    gerado_em: datetime
    operacoes_ativas: int
    operacoes_por_estado: dict[str, int]
    fila_tamanho: int
    maior_espera_na_fila_minutos: float
    vagas: ResumoRecursosResposta
    docas: ResumoRecursosResposta
    equipamentos: ResumoRecursosResposta
    areas_interditadas: int
    ocorrencias_abertas: int
    ocorrencias_abertas_por_tipo: dict[str, int]


class EsperaOperacaoResposta(BaseModel):
    """Uma operação do ranking de espera (não um caminhão: a placa pode se repetir)."""

    operacao_id: UUID
    placa: str
    transportadora: str
    chegada_em: datetime
    espera_minutos: float = Field(description="Da chegada ao PRIMEIRO início da operação.")


class UsoEquipamentoResposta(BaseModel):
    equipamento_id: UUID
    nome: str
    tempo_de_uso_minutos: float = Field(
        description="Tempo de alocação que se sobrepõe ao período (a aberta conta até agora)."
    )
    operacoes_atendidas: int = Field(description="Operações distintas (interrupção/retomada = 1).")


class CargaPorCaracteristicaResposta(BaseModel):
    caracteristica: CaracteristicaCarga
    operacoes: int = Field(description="Operações do período cuja carga tem esta característica.")


class ProdutividadePorTipoResposta(BaseModel):
    tipo: TipoOperacao
    operacoes: int = Field(
        description=(
            "Operações consideradas no cálculo deste tipo: liberadas no período, não canceladas, "
            "iniciadas e com tempo operado maior que zero."
        )
    )
    tempo_operado_minutos: float = Field(
        description=(
            "Soma, em minutos, do tempo efetivamente operado dessas MESMAS operações (as paradas "
            "por interrupção não contam). Sem arredondamento: quem exibe formata."
        )
    )
    operacoes_por_hora: float | None = Field(
        description=(
            "`operacoes` ÷ horas operadas (op/h), sem arredondamento. Nulo quando não há "
            "operação elegível do tipo. Não é operações por hora de relógio nem capacidade do "
            "terminal."
        )
    )


class CaminhaoQueMaisEsperouResposta(BaseModel):
    """Uma linha do ranking por caminhão: UMA placa, com as esperas das operações somadas."""

    placa: str = Field(description="Placa na forma canônica.")
    espera_total_minutos: float = Field(
        description="Soma das esperas (chegada até o primeiro início) das operações do período."
    )
    operacoes: int = Field(description="Operações da placa consideradas na soma.")
    maior_espera_minutos: float = Field(description="Maior espera individual entre elas.")


class ChegadasPorHoraResposta(BaseModel):
    hora: int = Field(ge=0, le=23, description="Hora do dia (0-23) no fuso do terminal.")
    chegadas: int = Field(description="Chegadas nessa hora, somadas em todos os dias do período.")


class FinalizadasNoPeriodoResposta(BaseModel):
    """Só a contagem de operações liberadas no período, sem os demais indicadores do relatório."""

    de: datetime
    ate: datetime
    finalizadas: int = Field(
        description=(
            "Operações liberadas (concluídas ou canceladas) com a liberação em [de, ate). É o "
            "mesmo valor de `finalizadas` em `GET /reports/summary` para o mesmo período."
        )
    )


class RelatorioResposta(BaseModel):
    de: datetime
    ate: datetime
    finalizadas: int
    concluidas: int
    canceladas: int
    caminhoes_atendidos: int = Field(
        description=(
            "Placas distintas com ao menos uma operação concluída normalmente (não cancelada) "
            "liberada no período. Não é o total de operações (`finalizadas`): a mesma placa conta "
            "uma vez e canceladas, inclusive após o início, não entram."
        )
    )
    tempo_medio_operado_minutos: float | None
    espera_media_ate_inicio_minutos: float | None
    ocorrencias_por_tipo: dict[str, int] = Field(
        description=(
            "Ocorrências criadas no período (`criada_em` em [de, ate)), por tipo, de qualquer "
            "operação (ativa, finalizada ou cancelada) e em qualquer estado da ocorrência. Não "
            "depende da liberação da operação. Só os tipos com ocorrência aparecem."
        )
    )
    interrupcoes: int
    maiores_esperas: list[EsperaOperacaoResposta] = Field(
        description=(
            "As 10 operações liberadas no período com maior espera até o primeiro início "
            "(mesma regra de inclusão das médias); maior espera primeiro, empate pela chegada "
            "mais antiga. Não inclui esperas posteriores a uma interrupção."
        )
    )
    uso_de_equipamentos: list[UsoEquipamentoResposta] = Field(
        description=(
            "Todos os equipamentos, do maior para o menor tempo de uso no período. Critério "
            "próprio: sobreposição das alocações com [de, ate), independente da liberação."
        )
    )
    cargas_por_caracteristica: list[CargaPorCaracteristicaResposta] = Field(
        description=(
            "Operações liberadas no período (as mesmas de `finalizadas`) por característica da "
            "carga. As características se combinam, então uma operação pode contar em mais de "
            "uma e a soma pode passar de `finalizadas`, que é o total de operações. As cinco "
            "aparecem sempre, mesmo com zero; mais operações primeiro, empate pela ordem do enum."
        )
    )
    chegadas_por_hora: list[ChegadasPorHoraResposta] = Field(
        description=(
            "Demanda de chegada: chegadas (`chegada_em` em [de, ate)) por hora do dia, de qualquer "
            "operação e estado, somadas entre os dias do período. Sempre as 24 horas (0 a 23, em "
            "ordem), com zero onde não houve chegada. Início, término e liberação não entram."
        )
    )
    horas_de_pico: list[int] = Field(
        description=(
            "Horas (0-23) com o maior número de chegadas; todas as empatadas. Vazio se não "
            "houve chegada no período."
        )
    )
    fuso_horario: str = Field(
        description="Fuso IANA em que `chegadas_por_hora` foi agrupado (o do terminal)."
    )
    caminhoes_que_mais_esperaram: list[CaminhaoQueMaisEsperouResposta] = Field(
        description=(
            "Ranking por placa (as 10 de maior espera total). Considera as operações que "
            "chegaram no período (`chegada_em` em [de, ate)), em qualquer estado; a espera de cada "
            "uma vai da chegada ao primeiro início (cancelada antes de iniciar: até o "
            "cancelamento; ainda sem iniciar: até agora). Empate no total: pela placa. Distinto "
            "de `maiores_esperas`, que é por operação."
        )
    )
    operacoes_sem_espera_medida: int = Field(
        description=(
            "Operações que chegaram no período mas ficaram fora do ranking por não ser possível "
            "medir a espera (ex.: cancelamento sem evento no histórico; dado incoerente)."
        )
    )
    operacoes_sem_placa_valida: int = Field(
        description=(
            "Operações que chegaram no período, com espera mensurável, mas fora do ranking por "
            "placa ausente ou inválida (não podem ser atribuídas a um caminhão). Não se soma a "
            "`operacoes_sem_espera_medida`: as duas contagens são exclusivas."
        )
    )
    produtividade_por_tipo: list[ProdutividadePorTipoResposta] = Field(
        description=(
            "Produtividade de carga e de descarga (sempre os dois itens, nesta ordem). Usa as "
            "operações liberadas em [de, ate) que não foram canceladas (mesmo após iniciar), "
            "iniciaram e têm tempo operado maior que zero; `operacoes` e `tempo_operado_minutos` "
            "vêm da mesma população. Independente de `tempo_medio_operado_minutos`."
        )
    )


# --- domínio -> saída -------------------------------------------------------------------------
def operacao_resumo(o: Operacao) -> OperacaoResumo:
    return OperacaoResumo(
        id=o.id,
        placa=o.caminhao.placa,
        transportadora=o.transportadora.nome,
        motorista=o.motorista.nome,
        tipo=o.tipo,
        caracteristicas=sorted(o.carga.caracteristicas, key=lambda c: c.value),
        estado=o.estado,
        chegada_em=o.chegada_em,
        ocorrencias_abertas=sum(1 for x in o.ocorrencias if x.estado is EstadoOcorrencia.ABERTA),
        acoes_permitidas=list(o.acoes_permitidas),
    )


def _area(a: Area) -> AreaResposta:
    return AreaResposta(
        id=a.id,
        nome=a.nome,
        refrigerada=a.refrigerada,
        autorizada_carga_perigosa=a.autorizada_carga_perigosa,
        interditada=a.interditada,
        motivo_interdicao=a.motivo_interdicao,
    )


def area_resposta(a: Area) -> AreaResposta:
    return _area(a)


def recursos_resposta(r: Recursos) -> RecursosResposta:
    return RecursosResposta(
        areas=[_area(a) for a in r.areas],
        vagas=[
            VagaStatus(
                id=v.id,
                codigo=v.codigo,
                area_id=v.area.id,
                area_nome=v.area.nome,
                area_refrigerada=v.area.refrigerada,
                estado=v.estado,
                operacao_id=v.operacao_id,
            )
            for v in r.vagas
        ],
        docas=[
            DocaStatus(
                id=d.id,
                codigo=d.codigo,
                area_id=d.area.id,
                area_nome=d.area.nome,
                tipo=d.tipo,
                estado=d.estado,
                operacao_id=d.operacao_id,
            )
            for d in r.docas
        ],
        equipamentos=[
            EquipamentoStatus(
                id=e.id,
                nome=e.nome,
                aceita_carga_fragil=e.aceita_carga_fragil,
                categoria=e.categoria,
                estado=e.estado,
                operacao_id=e.operacao_id,
            )
            for e in r.equipamentos
        ],
    )


def item_da_fila(item: ItemFila) -> ItemDaFila:
    return ItemDaFila(
        posicao=item.posicao,
        operacao=operacao_resumo(item.operacao),
        espera_minutos=round(item.espera_minutos, 1),
        pontuacao=round(item.pontuacao, 1),
        fatores=[FatorResposta(origem=f.origem, pontos=round(f.pontos, 1)) for f in item.fatores],
    )


def painel_resposta(p: Painel) -> PainelResposta:
    return PainelResposta.model_validate(p, from_attributes=True)


def relatorio_resposta(r: Relatorio) -> RelatorioResposta:
    return RelatorioResposta.model_validate(r, from_attributes=True)


def finalizadas_no_periodo_resposta(r: FinalizadasNoPeriodo) -> FinalizadasNoPeriodoResposta:
    return FinalizadasNoPeriodoResposta.model_validate(r, from_attributes=True)


def operacoes_anteriores_resposta(
    pagina: PaginaDeOperacoesAnteriores, *, limite: int, deslocamento: int
) -> OperacoesAnterioresResposta:
    def espera(o: OperacaoAnterior) -> float | None:
        if o.iniciada_em is None:
            return None
        return round((o.iniciada_em - o.chegada_em).total_seconds() / 60, 1)

    return OperacoesAnterioresResposta(
        itens=[
            OperacaoAnteriorResposta(
                id=o.operacao_id,
                placa=o.placa,
                transportadora=o.transportadora,
                tipo=o.tipo,
                estado=EstadoCaminhao.FINALIZADO,
                chegada_em=o.chegada_em,
                iniciada_em=o.iniciada_em,
                liberada_em=o.liberada_em,
                cancelada=o.cancelada,
                motivo_cancelamento=o.motivo_cancelamento,
                espera_minutos=espera(o),
            )
            for o in pagina.itens
        ],
        total=pagina.total,
        limite=limite,
        deslocamento=deslocamento,
    )


def ocorrencias_resposta(
    pagina: PaginaDeOcorrencias, *, limite: int, deslocamento: int
) -> OcorrenciasResposta:
    def item(i: OcorrenciaComOperacao) -> OcorrenciaGlobalResposta:
        return OcorrenciaGlobalResposta(
            ocorrencia=ocorrencia_resposta(i.ocorrencia),
            operacao=OperacaoDaOcorrencia(
                id=i.operacao_id,
                placa=i.placa,
                transportadora=i.transportadora,
                tipo=i.tipo_operacao,
                estado=i.estado_operacao,
                cancelada=i.operacao_cancelada,
            ),
        )

    return OcorrenciasResposta(
        itens=[item(i) for i in pagina.itens],
        total=pagina.total,
        abertas=pagina.abertas,
        resolvidas=pagina.resolvidas,
        limite=limite,
        deslocamento=deslocamento,
    )


def _contagem(c: ContagemDeRecursos) -> ContagemResposta:
    return ContagemResposta(
        total=c.total,
        livres=c.livres,
        ocupados=c.ocupados,
        em_manutencao=c.em_manutencao,
        interditados=c.interditados,
    )


def capacidade_resposta(c: Capacidade) -> CapacidadeResposta:
    return CapacidadeResposta(
        vagas=_contagem(c.vagas),
        docas=_contagem(c.docas),
        empilhadeiras=_contagem(c.empilhadeiras),
        guindastes=_contagem(c.guindastes),
        outros_equipamentos=_contagem(c.outros_equipamentos),
        limites=LimitesDeCapacidade(
            maximo_por_pedido=MAXIMO_POR_PEDIDO, maximo_ativos_por_tipo=MAXIMO_ATIVOS_POR_TIPO
        ),
    )


def alteracao_de_capacidade_resposta(r: ResultadoDaCapacidade) -> AlteracaoDeCapacidadeResposta:
    return AlteracaoDeCapacidadeResposta(
        afetados=list(r.afetados), capacidade=capacidade_resposta(r.capacidade)
    )
