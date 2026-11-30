"""Rotas de motoristas (apoio ao registro da chegada).

``GET /drivers/lookup`` só LÊ: procura o motorista pelo documento (igualdade exata, forma
normalizada da D4-M). Quem não é conhecido volta como ``motorista: null`` com HTTP 200, porque
"ainda não cadastrado" é o caso comum de um documento novo, não um erro. O cadastro e o
reaproveitamento continuam exclusivamente no registro da chegada (``POST /operations``).

``GET /drivers/{id}/carriers`` também só LÊ: as transportadoras que o motorista (pelo ``id``) já
usou, para sugerir no campo Transportadora; o documento não viaja de novo.

O documento viaja na query string (decisão do contrato). Por isso o servidor mascara o valor nos
logs de acesso (``app.core.logging``) e nenhum erro devolve o valor enviado.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.v1.deps import (
    Usuario,
    get_consultar_motorista_por_documento,
    get_listar_transportadoras_do_motorista,
    usuario_autenticado,
)
from app.api.v1.esquemas_operacao import (
    BuscaDeMotoristaResposta,
    MotoristaResposta,
    TransportadorasDoMotoristaResposta,
    TransportadoraSugeridaResposta,
)
from app.application.casos_de_uso import (
    ConsultarMotoristaPorDocumento,
    ListarTransportadorasDoMotorista,
)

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


@router.get(
    "/{motorista_id}/carriers",
    response_model=TransportadorasDoMotoristaResposta,
    summary="Até 5 transportadoras do histórico do motorista (sugestão para o registro de chegada)",
)
def transportadoras_do_motorista(
    motorista_id: UUID,
    usuario: Usuario,
    caso: Annotated[
        ListarTransportadorasDoMotorista, Depends(get_listar_transportadoras_do_motorista)
    ],
) -> TransportadorasDoMotoristaResposta:
    """Só leitura, pelo ``id`` do motorista (o da resposta de ``/drivers/lookup``). Conta somente
    operações não canceladas; mais frequente primeiro, recência no empate. O limite (5) é fixo."""
    return TransportadorasDoMotoristaResposta(
        transportadoras=[
            TransportadoraSugeridaResposta(id=t.id, nome=t.nome, ocorrencias=t.ocorrencias)
            for t in caso.executar(motorista_id, responsavel_id=usuario.id)
        ]
    )
