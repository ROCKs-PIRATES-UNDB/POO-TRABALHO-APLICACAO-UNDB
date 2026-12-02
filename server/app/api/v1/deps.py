"""Dependências compartilhadas das rotas.

Settings, relógio e a fábrica de unidades de trabalho ficam em ``app.state`` (definidos em
``create_app``), o que permite trocá-los nos testes sem variáveis globais. Cada caso de uso é
montado por requisição; nenhuma sessão é compartilhada entre requisições (a fábrica entrega uma
unidade de trabalho nova a cada ``executar``).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.v1.erros import BancoNaoConfigurado
from app.application.acesso import (
    Autenticar,
    GerenciarFuncionarios,
    ResolverUsuario,
    TrocarSenha,
)
from app.application.autenticacao import EmissorDeToken, ServicoDeSenha, UsuarioAutenticado
from app.application.casos_de_uso import (
    AdicionarDocas,
    AdicionarEquipamentos,
    AdicionarVagas,
    AlterarInterdicao,
    AlterarManutencao,
    AutorizarEntrada,
    CancelarOperacao,
    ConsultarMotoristaPorDocumento,
    ConsultarOperacao,
    DesativarRecurso,
    FinalizarOperacao,
    IniciarOperacao,
    InterromperOperacao,
    LiberarCaminhao,
    ListarDescricoesDeCarga,
    ListarDetalhesDasOperacoesAtivas,
    ListarOpcoesDeEntrada,
    ListarOperacoesAnteriores,
    ListarTransportadorasDoMotorista,
    PrevisaoDeAlocacao,
    RegistrarChegada,
    RegistrarInspecao,
    RegistrarOcorrencia,
    ResolverOcorrencia,
    ValidarDocumentacao,
)
from app.application.erros import AutenticacaoNaoConfigurada, ErroDeAutenticacao
from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho
from app.core.config import Settings
from app.core.tempo import Relogio


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_relogio(request: Request) -> Relogio:
    return request.app.state.relogio


def get_fabrica_de_uow(request: Request) -> FabricaDeUnidadeDeTrabalho:
    fabrica: FabricaDeUnidadeDeTrabalho | None = request.app.state.fabrica_de_uow
    if fabrica is None:
        raise BancoNaoConfigurado
    return fabrica


Fabrica = Annotated[FabricaDeUnidadeDeTrabalho, Depends(get_fabrica_de_uow)]
RelogioDaApi = Annotated[Relogio, Depends(get_relogio)]


def get_registrar_chegada(fabrica: Fabrica, relogio: RelogioDaApi) -> RegistrarChegada:
    return RegistrarChegada(fabrica, relogio)


def get_validar_documentacao(fabrica: Fabrica, relogio: RelogioDaApi) -> ValidarDocumentacao:
    return ValidarDocumentacao(fabrica, relogio)


def get_registrar_inspecao(fabrica: Fabrica, relogio: RelogioDaApi) -> RegistrarInspecao:
    return RegistrarInspecao(fabrica, relogio)


def get_autorizar_entrada(fabrica: Fabrica, relogio: RelogioDaApi) -> AutorizarEntrada:
    return AutorizarEntrada(fabrica, relogio)


def get_listar_opcoes_de_entrada(fabrica: Fabrica) -> ListarOpcoesDeEntrada:
    return ListarOpcoesDeEntrada(fabrica)


def get_iniciar_operacao(fabrica: Fabrica, relogio: RelogioDaApi) -> IniciarOperacao:
    return IniciarOperacao(fabrica, relogio)


def get_previsao_de_alocacao(fabrica: Fabrica, relogio: RelogioDaApi) -> PrevisaoDeAlocacao:
    return PrevisaoDeAlocacao(fabrica, relogio)


def get_interromper_operacao(fabrica: Fabrica, relogio: RelogioDaApi) -> InterromperOperacao:
    return InterromperOperacao(fabrica, relogio)


def get_cancelar_operacao(fabrica: Fabrica, relogio: RelogioDaApi) -> CancelarOperacao:
    return CancelarOperacao(fabrica, relogio)


def get_finalizar_operacao(fabrica: Fabrica, relogio: RelogioDaApi) -> FinalizarOperacao:
    return FinalizarOperacao(fabrica, relogio)


def get_liberar_caminhao(fabrica: Fabrica, relogio: RelogioDaApi) -> LiberarCaminhao:
    return LiberarCaminhao(fabrica, relogio)


def get_registrar_ocorrencia(fabrica: Fabrica, relogio: RelogioDaApi) -> RegistrarOcorrencia:
    return RegistrarOcorrencia(fabrica, relogio)


def get_resolver_ocorrencia(fabrica: Fabrica, relogio: RelogioDaApi) -> ResolverOcorrencia:
    return ResolverOcorrencia(fabrica, relogio)


def get_alterar_manutencao(fabrica: Fabrica, relogio: RelogioDaApi) -> AlterarManutencao:
    return AlterarManutencao(fabrica, relogio)


def get_alterar_interdicao(fabrica: Fabrica, relogio: RelogioDaApi) -> AlterarInterdicao:
    return AlterarInterdicao(fabrica, relogio)


def get_adicionar_vagas(fabrica: Fabrica, relogio: RelogioDaApi) -> AdicionarVagas:
    return AdicionarVagas(fabrica, relogio)


def get_adicionar_docas(fabrica: Fabrica, relogio: RelogioDaApi) -> AdicionarDocas:
    return AdicionarDocas(fabrica, relogio)


def get_adicionar_equipamentos(fabrica: Fabrica, relogio: RelogioDaApi) -> AdicionarEquipamentos:
    return AdicionarEquipamentos(fabrica, relogio)


def get_desativar_recurso(fabrica: Fabrica, relogio: RelogioDaApi) -> DesativarRecurso:
    return DesativarRecurso(fabrica, relogio)


def get_consultar_operacao(fabrica: Fabrica) -> ConsultarOperacao:
    return ConsultarOperacao(fabrica)


def get_listar_detalhes_das_operacoes_ativas(
    fabrica: Fabrica,
) -> ListarDetalhesDasOperacoesAtivas:
    return ListarDetalhesDasOperacoesAtivas(fabrica)


def get_listar_operacoes_anteriores(fabrica: Fabrica) -> ListarOperacoesAnteriores:
    return ListarOperacoesAnteriores(fabrica)


def get_consultar_motorista_por_documento(fabrica: Fabrica) -> ConsultarMotoristaPorDocumento:
    return ConsultarMotoristaPorDocumento(fabrica)


def get_listar_descricoes_de_carga(fabrica: Fabrica) -> ListarDescricoesDeCarga:
    return ListarDescricoesDeCarga(fabrica)


def get_listar_transportadoras_do_motorista(fabrica: Fabrica) -> ListarTransportadorasDoMotorista:
    return ListarTransportadorasDoMotorista(fabrica)


# --- autenticação (D5-R) ----------------------------------------------------------------------
_esquema_bearer = HTTPBearer(
    auto_error=False,
    description="Token recebido em POST /auth/login: `Authorization: Bearer <token>`.",
)


def get_servico_de_senha(request: Request) -> ServicoDeSenha:
    return request.app.state.servico_de_senha


def get_emissor_de_token(request: Request) -> EmissorDeToken:
    emissor: EmissorDeToken | None = request.app.state.emissor_de_token
    if emissor is None:
        raise AutenticacaoNaoConfigurada
    return emissor


Senhas = Annotated[ServicoDeSenha, Depends(get_servico_de_senha)]
Tokens = Annotated[EmissorDeToken, Depends(get_emissor_de_token)]


def usuario_autenticado(
    request: Request,
    credenciais: Annotated[HTTPAuthorizationCredentials | None, Depends(_esquema_bearer)],
) -> UsuarioAutenticado:
    """Quem está chamando, conferido no banco a cada requisição.

    Sem cabeçalho ``Authorization: Bearer`` => 401, antes de qualquer outra verificação (inclusive
    antes de saber se o banco está configurado). Token inválido, vencido, de senha já trocada ou de
    funcionário inativo => 401 genérico.
    """
    if credenciais is None or not credenciais.credentials:
        raise ErroDeAutenticacao()
    emissor = get_emissor_de_token(request)
    fabrica = get_fabrica_de_uow(request)
    return ResolverUsuario(fabrica, get_relogio(request), emissor).executar(credenciais.credentials)


Usuario = Annotated[UsuarioAutenticado, Depends(usuario_autenticado)]


def get_autenticar(
    fabrica: Fabrica, relogio: RelogioDaApi, senhas: Senhas, tokens: Tokens, request: Request
) -> Autenticar:
    settings: Settings = request.app.state.settings
    return Autenticar(
        fabrica,
        relogio,
        senhas,
        tokens,
        max_falhas=settings.auth_max_failures,
        minutos_de_bloqueio=settings.auth_lockout_minutes,
    )


def get_trocar_senha(
    fabrica: Fabrica, relogio: RelogioDaApi, senhas: Senhas, tokens: Tokens, request: Request
) -> TrocarSenha:
    settings: Settings = request.app.state.settings
    return TrocarSenha(
        fabrica,
        relogio,
        senhas,
        tokens,
        max_falhas=settings.auth_max_failures,
        minutos_de_bloqueio=settings.auth_lockout_minutes,
    )


def get_gerenciar_funcionarios(
    fabrica: Fabrica, relogio: RelogioDaApi, senhas: Senhas
) -> GerenciarFuncionarios:
    return GerenciarFuncionarios(fabrica, relogio, senhas)
