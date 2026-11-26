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
from app.application.casos_de_uso import Painel, Relatorio
from app.application.repositorios import OcorrenciaComOperacao, PaginaDeOcorrencias
from app.domain.fila import ItemFila
from app.domain.operacao import Operacao
from app.domain.recursos import Area, Recursos
from app.domain.tipos import (
    AcaoOperacao,
    CaracteristicaCarga,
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
    estado: EstadoRecurso
    operacao_id: UUID | None


class RecursosResposta(BaseModel):
    areas: list[AreaResposta]
    vagas: list[VagaStatus]
    docas: list[DocaStatus]
    equipamentos: list[EquipamentoStatus]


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


class RelatorioResposta(BaseModel):
    de: datetime
    ate: datetime
    finalizadas: int
    concluidas: int
    canceladas: int
    tempo_medio_operado_minutos: float | None
    espera_media_ate_inicio_minutos: float | None
    ocorrencias_por_tipo: dict[str, int]
    interrupcoes: int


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
