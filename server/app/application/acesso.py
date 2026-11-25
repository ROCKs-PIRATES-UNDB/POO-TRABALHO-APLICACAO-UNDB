"""Acesso ao sistema (D5-R): login, usuário autenticado, troca de senha e gestão de funcionários.

Fica fora de ``casos_de_uso/`` de propósito: aqui nenhum caso de uso toca em operação nem em
recurso (por isso não passa por ``confirmar_se_consistente``, que confere invariantes de operação);
um teste de arquitetura garante que o módulo não use ``uow.operacoes`` nem ``uow.recursos``.

Todos os casos de uso daqui recebem as portas de senha e de token, nunca a tecnologia. As regras
de segurança que importam e onde estão:

- ``Autenticar``: confere a senha com tempo parecido para login existente e inexistente (hash
  falso), conta bloqueios por tentativas erradas (gravados mesmo na falha) e devolve SEMPRE o
  mesmo erro genérico.
- ``ResolverUsuario``: a cada requisição confere assinatura, validade, funcionário ativo e que a
  senha não mudou depois da emissão do token.
- ``GerenciarFuncionarios``: só quem tem ``gerenciar_funcionarios`` na matriz (administrador). Não
  deixa o administrador se desativar ou se rebaixar, nem o terminal ficar sem administrador ativo.
- ``CriarAdministradorInicial`` e ``RedefinirSenhaPeloOperador``: usados só pela linha de comando
  (``app.cli``), por quem tem acesso ao servidor. Nenhum usuário ou senha padrão existe no código.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, replace
from datetime import timedelta
from uuid import UUID

from app.application.autenticacao import (
    Credencial,
    EmissorDeToken,
    ServicoDeSenha,
    SessaoAutenticada,
    UsuarioAutenticado,
    exigir_ativo,
    normalizar_login,
    validar_senha_nova,
)
from app.application.erros import CredenciaisInvalidas, ErroDeAutenticacao
from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho, UnidadeDeTrabalho
from app.core.tempo import Relogio
from app.domain.cadastro import Funcionario
from app.domain.contexto import Contexto
from app.domain.erros import ErroDeDominio, ErroDeValidacao, NaoEncontrado
from app.domain.permissoes import GERENCIAR_FUNCIONARIOS, POLITICA_VIGENTE, PoliticaDeFuncoes
from app.domain.tipos import FuncaoFuncionario, TipoOperacao

SENHA_QUALQUER = "senha-falsa-so-para-gastar-o-mesmo-tempo"
TOLERANCIA_DE_RELOGIO = timedelta(seconds=30)


# --- login ----------------------------------------------------------------------------------
@dataclass(frozen=True)
class ComandoDeLogin:
    login: str
    senha: str


class Autenticar:
    def __init__(
        self,
        fabrica: FabricaDeUnidadeDeTrabalho,
        relogio: Relogio,
        senhas: ServicoDeSenha,
        tokens: EmissorDeToken,
        *,
        max_falhas: int = 5,
        minutos_de_bloqueio: int = 15,
    ) -> None:
        self._fabrica = fabrica
        self._relogio = relogio
        self._senhas = senhas
        self._tokens = tokens
        self._max_falhas = max_falhas
        self._minutos = minutos_de_bloqueio
        self._hash_falso: str | None = None

    def _gastar_tempo(self, senha: str) -> None:
        """Mesma conta de uma verificação real, para o tempo não revelar se o login existe."""
        if self._hash_falso is None:
            self._hash_falso = self._senhas.gerar_hash(SENHA_QUALQUER)
        self._senhas.verificar(self._hash_falso, senha)

    def executar(self, comando: ComandoDeLogin) -> SessaoAutenticada:
        agora = self._relogio.agora()
        try:
            login: str | None = normalizar_login(comando.login)
        except ErroDeValidacao:
            login = None  # formato impossível: tratado como login inexistente (401 genérico)
        sessao: SessaoAutenticada | None = None
        with self._fabrica() as uow:
            credencial = (
                None if login is None else uow.credenciais.obter_por_login(login, bloquear=True)
            )
            if credencial is None or credencial.bloqueada(agora):
                self._gastar_tempo(comando.senha)
            elif not self._senhas.verificar(credencial.senha_hash, comando.senha):
                uow.credenciais.salvar(credencial.com_falha(agora, self._max_falhas, self._minutos))
                uow.commit()  # a falha precisa ficar gravada
            else:
                funcionario = uow.funcionarios.obter(credencial.funcionario_id)
                if funcionario.ativo:
                    nova = credencial.sem_falhas()
                    if self._senhas.precisa_de_novo_hash(credencial.senha_hash):
                        nova = replace(nova, senha_hash=self._senhas.gerar_hash(comando.senha))
                    if nova != credencial:
                        uow.credenciais.salvar(nova)
                        uow.commit()
                    token = self._tokens.emitir(funcionario.id, nova.versao_da_senha(), agora)
                    sessao = SessaoAutenticada(token, funcionario)
        if sessao is None:
            raise CredenciaisInvalidas()
        return sessao


# --- usuário da requisição ------------------------------------------------------------------
class ResolverUsuario:
    def __init__(
        self, fabrica: FabricaDeUnidadeDeTrabalho, relogio: Relogio, tokens: EmissorDeToken
    ) -> None:
        self._fabrica = fabrica
        self._relogio = relogio
        self._tokens = tokens

    def executar(self, token: str) -> UsuarioAutenticado:
        reivindicacoes = self._tokens.ler(token)
        agora = self._relogio.agora()
        if reivindicacoes.expira_em <= agora:
            raise ErroDeAutenticacao()
        if reivindicacoes.emitido_em > agora + TOLERANCIA_DE_RELOGIO:
            raise ErroDeAutenticacao()  # emitido "no futuro": relógio adulterado ou token forjado
        with self._fabrica() as uow:
            try:
                funcionario = uow.funcionarios.obter(reivindicacoes.funcionario_id)
            except NaoEncontrado as erro:
                raise ErroDeAutenticacao() from erro
            credencial = uow.credenciais.obter_do_funcionario(funcionario.id)
            if credencial is None or credencial.versao_da_senha() != reivindicacoes.versao_da_senha:
                raise ErroDeAutenticacao()  # senha trocada depois da emissão (ou sem acesso)
            exigir_ativo(funcionario)
        return UsuarioAutenticado.de(funcionario)


# --- trocar a própria senha -----------------------------------------------------------------
@dataclass(frozen=True)
class ComandoTrocarSenha:
    funcionario_id: UUID
    senha_atual: str
    nova_senha: str


class TrocarSenha:
    def __init__(
        self,
        fabrica: FabricaDeUnidadeDeTrabalho,
        relogio: Relogio,
        senhas: ServicoDeSenha,
        tokens: EmissorDeToken,
        *,
        max_falhas: int = 5,
        minutos_de_bloqueio: int = 15,
    ) -> None:
        self._fabrica = fabrica
        self._relogio = relogio
        self._senhas = senhas
        self._tokens = tokens
        self._max_falhas = max_falhas
        self._minutos = minutos_de_bloqueio

    def executar(self, comando: ComandoTrocarSenha) -> SessaoAutenticada:
        agora = self._relogio.agora()
        errou = False
        sessao: SessaoAutenticada | None = None
        with self._fabrica() as uow:
            funcionario = exigir_ativo(uow.funcionarios.obter(comando.funcionario_id))
            credencial = uow.credenciais.obter_do_funcionario(funcionario.id, bloquear=True)
            if credencial is None or credencial.bloqueada(agora):
                raise ErroDeAutenticacao()
            if not self._senhas.verificar(credencial.senha_hash, comando.senha_atual):
                uow.credenciais.salvar(credencial.com_falha(agora, self._max_falhas, self._minutos))
                uow.commit()
                errou = True
            else:
                validar_senha_nova(comando.nova_senha, credencial.login)
                if self._senhas.verificar(credencial.senha_hash, comando.nova_senha):
                    raise ErroDeValidacao("A nova senha deve ser diferente da atual.")
                nova = credencial.com_nova_senha(self._senhas.gerar_hash(comando.nova_senha), agora)
                uow.credenciais.salvar(nova)
                uow.commit()
                token = self._tokens.emitir(funcionario.id, nova.versao_da_senha(), agora)
                sessao = SessaoAutenticada(token, funcionario)
        if errou or sessao is None:
            raise ErroDeValidacao("Senha atual incorreta.")
        return sessao


# --- gestão de funcionários (administração) -------------------------------------------------
@dataclass(frozen=True)
class ComandoCriarFuncionario:
    nome: str
    funcao: FuncaoFuncionario
    habilitacoes: Collection[TipoOperacao]
    login: str
    senha_inicial: str


@dataclass(frozen=True)
class ComandoAtualizarFuncionario:
    funcionario_id: UUID
    nome: str | None = None
    funcao: FuncaoFuncionario | None = None
    habilitacoes: Collection[TipoOperacao] | None = None
    ativo: bool | None = None


def _nome_valido(nome: str) -> str:
    if not isinstance(nome, str) or not nome.strip():
        raise ErroDeValidacao("Informe o nome do funcionário.")
    return " ".join(nome.split())


class GerenciarFuncionarios:
    """Cria, lista, atualiza e define o acesso de funcionários. Só o administrador (matriz)."""

    def __init__(
        self,
        fabrica: FabricaDeUnidadeDeTrabalho,
        relogio: Relogio,
        senhas: ServicoDeSenha,
        politica: PoliticaDeFuncoes = POLITICA_VIGENTE,
    ) -> None:
        self._fabrica = fabrica
        self._relogio = relogio
        self._senhas = senhas
        self._politica = politica

    def _administrador(self, uow: UnidadeDeTrabalho, responsavel_id: UUID) -> Funcionario:
        responsavel = uow.funcionarios.obter(responsavel_id)
        self._politica.verificar(GERENCIAR_FUNCIONARIOS, responsavel)
        return responsavel

    def listar(self, responsavel_id: UUID) -> list[Funcionario]:
        with self._fabrica() as uow:
            self._administrador(uow, responsavel_id)
            return uow.funcionarios.listar()

    def obter(self, responsavel_id: UUID, funcionario_id: UUID) -> Funcionario:
        with self._fabrica() as uow:
            self._administrador(uow, responsavel_id)
            return uow.funcionarios.obter(funcionario_id)

    def criar(self, responsavel_id: UUID, comando: ComandoCriarFuncionario) -> Funcionario:
        ctx = Contexto(instante=self._relogio.agora())
        with self._fabrica() as uow:
            self._administrador(uow, responsavel_id)  # a permissão vem antes de validar o corpo
            login = normalizar_login(comando.login)
            senha = validar_senha_nova(comando.senha_inicial, login)
            nome = _nome_valido(comando.nome)
            funcionario = Funcionario(
                ctx.novo_id(), nome, comando.funcao, frozenset(comando.habilitacoes)
            )
            uow.funcionarios.adicionar(funcionario)
            uow.credenciais.adicionar(
                Credencial(
                    funcionario.id,
                    login,
                    self._senhas.gerar_hash(senha),
                    senha_alterada_em=ctx.instante,
                    criada_em=ctx.instante,
                )
            )
            uow.commit()
        return funcionario

    def atualizar(self, responsavel_id: UUID, comando: ComandoAtualizarFuncionario) -> Funcionario:
        with self._fabrica() as uow:
            responsavel = self._administrador(uow, responsavel_id)
            nome = None if comando.nome is None else _nome_valido(comando.nome)
            # Trava os administradores ativos ANTES de decidir: duas alterações simultâneas que
            # juntas deixariam o terminal sem administrador se enfileiram.
            administradores = uow.funcionarios.contar_administradores_ativos(bloquear=True)
            atual = uow.funcionarios.obter(comando.funcionario_id)
            novo = Funcionario(
                atual.id,
                atual.nome if nome is None else nome,
                atual.funcao if comando.funcao is None else comando.funcao,
                atual.habilitacoes
                if comando.habilitacoes is None
                else frozenset(comando.habilitacoes),
                atual.ativo if comando.ativo is None else comando.ativo,
            )
            era_administrador_ativo = (
                atual.ativo and atual.funcao is FuncaoFuncionario.ADMINISTRADOR
            )
            segue_administrador_ativo = (
                novo.ativo and novo.funcao is FuncaoFuncionario.ADMINISTRADOR
            )
            if atual.id == responsavel.id and (novo.funcao != atual.funcao or not novo.ativo):
                raise ErroDeDominio("Você não pode desativar nem rebaixar o seu próprio acesso.")
            if era_administrador_ativo and not segue_administrador_ativo and administradores <= 1:
                raise ErroDeDominio("O terminal não pode ficar sem um administrador ativo.")
            uow.funcionarios.salvar(novo)
            uow.commit()
        return novo

    def criar_acesso(
        self, responsavel_id: UUID, funcionario_id: UUID, login: str, senha: str
    ) -> None:
        """Dá acesso a um funcionário que ainda não tem credencial."""
        ctx = Contexto(instante=self._relogio.agora())
        with self._fabrica() as uow:
            self._administrador(uow, responsavel_id)
            login_normalizado = normalizar_login(login)
            senha_valida = validar_senha_nova(senha, login_normalizado)
            funcionario = uow.funcionarios.obter(funcionario_id)
            if uow.credenciais.obter_do_funcionario(funcionario.id) is not None:
                raise ErroDeDominio("Este funcionário já tem acesso; use a redefinição de senha.")
            uow.credenciais.adicionar(
                Credencial(
                    funcionario.id,
                    login_normalizado,
                    self._senhas.gerar_hash(senha_valida),
                    senha_alterada_em=ctx.instante,
                    criada_em=ctx.instante,
                )
            )
            uow.commit()

    def redefinir_senha(self, responsavel_id: UUID, funcionario_id: UUID, nova_senha: str) -> None:
        """Nova senha definida pela administração. Invalida os tokens do funcionário e limpa o
        bloqueio por tentativas."""
        agora = self._relogio.agora()
        with self._fabrica() as uow:
            self._administrador(uow, responsavel_id)
            uow.funcionarios.obter(funcionario_id)  # 404 se não existir
            credencial = uow.credenciais.obter_do_funcionario(funcionario_id, bloquear=True)
            if credencial is None:
                raise NaoEncontrado("Este funcionário ainda não tem acesso.")
            senha = validar_senha_nova(nova_senha, credencial.login)
            uow.credenciais.salvar(credencial.com_nova_senha(self._senhas.gerar_hash(senha), agora))
            uow.commit()


# --- linha de comando (quem tem acesso ao servidor) -----------------------------------------
class CriarAdministradorInicial:
    """Cria o primeiro administrador. Recusa se já existe um administrador ativo com acesso: a
    partir daí, quem gerencia acessos é a própria administração, pela API."""

    def __init__(
        self, fabrica: FabricaDeUnidadeDeTrabalho, relogio: Relogio, senhas: ServicoDeSenha
    ) -> None:
        self._fabrica = fabrica
        self._relogio = relogio
        self._senhas = senhas

    def executar(self, nome: str, login: str, senha: str) -> Funcionario:
        ctx = Contexto(instante=self._relogio.agora())
        login_normalizado = normalizar_login(login)
        senha_valida = validar_senha_nova(senha, login_normalizado)
        nome_valido = _nome_valido(nome)
        with self._fabrica() as uow:
            if uow.credenciais.existe_administrador_ativo_com_acesso():
                raise ErroDeDominio(
                    "Já existe um administrador ativo. Use a API para gerenciar acessos."
                )
            administrador = Funcionario(ctx.novo_id(), nome_valido, FuncaoFuncionario.ADMINISTRADOR)
            uow.funcionarios.adicionar(administrador)
            uow.credenciais.adicionar(
                Credencial(
                    administrador.id,
                    login_normalizado,
                    self._senhas.gerar_hash(senha_valida),
                    senha_alterada_em=ctx.instante,
                    criada_em=ctx.instante,
                )
            )
            uow.commit()
        return administrador


class RedefinirSenhaPeloOperador:
    """Recuperação quando ninguém consegue entrar: quem tem acesso ao servidor redefine a senha."""

    def __init__(
        self, fabrica: FabricaDeUnidadeDeTrabalho, relogio: Relogio, senhas: ServicoDeSenha
    ) -> None:
        self._fabrica = fabrica
        self._relogio = relogio
        self._senhas = senhas

    def executar(self, login: str, nova_senha: str) -> None:
        agora = self._relogio.agora()
        login_normalizado = normalizar_login(login)
        senha = validar_senha_nova(nova_senha, login_normalizado)
        with self._fabrica() as uow:
            credencial = uow.credenciais.obter_por_login(login_normalizado, bloquear=True)
            if credencial is None:
                raise NaoEncontrado("Login não encontrado.")
            uow.credenciais.salvar(credencial.com_nova_senha(self._senhas.gerar_hash(senha), agora))
            uow.commit()
