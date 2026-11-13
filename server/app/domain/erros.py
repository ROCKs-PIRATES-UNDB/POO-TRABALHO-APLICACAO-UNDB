"""Erros do domínio.

Todo erro de regra de negócio é um ``ErroDeDominio``. As subclasses só distinguem a
*natureza* da falha; a tradução para HTTP (409, 422, 403, 404) é da camada ``api`` (etapa B5).
``codigo`` é um identificador estável, para a API e para os testes não dependerem do texto.
"""

from __future__ import annotations


class ErroDeDominio(Exception):
    """Uma regra de negócio foi violada. Quando lançado, nada foi alterado."""

    codigo = "REGRA_VIOLADA"

    def __init__(self, mensagem: str) -> None:
        super().__init__(mensagem)
        self.mensagem = mensagem


class ErroDeValidacao(ErroDeDominio):
    """Dado de entrada inválido (campo vazio, valor fora do conjunto aceito, data sem fuso)."""

    codigo = "DADO_INVALIDO"


class TransicaoInvalida(ErroDeDominio):
    """A máquina de estados não permite a mudança pedida."""

    codigo = "TRANSICAO_INVALIDA"


class NaoEncontrado(ErroDeDominio):
    """Uma entidade referenciada não existe no conjunto informado."""

    codigo = "NAO_ENCONTRADO"


class ErroDePermissao(ErroDeDominio):
    """A função do responsável não permite a ação."""

    codigo = "PERMISSAO_NEGADA"
