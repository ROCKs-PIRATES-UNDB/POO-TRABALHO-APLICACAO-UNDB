"""Dados estáticos da demonstração completa: o que existe, com nome e chave natural.

Tudo aqui é **fictício** e identificável como demonstração: placas ``DEM...``, documentos
``CNH9001....`` e logins ``demo.*``. Nada representa o terminal real. As chaves naturais (placa,
documento, nome da transportadora, login, código do recurso) é que tornam a carga reconhecível
(idempotência e detecção de conflito); nenhum identificador interno é fixado.

As quantidades são METAS de projeto (ver ``docs/demonstracao-completa.md``); o que a carga de fato
produz é conferido pelos testes, não por este arquivo.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.tipos import CaracteristicaCarga as C
from app.domain.tipos import FuncaoFuncionario as F
from app.domain.tipos import TipoOperacao as T

# --- funcionários -------------------------------------------------------------------------------
CARGA_E_DESCARGA = frozenset({T.CARGA, T.DESCARGA})


@dataclass(frozen=True)
class FuncionarioDeDemonstracao:
    chave: str  # como os roteiros o chamam
    nome: str
    funcao: F
    habilitacoes: frozenset[T]
    login: str | None  # ``None``: funcionário SEM acesso (para a demonstração de "criar acesso")
    ativo: bool = True


FUNCIONARIOS = (
    FuncionarioDeDemonstracao(
        "supervisora", "Helena Duarte", F.SUPERVISOR, frozenset(), "demo.supervisora"
    ),
    FuncionarioDeDemonstracao(
        "supervisor2", "Otávio Ramalho", F.SUPERVISOR, frozenset(), "demo.supervisor2"
    ),
    FuncionarioDeDemonstracao(
        "recepcao1", "Paulo Medeiros", F.RECEPCAO, frozenset(), "demo.recepcao1"
    ),
    FuncionarioDeDemonstracao(
        "recepcao2", "Aline Barros", F.RECEPCAO, frozenset(), "demo.recepcao2"
    ),
    FuncionarioDeDemonstracao(
        "inspetor", "Caio Nogueira", F.INSPETOR, frozenset(), "demo.inspetor"
    ),
    FuncionarioDeDemonstracao(
        "operador1", "Bruno Tavares", F.OPERADOR, CARGA_E_DESCARGA, "demo.operador1"
    ),
    FuncionarioDeDemonstracao(
        "operador2", "Larissa Pires", F.OPERADOR, frozenset({T.DESCARGA}), "demo.operador2"
    ),
    FuncionarioDeDemonstracao(
        "operador3", "Rafael Moura", F.OPERADOR, frozenset(), "demo.operador3"
    ),
    FuncionarioDeDemonstracao(
        "inativo", "Tiago Brandão", F.RECEPCAO, frozenset(), "demo.inativo", ativo=False
    ),
    FuncionarioDeDemonstracao("sem_acesso", "Débora Freitas", F.INSPETOR, frozenset(), None),
)
LOGINS = tuple(f.login for f in FUNCIONARIOS if f.login is not None)

# --- recursos adicionais (além dos de ``carregar-recursos-demonstracao``) -----------------------
# (nome, refrigerada, autorizada para carga perigosa)
AREAS_ADICIONAIS = (
    ("Pátio B", False, False),
    ("Área de contingência", False, False),
)
# (código, área)
VAGAS_ADICIONAIS = (
    ("V-07", "Pátio B"),
    ("V-08", "Pátio B"),
    ("V-09", "Pátio B"),
    ("V-10", "Pátio B"),
    ("V-11", "Câmara fria"),
    ("V-12", "Área de perigosos"),
    ("V-13", "Área de contingência"),
    ("V-14", "Área de contingência"),
)
# (código, área, tipo que aceita; ``None`` = carga e descarga)
DOCAS_ADICIONAIS = (
    ("D-05", "Pátio B", T.CARGA),
    ("D-06", "Pátio B", None),
    ("D-07", "Pátio B", None),
)
# (nome, tipos compatíveis, aceita carga frágil)
EQUIPAMENTOS_ADICIONAIS = (
    ("Empilhadeira 3", CARGA_E_DESCARGA, False),
    ("Esteira de carga 1", frozenset({T.CARGA}), False),
    ("Guindaste de descarga 1", frozenset({T.DESCARGA}), False),
    ("Ponte rolante 2", CARGA_E_DESCARGA, False),
)
MOTIVO_DA_INTERDICAO = "Obra de recapeamento da área de contingência."

# --- cadastros que nascem das chegadas ----------------------------------------------------------
TRANSPORTADORAS = (
    "Translog Norte",
    "Rápido Maranhão Transportes",
    "Costa Atlântica Logística",
    "Ilha Carga Express",
    "Porto Seguro Fretes",
    "Nordeste Cargas Pesadas",
    "Frigorífica Itaqui",
    "Via Mar Transportes",
)
MOTORISTAS = (
    "José Ribamar Costa",
    "Antônio Carlos Pereira",
    "Francisco das Chagas Lima",
    "Marcos Vinícius Souza",
    "Raimundo Nonato Alves",
    "Luís Henrique Matos",
    "Josué Barbosa",
    "Ednaldo Ferreira",
    "Cláudio Rocha",
    "Wagner Moreira",
    "Sebastião Pinheiro",
    "Evandro Cutrim",
)


def documento_do_motorista(indice: int) -> str:
    """Documento fictício e inconfundível (``CNH9001`` + número): nunca um CPF real."""
    return f"CNH9001{indice + 1:04d}"


def placa_do_caminhao(indice: int) -> str:
    """``DEM1A01``..: formato Mercosul, com o prefixo ``DEM`` que marca a demonstração."""
    return f"DEM1A{indice + 1:02d}"


QUANTIDADE_DE_CAMINHOES = 17


@dataclass(frozen=True)
class CargaDeDemonstracao:
    descricao: str
    caracteristicas: frozenset[C]
    tipo: T

    @property
    def fragil(self) -> bool:
        return C.FRAGIL in self.caracteristicas


CARGAS = (
    CargaDeDemonstracao("Contêineres de arroz", frozenset({C.COMUM}), T.DESCARGA),
    CargaDeDemonstracao("Bobinas de aço", frozenset({C.COMUM}), T.CARGA),
    CargaDeDemonstracao("Fertilizante NPK a granel", frozenset({C.COMUM}), T.DESCARGA),
    CargaDeDemonstracao("Peças automotivas", frozenset({C.FRAGIL}), T.CARGA),
    CargaDeDemonstracao(
        "Equipamentos eletrônicos", frozenset({C.FRAGIL, C.PRIORITARIA}), T.DESCARGA
    ),
    CargaDeDemonstracao("Carne bovina congelada", frozenset({C.REFRIGERADA}), T.DESCARGA),
    CargaDeDemonstracao("Frutas tropicais", frozenset({C.REFRIGERADA, C.FRAGIL}), T.DESCARGA),
    CargaDeDemonstracao(
        "Vacinas e medicamentos", frozenset({C.REFRIGERADA, C.PRIORITARIA}), T.CARGA
    ),
    CargaDeDemonstracao("Produtos químicos industriais", frozenset({C.PERIGOSA}), T.CARGA),
    CargaDeDemonstracao("Combustível em tambores", frozenset({C.PERIGOSA}), T.DESCARGA),
    CargaDeDemonstracao("Material de construção", frozenset({C.COMUM}), T.CARGA),
    CargaDeDemonstracao("Bebidas engarrafadas", frozenset({C.FRAGIL}), T.DESCARGA),
    CargaDeDemonstracao("Madeira serrada", frozenset({C.COMUM}), T.CARGA),
    CargaDeDemonstracao("Celulose em fardos", frozenset({C.COMUM}), T.DESCARGA),
    CargaDeDemonstracao("Insumos farmacêuticos", frozenset({C.REFRIGERADA}), T.CARGA),
    CargaDeDemonstracao("Máquinas agrícolas", frozenset({C.PRIORITARIA}), T.CARGA),
)
