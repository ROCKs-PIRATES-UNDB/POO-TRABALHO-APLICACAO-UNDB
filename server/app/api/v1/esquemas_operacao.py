"""Esquemas HTTP da B5 (entrada e saída). São da API: não são o domínio nem o ORM.

Entradas recusam campo desconhecido (``extra="forbid"``): um nome digitado errado vira 422 em vez
de ser ignorado em silêncio. Valores de enumeração são os do domínio (``"frágil"``, ``"carga"``,
``"NO_PATIO"``, ``"yard-entry"``...), os mesmos que o Front já consome.

Nenhuma entrada traz ``responsavel_id`` (D5-R): o responsável é a pessoa autenticada, deduzida do
token. Quem o enviar recebe 422 (``extra="forbid"``), o que também recusa tentativa de forjá-lo.

``documentacao_regular`` e ``exige_inspecao`` são obrigatórios: nenhum dos dois tem padrão, para
que a etapa inicial nunca dependa de um valor que ninguém informou.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.application.casos_de_uso import (
    OpcaoDeVaga,
    ResultadoDaChegada,
    ResultadoDoInicio,
    VisaoDaOperacao,
)
from app.domain.alocacao import SelecaoDeRecursos
from app.domain.recursos import Doca, Equipamento, Vaga
from app.domain.registros import EventoHistorico, Inspecao, Ocorrencia
from app.domain.tipos import (
    AcaoOperacao,
    CaracteristicaCarga,
    EstadoCaminhao,
    EstadoOcorrencia,
    ImpactoOcorrencia,
    SeveridadeOcorrencia,
    TipoEvento,
    TipoOcorrencia,
    TipoOperacao,
    TipoRecurso,
)


class _Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- entradas ---------------------------------------------------------------------------------
class MotoristaEntrada(_Entrada):
    nome: str = Field(min_length=1)
    documento: str = Field(min_length=1)


class ChegadaEntrada(_Entrada):
    placa: str = Field(min_length=1)
    # D3-T: a transportadora DESTA viagem. Reaproveita a de mesmo nome (sem distinguir maiúsculas
    # nem espaços repetidos) ou cria uma. Se o caminhão ainda não existe, vira também a do cadastro.
    transportadora: str = Field(min_length=1)
    motorista: MotoristaEntrada
    descricao_carga: str = Field(min_length=1)
    caracteristicas: list[CaracteristicaCarga] = Field(min_length=1)
    tipo: TipoOperacao
    documentacao_regular: bool
    exige_inspecao: bool


class DocumentacaoEntrada(_Entrada):
    regular: bool
    # D2: fica no histórico da verificação (por que está irregular, o que foi conferido...).
    observacao: str | None = Field(default=None, max_length=500)


class InspecaoEntrada(_Entrada):
    resultado: str = Field(min_length=1)
    aprovado: bool


class EntradaNoPatioEntrada(_Entrada):
    vaga_id: UUID


class InterrupcaoEntrada(_Entrada):
    descricao: str = Field(min_length=1, max_length=500)
    # Equipamento quebrado: o equipamento alocado vai para manutenção e vira o recurso afetado.
    equipamento_quebrado: bool = False
    severidade: SeveridadeOcorrencia | None = None
    impacto: ImpactoOcorrencia | None = None

    @field_validator("descricao")
    @classmethod
    def _descricao_nao_pode_ser_so_espacos(cls, valor: str) -> str:
        if not valor.strip():
            raise ValueError("Informe a descrição da interrupção.")
        return valor


class CancelamentoEntrada(_Entrada):
    motivo: str = Field(min_length=1, max_length=500)

    @field_validator("motivo")
    @classmethod
    def _motivo_nao_pode_ser_so_espacos(cls, valor: str) -> str:
        if not valor.strip():
            raise ValueError("Informe o motivo do cancelamento.")
        return valor


# --- saídas -----------------------------------------------------------------------------------
class TransportadoraResposta(BaseModel):
    id: UUID
    nome: str


class CaminhaoResposta(BaseModel):
    id: UUID
    placa: str
    transportadora: TransportadoraResposta


class MotoristaResposta(BaseModel):
    id: UUID
    nome: str
    documento: str


class BuscaDeMotoristaResposta(BaseModel):
    """Resultado de ``GET /drivers/lookup``. Não achar o motorista não é erro: ``motorista`` vem
    ``null`` (HTTP 200) e o nome segue livre para quem registra a chegada."""

    motorista: MotoristaResposta | None


class TransportadoraSugeridaResposta(BaseModel):
    """Uma transportadora do histórico do motorista. ``ocorrencias`` são só as operações não
    canceladas dele com ela (a base do ranking)."""

    id: UUID
    nome: str
    ocorrencias: int


class TransportadorasDoMotoristaResposta(BaseModel):
    """Resultado de ``GET /drivers/{id}/carriers``: até 5 sugestões, da mais frequente para a
    menos. Lista vazia (HTTP 200) quando não há histórico válido ou o motorista não existe."""

    transportadoras: list[TransportadoraSugeridaResposta]


class DescricoesDeCargaResposta(BaseModel):
    """Resultado de ``GET /operations/cargo-descriptions``: até 50 descrições já usadas, da mais
    frequente para a menos (grafia original mais recente). Lista vazia (HTTP 200) sem histórico."""

    descricoes: list[str]


class OpcaoDeVagaResposta(BaseModel):
    """Uma vaga para a operação consultada. ``disponivel`` vale para a CARGA desta operação, agora
    (não é só "fisicamente livre"); ``motivo`` é o primeiro motivo do domínio, ``null`` quando
    disponível."""

    vaga_id: UUID
    codigo: str
    area: str
    disponivel: bool
    motivo: str | None


class OpcoesDeEntradaResposta(BaseModel):
    """Resultado de ``GET /operations/{id}/yard-entry-options``. Retrato sem trava: a autoridade
    final é ``POST .../yard-entry``, que pode recusar (409) se algo mudou depois."""

    vagas: list[OpcaoDeVagaResposta]


def opcoes_de_entrada_resposta(opcoes: list[OpcaoDeVaga]) -> OpcoesDeEntradaResposta:
    return OpcoesDeEntradaResposta(
        vagas=[
            OpcaoDeVagaResposta(
                vaga_id=o.vaga_id,
                codigo=o.codigo,
                area=o.area,
                disponivel=o.disponivel,
                motivo=o.motivo,
            )
            for o in opcoes
        ]
    )


class CargaResposta(BaseModel):
    descricao: str
    caracteristicas: list[CaracteristicaCarga]


class VagaResposta(BaseModel):
    id: UUID
    codigo: str
    area_id: UUID
    area_nome: str
    area_refrigerada: bool


class DocaResposta(BaseModel):
    id: UUID
    codigo: str
    area_id: UUID
    area_nome: str


class EquipamentoResposta(BaseModel):
    id: UUID
    nome: str


class EventoResposta(BaseModel):
    id: UUID
    tipo: TipoEvento
    descricao: str
    ocorrido_em: datetime
    responsavel_id: UUID | None
    estado_anterior: EstadoCaminhao | None
    estado_novo: EstadoCaminhao | None


class InspecaoResposta(BaseModel):
    id: UUID
    resultado: str
    aprovado: bool
    realizada_em: datetime
    responsavel_id: UUID | None


class OcorrenciaResposta(BaseModel):
    id: UUID
    tipo: TipoOcorrencia
    descricao: str
    criada_em: datetime
    responsavel_id: UUID | None
    severidade: SeveridadeOcorrencia
    impacto: ImpactoOcorrencia
    estado: EstadoOcorrencia
    recurso_tipo: TipoRecurso | None
    recurso_id: UUID | None
    resolvida_em: datetime | None
    resolvida_por: UUID | None


class OperacaoResposta(BaseModel):
    id: UUID
    caminhao: CaminhaoResposta
    # D3-T: a transportadora desta viagem (pode diferir da do cadastro do caminhão).
    transportadora: TransportadoraResposta
    motorista: MotoristaResposta
    carga: CargaResposta
    tipo: TipoOperacao
    chegada_em: datetime
    estado: EstadoCaminhao
    documentacao_regular: bool
    exige_inspecao: bool
    responsavel_id: UUID | None
    iniciada_em: datetime | None
    finalizada_em: datetime | None
    cancelada: bool
    motivo_cancelamento: str | None
    vaga: VagaResposta | None
    # A ocupação vem só da alocação vigente: depois de finalizar, cancelar ou liberar, os três
    # voltam a ``null`` (nada fica preso a uma operação que não executa mais).
    doca: DocaResposta | None
    equipamento: EquipamentoResposta | None
    acoes_permitidas: list[AcaoOperacao]
    historico: list[EventoResposta]
    inspecoes: list[InspecaoResposta]
    ocorrencias: list[OcorrenciaResposta]


class ChegadaResposta(OperacaoResposta):
    caminhao_ja_cadastrado: bool
    # D4-M: o motorista já existia (mesmo documento): o cadastro dele foi reaproveitado e o nome
    # informado agora NÃO substituiu o que já estava gravado.
    motorista_ja_cadastrado: bool
    # D3-T: a transportadora informada difere da do cadastro do caminhão.
    transportadora_difere_do_cadastro: bool


# --- domínio -> saída -------------------------------------------------------------------------
def _evento(e: EventoHistorico) -> EventoResposta:
    return EventoResposta(
        id=e.id,
        tipo=e.tipo,
        descricao=e.descricao,
        ocorrido_em=e.ocorrido_em,
        responsavel_id=e.responsavel_id,
        estado_anterior=e.estado_anterior,
        estado_novo=e.estado_novo,
    )


def _inspecao(i: Inspecao) -> InspecaoResposta:
    return InspecaoResposta(
        id=i.id,
        resultado=i.resultado,
        aprovado=i.aprovado,
        realizada_em=i.realizada_em,
        responsavel_id=i.responsavel_id,
    )


def _ocorrencia(o: Ocorrencia) -> OcorrenciaResposta:
    return OcorrenciaResposta(
        id=o.id,
        tipo=o.tipo,
        descricao=o.descricao,
        criada_em=o.criada_em,
        responsavel_id=o.responsavel_id,
        severidade=o.severidade,
        impacto=o.impacto,
        estado=o.estado,
        recurso_tipo=o.recurso_tipo,
        recurso_id=o.recurso_id,
        resolvida_em=o.resolvida_em,
        resolvida_por=o.resolvida_por,
    )


def ocorrencia_resposta(o: Ocorrencia) -> OcorrenciaResposta:
    return _ocorrencia(o)


def _vaga(v: Vaga) -> VagaResposta:
    return VagaResposta(
        id=v.id,
        codigo=v.codigo,
        area_id=v.area.id,
        area_nome=v.area.nome,
        area_refrigerada=v.area.refrigerada,
    )


def _doca(d: Doca) -> DocaResposta:
    return DocaResposta(id=d.id, codigo=d.codigo, area_id=d.area.id, area_nome=d.area.nome)


def _equipamento(e: Equipamento) -> EquipamentoResposta:
    return EquipamentoResposta(id=e.id, nome=e.nome)


def _campos(visao: VisaoDaOperacao) -> dict[str, object]:
    operacao, vaga = visao.operacao, visao.vaga
    caminhao = operacao.caminhao
    return {
        "id": operacao.id,
        "caminhao": CaminhaoResposta(
            id=caminhao.id,
            placa=caminhao.placa,
            transportadora=TransportadoraResposta(
                id=caminhao.transportadora.id, nome=caminhao.transportadora.nome
            ),
        ),
        "transportadora": TransportadoraResposta(
            id=operacao.transportadora.id, nome=operacao.transportadora.nome
        ),
        "motorista": MotoristaResposta(
            id=operacao.motorista.id,
            nome=operacao.motorista.nome,
            documento=operacao.motorista.documento,
        ),
        "carga": CargaResposta(
            descricao=operacao.carga.descricao,
            # Conjunto sem ordem: ordenar deixa a resposta sempre igual.
            caracteristicas=sorted(operacao.carga.caracteristicas, key=lambda c: c.value),
        ),
        "tipo": operacao.tipo,
        "chegada_em": operacao.chegada_em,
        "estado": operacao.estado,
        "documentacao_regular": operacao.documentacao_regular,
        "exige_inspecao": operacao.exige_inspecao,
        "responsavel_id": operacao.responsavel_id,
        "iniciada_em": operacao.iniciada_em,
        "finalizada_em": operacao.finalizada_em,
        "cancelada": operacao.cancelada,
        "motivo_cancelamento": operacao.motivo_cancelamento,
        "vaga": None if vaga is None else _vaga(vaga),
        "doca": None if visao.doca is None else _doca(visao.doca),
        "equipamento": None if visao.equipamento is None else _equipamento(visao.equipamento),
        "acoes_permitidas": list(operacao.acoes_permitidas),
        "historico": [_evento(e) for e in operacao.historico],
        "inspecoes": [_inspecao(i) for i in operacao.inspecoes],
        "ocorrencias": [_ocorrencia(o) for o in operacao.ocorrencias],
    }


def operacao_resposta(visao: VisaoDaOperacao) -> OperacaoResposta:
    return OperacaoResposta.model_validate(_campos(visao))


def chegada_resposta(resultado: ResultadoDaChegada) -> ChegadaResposta:
    return ChegadaResposta.model_validate(
        {
            **_campos(resultado.visao),
            "caminhao_ja_cadastrado": resultado.caminhao_ja_cadastrado,
            "motorista_ja_cadastrado": resultado.motorista_ja_cadastrado,
            "transportadora_difere_do_cadastro": resultado.transportadora_difere_do_cadastro,
        }
    )


# --- B6: início e prévia da alocação ----------------------------------------------------------
class InicioResposta(OperacaoResposta):
    """``iniciada=false`` não é erro (HTTP 200): a operação ficou aguardando recurso e ``faltando``
    lista o que não havia (``vaga``, ``doca``, ``equipamento``)."""

    iniciada: bool
    retomada: bool
    faltando: list[str]


class PrevisaoResposta(BaseModel):
    completa: bool
    faltando: list[str]
    vaga: VagaResposta | None
    doca: DocaResposta | None
    equipamento: EquipamentoResposta | None


def inicio_resposta(resultado: ResultadoDoInicio) -> InicioResposta:
    return InicioResposta.model_validate(
        {
            **_campos(resultado.visao),
            "iniciada": resultado.iniciada,
            "retomada": resultado.retomada,
            "faltando": list(resultado.faltando),
        }
    )


def previsao_resposta(selecao: SelecaoDeRecursos) -> PrevisaoResposta:
    return PrevisaoResposta(
        completa=selecao.completa,
        faltando=list(selecao.faltando),
        vaga=None if selecao.vaga is None else _vaga(selecao.vaga),
        doca=None if selecao.doca is None else _doca(selecao.doca),
        equipamento=None if selecao.equipamento is None else _equipamento(selecao.equipamento),
    )
