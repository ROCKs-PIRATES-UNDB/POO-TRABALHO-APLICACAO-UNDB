"""Rotas da B5: chegada, documentação, inspeção e entrada no pátio (e a consulta).

As rotas só traduzem: validam o corpo (Pydantic), montam o comando, chamam o caso de uso e
transformam o resultado em resposta. Nenhuma regra de negócio mora aqui, e nenhuma rota abre
sessão ou transação: isso é do caso de uso (uma unidade de trabalho por chamada).

Caminhos e nomes de campo seguem os do ``api.py`` original (``/operations``, ``/documentation``,
``/inspections``, ``/yard-entry``...). Todas as rotas exigem autenticação
(``Authorization: Bearer``) e o responsável é SEMPRE a pessoa autenticada (D5-R): nenhum corpo
carrega ``responsavel_id``. A permissão por função é conferida no domínio (matriz da D4-P), não
aqui.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.api.v1.deps import (
    Usuario,
    get_autorizar_entrada,
    get_cancelar_operacao,
    get_consultar_operacao,
    get_finalizar_operacao,
    get_iniciar_operacao,
    get_interromper_operacao,
    get_liberar_caminhao,
    get_listar_descricoes_de_carga,
    get_listar_detalhes_das_operacoes_ativas,
    get_listar_opcoes_de_entrada,
    get_listar_operacoes_anteriores,
    get_previsao_de_alocacao,
    get_registrar_chegada,
    get_registrar_inspecao,
    get_validar_documentacao,
    usuario_autenticado,
)
from app.api.v1.esquemas_gestao import OperacoesAnterioresResposta, operacoes_anteriores_resposta
from app.api.v1.esquemas_operacao import (
    CancelamentoEntrada,
    ChegadaEntrada,
    ChegadaResposta,
    DescricoesDeCargaResposta,
    DocumentacaoEntrada,
    EntradaNoPatioEntrada,
    InicioResposta,
    InspecaoEntrada,
    InterrupcaoEntrada,
    OpcoesDeEntradaResposta,
    OperacaoResposta,
    PrevisaoResposta,
    chegada_resposta,
    inicio_resposta,
    opcoes_de_entrada_resposta,
    operacao_resposta,
    previsao_resposta,
)
from app.application.casos_de_uso import (
    AutorizarEntrada,
    CancelarOperacao,
    ComandoAutorizarEntrada,
    ComandoCancelar,
    ComandoDaOperacao,
    ComandoInterromper,
    ComandoRegistrarChegada,
    ComandoRegistrarInspecao,
    ComandoValidarDocumentacao,
    ConsultarOperacao,
    DadosDoMotorista,
    FinalizarOperacao,
    IniciarOperacao,
    InterromperOperacao,
    LiberarCaminhao,
    ListarDescricoesDeCarga,
    ListarDetalhesDasOperacoesAtivas,
    ListarOpcoesDeEntrada,
    ListarOperacoesAnteriores,
    PrevisaoDeAlocacao,
    RegistrarChegada,
    RegistrarInspecao,
    ValidarDocumentacao,
)

router = APIRouter(
    prefix="/operations",
    tags=["Operações"],
    # Nada daqui é público: sem token válido, 401 antes de qualquer outra coisa.
    dependencies=[Depends(usuario_autenticado)],
)


@router.post(
    "",
    response_model=ChegadaResposta,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar a chegada de um caminhão",
)
def registrar_chegada(
    dados: ChegadaEntrada,
    usuario: Usuario,
    caso: Annotated[RegistrarChegada, Depends(get_registrar_chegada)],
) -> ChegadaResposta:
    resultado = caso.executar(
        ComandoRegistrarChegada(
            placa=dados.placa,
            transportadora=dados.transportadora,
            motorista=DadosDoMotorista(dados.motorista.nome, dados.motorista.documento),
            descricao_carga=dados.descricao_carga,
            caracteristicas=dados.caracteristicas,
            tipo=dados.tipo,
            documentacao_regular=dados.documentacao_regular,
            exige_inspecao=dados.exige_inspecao,
            responsavel_id=usuario.id,
        )
    )
    return chegada_resposta(resultado)


@router.get(
    "/history",
    response_model=OperacoesAnterioresResposta,
    summary="Operações anteriores (liberadas ou canceladas) de uma placa, mais recentes primeiro",
)
def operacoes_anteriores(
    caso: Annotated[ListarOperacoesAnteriores, Depends(get_listar_operacoes_anteriores)],
    placa: Annotated[
        str, Query(description="Placa exata (qualquer grafia); sem correspondência parcial")
    ],
    limite: Annotated[int, Query(ge=1, le=ListarOperacoesAnteriores.LIMITE_MAXIMO)] = (
        ListarOperacoesAnteriores.LIMITE_PADRAO
    ),
    deslocamento: Annotated[int, Query(ge=0)] = 0,
) -> OperacoesAnterioresResposta:
    # Declarada ANTES de ``/{operacao_id}``: senão "history" seria lido como id.
    pagina = caso.executar(placa, limite=limite, deslocamento=deslocamento)
    return operacoes_anteriores_resposta(pagina, limite=limite, deslocamento=deslocamento)


@router.get(
    "/active-details",
    response_model=list[OperacaoResposta],
    summary="Detalhe de todas as operações ativas, em uma única consulta",
)
def detalhes_das_operacoes_ativas(
    caso: Annotated[
        ListarDetalhesDasOperacoesAtivas, Depends(get_listar_detalhes_das_operacoes_ativas)
    ],
) -> list[OperacaoResposta]:
    # Declarada ANTES de ``/{operacao_id}``: senão "active-details" seria lido como id (422).
    # Cada item é idêntico ao de ``GET /operations/{id}``; as ativas, as de ``GET /operations``.
    return [operacao_resposta(visao) for visao in caso.executar()]


@router.get(
    "/cargo-descriptions",
    response_model=DescricoesDeCargaResposta,
    summary="Até 50 descrições de carga já usadas (sugestão para o registro de chegada)",
)
def descricoes_de_carga(
    usuario: Usuario,
    caso: Annotated[ListarDescricoesDeCarga, Depends(get_listar_descricoes_de_carga)],
) -> DescricoesDeCargaResposta:
    """Só leitura; exige poder registrar chegadas. Operações canceladas não contam; caixa e espaços
    não distinguem descrições; mais frequente primeiro, recência no empate. Limite (50) fixo."""
    # Declarada ANTES de ``/{operacao_id}``: senão "cargo-descriptions" seria lido como id (422).
    return DescricoesDeCargaResposta(descricoes=caso.executar(responsavel_id=usuario.id))


@router.get(
    "/{operacao_id}",
    response_model=OperacaoResposta,
    summary="Consultar uma operação",
)
def consultar_operacao(
    operacao_id: UUID,
    caso: Annotated[ConsultarOperacao, Depends(get_consultar_operacao)],
) -> OperacaoResposta:
    return operacao_resposta(caso.executar(operacao_id))


@router.post(
    "/{operacao_id}/documentation",
    response_model=OperacaoResposta,
    summary="Validar a documentação (triagem)",
)
def validar_documentacao(
    operacao_id: UUID,
    dados: DocumentacaoEntrada,
    usuario: Usuario,
    caso: Annotated[ValidarDocumentacao, Depends(get_validar_documentacao)],
) -> OperacaoResposta:
    visao = caso.executar(
        ComandoValidarDocumentacao(
            operacao_id=operacao_id,
            regular=dados.regular,
            responsavel_id=usuario.id,
            observacao=dados.observacao,
        )
    )
    return operacao_resposta(visao)


@router.post(
    "/{operacao_id}/inspections",
    response_model=OperacaoResposta,
    summary="Registrar o resultado da inspeção",
)
def registrar_inspecao(
    operacao_id: UUID,
    dados: InspecaoEntrada,
    usuario: Usuario,
    caso: Annotated[RegistrarInspecao, Depends(get_registrar_inspecao)],
) -> OperacaoResposta:
    visao = caso.executar(
        ComandoRegistrarInspecao(
            operacao_id=operacao_id,
            resultado=dados.resultado,
            aprovada=dados.aprovado,
            responsavel_id=usuario.id,
        )
    )
    return operacao_resposta(visao)


@router.post(
    "/{operacao_id}/yard-entry",
    response_model=OperacaoResposta,
    summary="Autorizar a entrada no pátio (ocupa a vaga informada)",
)
def autorizar_entrada(
    operacao_id: UUID,
    dados: EntradaNoPatioEntrada,
    usuario: Usuario,
    caso: Annotated[AutorizarEntrada, Depends(get_autorizar_entrada)],
) -> OperacaoResposta:
    visao = caso.executar(
        ComandoAutorizarEntrada(
            operacao_id=operacao_id, vaga_id=dados.vaga_id, responsavel_id=usuario.id
        )
    )
    return operacao_resposta(visao)


@router.get(
    "/{operacao_id}/yard-entry-options",
    response_model=OpcoesDeEntradaResposta,
    summary="Vagas e se a carga desta operação pode entrar em cada uma agora (só leitura)",
)
def opcoes_de_entrada(
    operacao_id: UUID,
    usuario: Usuario,
    caso: Annotated[ListarOpcoesDeEntrada, Depends(get_listar_opcoes_de_entrada)],
) -> OpcoesDeEntradaResposta:
    """Retrato sem trava, para a tela desabilitar o que não serve e dizer por quê. Quem decide é
    ``POST .../yard-entry``. 409 se a operação não está liberada para entrada."""
    return opcoes_de_entrada_resposta(caso.executar(operacao_id, usuario.id))


# --- B6: execução -----------------------------------------------------------------------------
@router.get(
    "/{operacao_id}/allocation-preview",
    response_model=PrevisaoResposta,
    summary="Prévia da alocação: o que seria reservado agora (não reserva nada)",
)
def previa_da_alocacao(
    operacao_id: UUID,
    usuario: Usuario,
    caso: Annotated[PrevisaoDeAlocacao, Depends(get_previsao_de_alocacao)],
) -> PrevisaoResposta:
    return previsao_resposta(caso.executar(ComandoDaOperacao(operacao_id, usuario.id)))


@router.post(
    "/{operacao_id}/start",
    response_model=InicioResposta,
    summary="Iniciar (ou retomar) a operação: reserva vaga, doca e equipamento de uma vez",
)
def iniciar_operacao(
    operacao_id: UUID,
    usuario: Usuario,
    caso: Annotated[IniciarOperacao, Depends(get_iniciar_operacao)],
) -> InicioResposta:
    return inicio_resposta(caso.executar(ComandoDaOperacao(operacao_id, usuario.id)))


@router.post(
    "/{operacao_id}/interrupt",
    response_model=OperacaoResposta,
    summary="Interromper: abre a ocorrência, libera doca e equipamento e mantém a vaga",
)
def interromper_operacao(
    operacao_id: UUID,
    dados: InterrupcaoEntrada,
    usuario: Usuario,
    caso: Annotated[InterromperOperacao, Depends(get_interromper_operacao)],
) -> OperacaoResposta:
    visao = caso.executar(
        ComandoInterromper(
            operacao_id=operacao_id,
            responsavel_id=usuario.id,
            descricao=dados.descricao,
            equipamento_quebrado=dados.equipamento_quebrado,
            severidade=dados.severidade,
            impacto=dados.impacto,
        )
    )
    return operacao_resposta(visao)


@router.post(
    "/{operacao_id}/cancel",
    response_model=OperacaoResposta,
    summary="Cancelar com motivo (em andamento: interrompa antes); libera todos os recursos",
)
def cancelar_operacao(
    operacao_id: UUID,
    dados: CancelamentoEntrada,
    usuario: Usuario,
    caso: Annotated[CancelarOperacao, Depends(get_cancelar_operacao)],
) -> OperacaoResposta:
    visao = caso.executar(ComandoCancelar(operacao_id, usuario.id, dados.motivo))
    return operacao_resposta(visao)


@router.post(
    "/{operacao_id}/finish",
    response_model=OperacaoResposta,
    summary="Finalizar a execução: vai a AGUARDANDO_LIBERACAO e devolve os recursos",
)
def finalizar_operacao(
    operacao_id: UUID,
    usuario: Usuario,
    caso: Annotated[FinalizarOperacao, Depends(get_finalizar_operacao)],
) -> OperacaoResposta:
    return operacao_resposta(caso.executar(ComandoDaOperacao(operacao_id, usuario.id)))


@router.post(
    "/{operacao_id}/release",
    response_model=OperacaoResposta,
    summary="Liberar o caminhão: AGUARDANDO_LIBERACAO -> FINALIZADO (saída efetiva)",
)
def liberar_caminhao(
    operacao_id: UUID,
    usuario: Usuario,
    caso: Annotated[LiberarCaminhao, Depends(get_liberar_caminhao)],
) -> OperacaoResposta:
    return operacao_resposta(caso.executar(ComandoDaOperacao(operacao_id, usuario.id)))
