"""Cadastro: quem chega e o que traz (motorista, transportadora, caminhão, carga) e quem opera.

Regras vindas de ``main.py`` (``origin/backend``): nomes e documentos não podem ser vazios, a placa
é guardada sem espaços nas pontas e em maiúsculas, e a carga "comum" é exclusiva.

Decisão D7.1: o motorista pertence à **operação** (``Operacao.motorista``), não ao caminhão. O mesmo
caminhão pode ser conduzido por motoristas diferentes em viagens diferentes.

Não está aqui, de propósito: reaproveitar o caminhão pela placa (D7.2), buscar-ou-criar motorista e
transportadora e limitar o tamanho dos textos. Isso é do caso de uso (B5). O formato definitivo da
placa (por exemplo ``AAA-1A23``) segue em aberto (B-13): ``normalizar_placa`` é o ÚNICO lugar a
alterar quando for decidido.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from app.domain.erros import ErroDeValidacao
from app.domain.tipos import CaracteristicaCarga, FuncaoFuncionario, TipoOperacao


def _preenchido(valor: str, mensagem: str) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise ErroDeValidacao(mensagem)
    return valor.strip()


def normalizar_placa(placa: str) -> str:
    """Forma canônica da placa: sem espaços nas pontas e em maiúsculas (como no original).

    O formato não é validado nem reescrito (``abc1d23`` e ``ABC-1D23`` continuam diferentes): essa
    é a decisão B-13, ainda aberta. Cadastro, busca por placa (D7.2) e unicidade no banco usam
    esta função, então uma regra nova entra aqui.
    """
    return _preenchido(placa, "Caminhão exige placa.").upper()


@dataclass(frozen=True)
class Motorista:
    id: UUID
    nome: str
    documento: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "nome", _preenchido(self.nome, "Motorista exige nome e documento.")
        )
        object.__setattr__(
            self, "documento", _preenchido(self.documento, "Motorista exige nome e documento.")
        )


@dataclass(frozen=True)
class Transportadora:
    id: UUID
    nome: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "nome", _preenchido(self.nome, "Transportadora exige nome."))


@dataclass(frozen=True)
class Caminhao:
    """Cadastro do veículo (placa e transportadora). O motorista vai na ``Operacao`` (D7.1)."""

    id: UUID
    placa: str
    transportadora: Transportadora

    def __post_init__(self) -> None:
        object.__setattr__(self, "placa", normalizar_placa(self.placa))


@dataclass(frozen=True)
class Carga:
    descricao: str
    caracteristicas: frozenset[CaracteristicaCarga]

    def __post_init__(self) -> None:
        object.__setattr__(self, "caracteristicas", frozenset(self.caracteristicas))
        if (
            not isinstance(self.descricao, str)
            or not self.descricao.strip()
            or not self.caracteristicas
        ):
            raise ErroDeValidacao("Carga exige descrição e ao menos uma característica.")
        object.__setattr__(self, "descricao", self.descricao.strip())
        if CaracteristicaCarga.COMUM in self.caracteristicas and len(self.caracteristicas) > 1:
            raise ErroDeValidacao("Carga comum não pode ser combinada com outras características.")

    def tem(self, caracteristica: CaracteristicaCarga) -> bool:
        return caracteristica in self.caracteristicas


@dataclass(frozen=True)
class Funcionario:
    id: UUID
    nome: str
    funcao: FuncaoFuncionario
    habilitacoes: frozenset[TipoOperacao] = frozenset()

    def __post_init__(self) -> None:
        object.__setattr__(self, "habilitacoes", frozenset(self.habilitacoes))

    def habilitado_para(self, tipo: TipoOperacao) -> bool:
        """Habilitação "carga" e/ou "descarga" (``Funcionario.habilitado_para`` do original)."""
        return tipo in self.habilitacoes

    @property
    def e_supervisao(self) -> bool:
        return self.funcao in (FuncaoFuncionario.SUPERVISOR, FuncaoFuncionario.ADMINISTRADOR)
