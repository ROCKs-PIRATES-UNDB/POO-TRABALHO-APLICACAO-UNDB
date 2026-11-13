"""Tipos enumerados do domínio.

Os *valores* são os que a API do Front já consome (``api.py`` e ``src/types/terminal.ts``):
textuais com acento onde existem (``"frágil"``, ``"prioritária"``) e, nos estados, o próprio
nome (``"NO_PATIO"``). Assim o banco guarda códigos estáveis e a API não precisa traduzir.
São ``str`` + ``Enum`` (e não ``StrEnum``) para funcionar em Python 3.10.
"""

from __future__ import annotations

from enum import Enum


class TipoOperacao(str, Enum):
    CARGA = "carga"
    DESCARGA = "descarga"


class CaracteristicaCarga(str, Enum):
    COMUM = "comum"
    FRAGIL = "frágil"
    REFRIGERADA = "refrigerada"
    PERIGOSA = "perigosa"
    PRIORITARIA = "prioritária"


class EstadoCaminhao(str, Enum):
    """Etapas do fluxo do caminhão (RF05)."""

    AGUARDANDO_DOCUMENTACAO = "AGUARDANDO_DOCUMENTACAO"
    AGUARDANDO_INSPECAO = "AGUARDANDO_INSPECAO"
    AGUARDANDO_ENTRADA = "AGUARDANDO_ENTRADA"
    NO_PATIO = "NO_PATIO"
    AGUARDANDO_RECURSO = "AGUARDANDO_RECURSO"
    EM_OPERACAO = "EM_OPERACAO"
    AGUARDANDO_LIBERACAO = "AGUARDANDO_LIBERACAO"
    FINALIZADO = "FINALIZADO"


class EstadoRecurso(str, Enum):
    """Vagas e docas usam LIVRE; equipamentos, DISPONIVEL. ``OCUPADO`` e ``EM_MANUTENCAO`` valem
    para todos.

    "Bloqueado", "interrompido" e "quebrado" NÃO são estados de recurso: são condições derivadas
    (área interditada, interrupção registrada na operação, manutenção com ocorrência aberta).
    """

    LIVRE = "LIVRE"
    DISPONIVEL = "DISPONIVEL"
    OCUPADO = "OCUPADO"
    EM_MANUTENCAO = "EM_MANUTENCAO"


class EstadoOcorrencia(str, Enum):
    ABERTA = "ABERTA"
    RESOLVIDA = "RESOLVIDA"


class SeveridadeOcorrencia(str, Enum):
    BAIXA = "baixa"
    MEDIA = "media"
    ALTA = "alta"
    CRITICA = "critica"


class ImpactoOcorrencia(str, Enum):
    OPERACAO = "operacao"
    RECURSO = "recurso"
    SEGURANCA = "seguranca"
    AMBIENTAL = "ambiental"
    OUTRO = "outro"


class TipoOcorrencia(str, Enum):
    """Os 7 tipos do back-end original. "Caminhão com problema" (8º do PDF) NÃO foi incluído: o
    significado não está definido (decisão D3, aberta)."""

    EQUIPAMENTO_QUEBRADO = "EQUIPAMENTO_QUEBRADO"
    DOCUMENTACAO_IRREGULAR = "DOCUMENTACAO_IRREGULAR"
    CARGA_DIVERGENTE = "CARGA_DIVERGENTE"
    ACIDENTE = "ACIDENTE"
    AREA_INTERDITADA = "AREA_INTERDITADA"
    ATRASO = "ATRASO"
    CANCELAMENTO = "CANCELAMENTO"


class FuncaoFuncionario(str, Enum):
    RECEPCAO = "RECEPCAO"
    INSPETOR = "INSPETOR"
    OPERADOR = "OPERADOR"
    SUPERVISOR = "SUPERVISOR"
    ADMINISTRADOR = "ADMINISTRADOR"


class TipoEvento(str, Enum):
    MUDANCA_ESTADO = "MUDANCA_ESTADO"
    ALOCACAO_RECURSO = "ALOCACAO_RECURSO"
    OCORRENCIA = "OCORRENCIA"
    INSPECAO = "INSPECAO"
    OPERACAO_INICIADA = "OPERACAO_INICIADA"
    OPERACAO_FINALIZADA = "OPERACAO_FINALIZADA"
    # Só existe no Front (a store o grava na chegada); o back-end original não registra a chegada.
    CHEGADA = "CHEGADA"


class TipoRecurso(str, Enum):
    """Valores aceitos em ``recurso_tipo`` de uma ocorrência (iguais aos da API atual)."""

    AREA = "area"
    VAGA = "vaga"
    DOCA = "doca"
    EQUIPAMENTO = "equipment"


class AcaoOperacao(str, Enum):
    """Nomes das ações em ``acoes_permitidas`` (iguais aos da API atual)."""

    DOCUMENTATION = "documentation"
    INSPECTION = "inspection"
    YARD_ENTRY = "yard-entry"
    START = "start"
    INTERRUPT = "interrupt"
    CANCEL = "cancel"
    FINISH = "finish"
    RELEASE = "release"


class DesfechoInterrupcao(str, Enum):
    """Como uma interrupção terminou: a operação foi retomada ou foi cancelada."""

    RETOMADA = "RETOMADA"
    CANCELAMENTO = "CANCELAMENTO"
