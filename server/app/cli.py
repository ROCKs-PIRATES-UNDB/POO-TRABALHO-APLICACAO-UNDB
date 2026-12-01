"""Linha de comando do servidor (para quem tem acesso à máquina).

    python -m app.cli migrar                              # aplica as migrações (upgrade head)
    python -m app.cli criar-administrador --nome "Nome" --login admin
    python -m app.cli redefinir-senha --login admin
    python -m app.cli carregar-recursos-demonstracao      # áreas/vagas/docas/equipamentos de demo
    python -m app.cli carregar-demonstracao-completa --confirmo-ambiente-de-demonstracao \
        --senha-stdin                                     # terminal "vivo" para demonstração

Não existe usuário nem senha padrão: o primeiro administrador só nasce por aqui, com a senha
digitada duas vezes (sem eco) ou lida da entrada padrão (``--senha-stdin``, para automação). A
senha nunca é argumento de linha de comando (apareceria no histórico e na lista de processos).
Depois do primeiro administrador, o cadastro de funcionários é feito pela API (``/employees``).
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from collections.abc import Callable, Mapping, Sequence

from sqlalchemy import Engine

from app.application.acesso import CriarAdministradorInicial, RedefinirSenhaPeloOperador
from app.application.demonstracao import CarregarRecursosDeDemonstracao
from app.application.demonstracao_completa import (
    CarregarDemonstracaoCompleta,
    DemonstracaoRecusada,
    ErroDaDemonstracao,
    ResultadoDaDemonstracaoCompleta,
)
from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho
from app.core.config import Settings, obter_settings
from app.core.tempo import Relogio, RelogioSistema
from app.domain.erros import ErroDeDominio, ErroDeValidacao, NaoEncontrado
from app.infrastructure.db.engine import criar_engine
from app.infrastructure.db.migracoes import atualizar
from app.infrastructure.db.transacao_unica import transacao_unica
from app.infrastructure.db.uow import criar_fabrica_de_uow
from app.infrastructure.seguranca.senha import ServicoDeSenhaArgon2

SAIDA_OK, SAIDA_ERRO, SAIDA_USO = 0, 1, 2
VARIAVEL_DA_SENHA_DE_DEMONSTRACAO = "TERMINAL_DEMO_SENHA"


def _ler_senha(stdin_: bool, ler: Callable[[str], str]) -> str:
    if stdin_:
        senha = sys.stdin.readline().rstrip("\r\n")
        if not senha:
            raise ErroDeValidacao("Nenhuma senha recebida na entrada padrão.")
        return senha
    primeira = ler("Senha: ")
    if primeira != ler("Repita a senha: "):
        raise ErroDeValidacao("As senhas informadas são diferentes.")
    return primeira


def _ler_senha_da_demonstracao(
    stdin_: bool, ler: Callable[[str], str], ambiente: Mapping[str, str]
) -> str:
    """Prioridade: ``--senha-stdin`` > variável de ambiente > digitação sem eco (duas vezes).

    A senha nunca é argumento de linha de comando, nunca é impressa e vale para todos os
    funcionários de demonstração que têm acesso.
    """
    if stdin_:
        return _ler_senha(True, ler)
    da_variavel = ambiente.get(VARIAVEL_DA_SENHA_DE_DEMONSTRACAO, "")
    if da_variavel:
        return da_variavel
    return _ler_senha(False, ler)


def _imprimir_resultado_da_demonstracao(r: ResultadoDaDemonstracaoCompleta) -> None:
    if r.ja_carregada:
        print("A demonstração completa já está carregada. Nada foi alterado.")
    else:
        print("Demonstração completa carregada.")
    print(
        f"Funcionários: {r.funcionarios} (inclui administradores) · "
        f"áreas {r.areas}, vagas {r.vagas}, docas {r.docas}, equipamentos {r.equipamentos}"
    )
    print(
        f"Cadastros: {r.transportadoras} transportadoras, {r.motoristas} motoristas, "
        f"{r.caminhoes} caminhões"
    )
    print(
        f"Operações: {r.operacoes_ativas} ativas e {r.operacoes_historicas} históricas · "
        f"ocorrências {r.ocorrencias} ({r.ocorrencias_abertas} abertas) · "
        f"interrupções {r.interrupcoes}"
    )


def _carregar_demonstracao_completa(
    args: argparse.Namespace,
    *,
    engine: Engine,
    settings: Settings,
    relogio: Relogio,
    senhas: ServicoDeSenhaArgon2,
    ler_senha: Callable[[str], str],
    ambiente: Mapping[str, str],
) -> int:
    # As confirmações vêm ANTES de ler a senha ou abrir qualquer transação.
    if not args.confirmo_ambiente_de_demonstracao:
        print(
            "Recusado: confirme que o banco é dedicado à demonstração com "
            "--confirmo-ambiente-de-demonstracao. Nada foi gravado.",
            file=sys.stderr,
        )
        return SAIDA_USO
    senha = _ler_senha_da_demonstracao(args.senha_stdin, ler_senha, ambiente)
    try:
        with transacao_unica(engine) as transacao:
            caso = CarregarDemonstracaoCompleta(
                transacao.fabrica,
                relogio,
                senhas,
                ambiente=settings.env,
                confirmou_demonstracao=args.confirmo_ambiente_de_demonstracao,
                confirmou_producao=args.confirmo_producao_dedicada,
                fuso_do_terminal=settings.terminal_tz,
            )
            resultado = caso.executar(senha)
            if resultado.ja_carregada:
                transacao.desfazer()  # nada a gravar
            else:
                transacao.confirmar()
    except DemonstracaoRecusada as erro:
        print(f"Recusado: {erro}", file=sys.stderr)
        if erro.diagnostico is not None:
            print("Diagnóstico:", file=sys.stderr)
            for linha in erro.diagnostico.linhas():
                print(linha, file=sys.stderr)
        return SAIDA_ERRO
    except (ErroDaDemonstracao, ErroDeValidacao, ErroDeDominio, NaoEncontrado) as erro:
        print(f"Erro: {erro}\nA carga foi desfeita: nada foi gravado.", file=sys.stderr)
        return SAIDA_ERRO
    except Exception as erro:  # noqa: BLE001
        # Só o tipo: a mensagem de um erro do banco pode trazer parâmetros (inclusive o hash).
        print(
            f"Erro inesperado ({type(erro).__name__}) durante a carga. A carga foi desfeita: "
            "nada foi gravado. O banco foi migrado (python -m app.cli migrar)?",
            file=sys.stderr,
        )
        return SAIDA_ERRO
    _imprimir_resultado_da_demonstracao(resultado)
    return SAIDA_OK


def executar(
    argv: Sequence[str],
    *,
    fabrica: FabricaDeUnidadeDeTrabalho | None = None,
    engine: Engine | None = None,
    ambiente: Mapping[str, str] | None = None,
    settings: Settings | None = None,
    relogio: Relogio | None = None,
    senhas: ServicoDeSenhaArgon2 | None = None,
    ler_senha: Callable[[str], str] = getpass.getpass,
) -> int:
    analisador = argparse.ArgumentParser(prog="python -m app.cli", description=__doc__)
    comandos = analisador.add_subparsers(dest="comando", required=True)
    criar = comandos.add_parser("criar-administrador", help="cria o primeiro administrador")
    criar.add_argument("--nome", required=True)
    criar.add_argument("--login", required=True)
    redefinir = comandos.add_parser("redefinir-senha", help="redefine a senha de um login")
    redefinir.add_argument("--login", required=True)
    comandos.add_parser("migrar", help="aplica as migrações do banco (idempotente)")
    comandos.add_parser(
        "carregar-recursos-demonstracao",
        help="cria áreas, vagas, docas e equipamentos de DEMONSTRAÇÃO (idempotente, sem usuários)",
    )
    completa = comandos.add_parser(
        "carregar-demonstracao-completa",
        help="carrega funcionários, recursos, histórico e operações de DEMONSTRAÇÃO "
        "(só em banco dedicado; tudo ou nada)",
    )
    completa.add_argument(
        "--confirmo-ambiente-de-demonstracao",
        action="store_true",
        help="obrigatório: confirma que o banco é dedicado à demonstração",
    )
    completa.add_argument(
        "--confirmo-producao-dedicada",
        action="store_true",
        help="com ENV=production: confirma que este banco de produção é só da demonstração",
    )
    for p in (criar, redefinir, completa):
        p.add_argument(
            "--senha-stdin", action="store_true", help="lê a senha da entrada padrão (uma linha)"
        )
    args = analisador.parse_args(list(argv))

    if args.comando == "migrar":
        url = (settings or obter_settings()).database_url
        if not url:
            print("DATABASE_URL não está definida.", file=sys.stderr)
            return SAIDA_USO
        atualizar(url)
        print("Migrações aplicadas.")
        return SAIDA_OK

    if args.comando == "carregar-demonstracao-completa":
        configuracao = settings or obter_settings()
        proprio = engine is None
        if engine is None:
            if not configuracao.database_url:
                print("DATABASE_URL não está definida.", file=sys.stderr)
                return SAIDA_USO
            engine = criar_engine(configuracao.database_url)
        try:
            return _carregar_demonstracao_completa(
                args,
                engine=engine,
                settings=configuracao,
                relogio=relogio or RelogioSistema(),
                senhas=senhas or ServicoDeSenhaArgon2(),
                ler_senha=ler_senha,
                ambiente=os.environ if ambiente is None else ambiente,
            )
        finally:
            if proprio:
                engine.dispose()

    engine = None
    try:
        if fabrica is None:
            settings = settings or obter_settings()
            if not settings.database_url:
                print("DATABASE_URL não está definida.", file=sys.stderr)
                return SAIDA_USO
            engine = criar_engine(settings.database_url)
            fabrica = criar_fabrica_de_uow(engine)
        relogio = relogio or RelogioSistema()
        senhas = senhas or ServicoDeSenhaArgon2()
        if args.comando == "carregar-recursos-demonstracao":
            r = CarregarRecursosDeDemonstracao(fabrica, relogio).executar()
            print(
                f"Criados: {r.areas} áreas, {r.vagas} vagas, {r.docas} docas, "
                f"{r.equipamentos} equipamentos (os que já existiam foram mantidos)."
            )
            return SAIDA_OK
        senha = _ler_senha(args.senha_stdin, ler_senha)
        if args.comando == "criar-administrador":
            admin = CriarAdministradorInicial(fabrica, relogio, senhas).executar(
                args.nome, args.login, senha
            )
            print(f"Administrador criado: {admin.nome} (id {admin.id}).")
        else:
            RedefinirSenhaPeloOperador(fabrica, relogio, senhas).executar(args.login, senha)
            print("Senha redefinida. Os acessos anteriores deixam de valer.")
        return SAIDA_OK
    except (ErroDeValidacao, ErroDeDominio, NaoEncontrado) as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return SAIDA_ERRO
    finally:
        if engine is not None:
            engine.dispose()


def main() -> None:  # pragma: no cover - ponto de entrada do console
    raise SystemExit(executar(sys.argv[1:]))


if __name__ == "__main__":  # pragma: no cover
    main()
