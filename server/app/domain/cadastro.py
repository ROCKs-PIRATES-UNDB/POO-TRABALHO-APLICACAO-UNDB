"""Cadastro: quem chega e o que traz (motorista, transportadora, caminhão, carga) e quem opera.

Regras vindas de ``main.py`` (``origin/backend``): nomes e documentos não podem ser vazios, a placa
é guardada sem espaços nas pontas e em maiúsculas, e a carga "comum" é exclusiva.

Decisão D7.1: o motorista pertence à **operação** (``Operacao.motorista``), não ao caminhão. O mesmo
caminhão pode ser conduzido por motoristas diferentes em viagens diferentes.

Identidade dos cadastros (D3-T, D4-M, B-13). Cada um tem UMA forma canônica, aplicada pelo próprio
objeto de domínio e repetida pelo banco (restrição de unicidade sobre a mesma forma):

- **placa**: maiúsculas e sem separadores (``ABC-1D23`` e ``abc 1d23`` viram ``ABC1D23``);
- **documento do motorista**: só letras e dígitos, em maiúsculas (``123.456.789-09`` e
  ``12345678909`` são o mesmo documento);
- **nome da transportadora**: espaços repetidos viram um só; a comparação ignora maiúsculas.

Reaproveitar o caminhão, o motorista e a transportadora (buscar-ou-criar) é do caso de uso (B5).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from uuid import UUID

from app.domain.erros import ErroDeValidacao
from app.domain.tipos import CaracteristicaCarga, FuncaoFuncionario, TipoOperacao


def _preenchido(valor: str, mensagem: str) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise ErroDeValidacao(mensagem)
    return valor.strip()


_SEPARADORES_DE_PLACA = re.compile(r"[\s._-]")
_PLACA = re.compile(r"(?=.*[A-Z])(?=.*[0-9])[A-Z0-9]{5,8}")


def normalizar_placa(placa: str) -> str:
    """Forma canônica da placa (B-13): maiúsculas, sem espaços, hífen, ponto nem sublinhado.

    O padrão antigo (``AAA-1234``) e o Mercosul (``AAA1B23``) têm 7 caracteres e ficam como
    ``AAA1234`` e ``AAA1B23``. Não se impõe o desenho brasileiro: o terminal pode receber veículo
    de outro país, e nenhum requisito o exclui. Exige-se apenas o que toda placa tem: de 5 a 8
    letras ou dígitos, com ao menos uma letra e um dígito. Cadastro, busca por placa (D7.2) e
    unicidade no banco usam esta função.
    """
    bruta = _preenchido(placa, "Caminhão exige placa.")
    canonica = _SEPARADORES_DE_PLACA.sub("", bruta).upper()
    if not _PLACA.fullmatch(canonica):
        raise ErroDeValidacao(
            "Placa inválida: use de 5 a 8 letras ou dígitos, com letras e números "
            "(espaço, hífen e ponto são ignorados)."
        )
    return canonica


def normalizar_documento(documento: str) -> str:
    """Documento do motorista na forma de comparação: só letras e dígitos, em maiúsculas (D4-M).

    Não valida CPF nem CNH (o projeto não define qual documento é): apenas elimina a pontuação
    para que o mesmo documento escrito de jeitos diferentes seja reconhecido como o mesmo.
    """
    bruto = _preenchido(documento, "Motorista exige nome e documento.")
    canonico = re.sub(r"[^0-9A-Za-z]", "", bruto).upper()
    if not canonico:
        raise ErroDeValidacao("Documento do motorista inválido: informe letras ou dígitos.")
    return canonico


def normalizar_nome_da_transportadora(nome: str) -> str:
    """Nome com espaços repetidos unificados. A comparação (``chave_da_transportadora``) ainda
    ignora maiúsculas."""
    return re.sub(r"\s+", " ", _preenchido(nome, "Transportadora exige nome."))


def chave_da_transportadora(nome: str) -> str:
    """Chave de identidade da transportadora (a mesma expressão do índice único do banco)."""
    return normalizar_nome_da_transportadora(nome).lower()


@dataclass(frozen=True)
class Motorista:
    id: UUID
    nome: str
    documento: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "nome", _preenchido(self.nome, "Motorista exige nome e documento.")
        )
        object.__setattr__(self, "documento", normalizar_documento(self.documento))


@dataclass(frozen=True)
class Transportadora:
    id: UUID
    nome: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "nome", normalizar_nome_da_transportadora(self.nome))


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
    # Funcionário inativo não autentica e não executa ações (D5-R). Nunca é apagado: ele continua
    # sendo o responsável pelo que registrou.
    ativo: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "habilitacoes", frozenset(self.habilitacoes))

    def habilitado_para(self, tipo: TipoOperacao) -> bool:
        """Habilitação "carga" e/ou "descarga" (``Funcionario.habilitado_para`` do original)."""
        return tipo in self.habilitacoes

    @property
    def e_supervisao(self) -> bool:
        return self.funcao in (FuncaoFuncionario.SUPERVISOR, FuncaoFuncionario.ADMINISTRADOR)
