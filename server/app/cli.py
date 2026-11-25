"""Linha de comando do servidor (para quem tem acesso à máquina).

    python -m app.cli migrar                              # aplica as migrações (upgrade head)
    python -m app.cli criar-administrador --nome "Nome" --login admin
    python -m app.cli redefinir-senha --login admin
    python -m app.cli carregar-recursos-demonstracao      # áreas/vagas/docas/equipamentos de demo

Não existe usuário nem senha padrão: o primeiro administrador só nasce por aqui, com a senha
digitada duas vezes (sem eco) ou lida da entrada padrão (``--senha-stdin``, para automação). A
senha nunca é argumento de linha de comando (apareceria no histórico e na lista de processos).
Depois do primeiro administrador, o cadastro de funcionários é feito pela API (``/employees``).
"""

from __future__ import annotations

import argparse
import getpass
import sys
from collections.abc import Callable, Sequence

from app.application.acesso import CriarAdministradorInicial, RedefinirSenhaPeloOperador
from app.application.demonstracao import CarregarRecursosDeDemonstracao
from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho
from app.core.config import Settings, obter_settings
from app.core.tempo import Relogio, RelogioSistema
from app.domain.erros import ErroDeDominio, ErroDeValidacao, NaoEncontrado
from app.infrastructure.db.engine import criar_engine
from app.infrastructure.db.migracoes import atualizar
from app.infrastructure.db.uow import criar_fabrica_de_uow
from app.infrastructure.seguranca.senha import ServicoDeSenhaArgon2

SAIDA_OK, SAIDA_ERRO, SAIDA_USO = 0, 1, 2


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


def executar(
    argv: Sequence[str],
    *,
    fabrica: FabricaDeUnidadeDeTrabalho | None = None,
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
    for p in (criar, redefinir):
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
