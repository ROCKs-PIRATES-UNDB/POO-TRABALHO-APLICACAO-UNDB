"""Rotas de motoristas (apoio ao registro da chegada).

``GET /drivers/lookup`` só LÊ: procura o motorista pelo documento (igualdade exata, forma
normalizada da D4-M). Quem não é conhecido volta como ``motorista: null`` com HTTP 200, porque
"ainda não cadastrado" é o caso comum de um documento novo, não um erro. O cadastro e o
reaproveitamento continuam exclusivamente no registro da chegada (``POST /operations``).

O documento viaja na query string (decisão do contrato). Por isso o servidor mascara o valor nos
logs de acesso (``app.core.logging``) e nenhum erro devolve o valor enviado.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.v1.deps import Usuario, get_consultar_motorista_por_documento, usuario_autenticado
from app.api.v1.esquemas_operacao import BuscaDeMotoristaResposta, MotoristaResposta
from app.application.casos_de_uso import ConsultarMotoristaPorDocumento

router = APIRouter(
    prefix="/drivers",
    tags=["Motoristas"],
    # Nada daqui é público: sem token válido, 401 antes de qualquer outra coisa.
    dependencies=[Depends(usuario_autenticado)],
)


@router.get(
    "/lookup",
    response_model=BuscaDeMotoristaResposta,
    summary="Motorista já cadastrado com o documento (busca exata); null se não houver",
)
def buscar_motorista(
    usuario: Usuario,
    caso: Annotated[ConsultarMotoristaPorDocumento, Depends(get_consultar_motorista_por_documento)],
    documento: Annotated[
        str,
        Query(
            min_length=1,
            description="CPF/CNH em qualquer grafia; comparado exatamente, sem busca parcial",
        ),
    ],
) -> BuscaDeMotoristaResposta:
    motorista = caso.executar(documento, responsavel_id=usuario.id)
    return BuscaDeMotoristaResposta(
        motorista=(
            None
            if motorista is None
            else MotoristaResposta(
                id=motorista.id, nome=motorista.nome, documento=motorista.documento
            )
        )
    )
