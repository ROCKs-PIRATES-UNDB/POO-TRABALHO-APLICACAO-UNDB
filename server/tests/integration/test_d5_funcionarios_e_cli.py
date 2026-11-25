"""D5-R · gestão de funcionários, guardas do administrador, concorrência e linha de comando.

Tudo sobre PostgreSQL migrado. Os testes de concorrência usam threads reais e duas conexões.
"""

from __future__ import annotations

import threading
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import cli
from app.application.acesso import (
    ComandoAtualizarFuncionario,
    CriarAdministradorInicial,
    GerenciarFuncionarios,
)
from app.core.tempo import RelogioFixo
from app.domain.erros import ErroDeDominio, ErroDePermissao
from app.domain.tipos import FuncaoFuncionario
from tests.integration.apoio_b4 import consultar
from tests.integration.apoio_b5 import (
    LOGINS,
    SENHAS_DE_TESTE,
    app_com_acesso,
    credenciar,
    entrar,
    preparar,
    relogio,
)

EMP = "/api/v1/employees"
LOGIN = "/api/v1/auth/login"
NOVO = {
    "nome": "  Paulo   Souza ",
    "funcao": "OPERADOR",
    "habilitacoes": ["carga", "descarga"],
    "login": "Paulo.Souza",
    "senha_inicial": "senha-inicial-longa-1",
}


@pytest.fixture
def relogio_fixo() -> RelogioFixo:
    return relogio()


@pytest.fixture
def terminal(fabrica, relogio_fixo):
    t = preparar(fabrica)
    credenciar(fabrica, t, relogio_fixo)
    return t


@pytest.fixture
def http(fabrica, terminal, relogio_fixo) -> TestClient:
    return TestClient(app_com_acesso(fabrica, relogio_fixo))


@pytest.fixture
def adm(http) -> dict[str, str]:
    return entrar(http, LOGINS["administrador"])


class TestCadastroDeFuncionarios:
    def test_criar_funcionario_com_acesso_e_entrar_com_ele(self, http, adm, engine):
        r = http.post(EMP, json=NOVO, headers=adm)
        assert r.status_code == 201, r.text
        corpo = r.json()
        assert corpo["nome"] == "Paulo Souza" and corpo["ativo"] is True
        assert corpo["funcao"] == "OPERADOR" and set(corpo["habilitacoes"]) == {"carga", "descarga"}
        assert "senha" not in r.text.lower()
        sessao = http.post(LOGIN, json={"login": "PAULO.souza", "senha": NOVO["senha_inicial"]})
        assert sessao.status_code == 200
        assert sessao.json()["usuario"]["id"] == corpo["id"]
        assert consultar(engine, "SELECT login FROM credencial WHERE login = 'paulo.souza'")

    def test_login_duplicado_e_409_sem_vazar_sql(self, http, adm):
        r = http.post(EMP, json=NOVO | {"login": "RITA"}, headers=adm)
        assert r.status_code == 409
        assert "uq_" not in r.text and "psycopg" not in r.text.lower()

    @pytest.mark.parametrize(
        "alteracao",
        [
            {"senha_inicial": "curta"},
            {"login": ""},
            {"login": "com espaço"},
            {"nome": "   "},
            {"funcao": "CONFERENTE"},
            {"senha_inicial": "x" * 300},
        ],
    )
    def test_dados_invalidos_nao_criam_nada(self, http, adm, engine, alteracao):
        antes = consultar(engine, "SELECT count(*) FROM funcionario")
        r = http.post(EMP, json=NOVO | alteracao, headers=adm)
        assert r.status_code == 422, r.text
        assert "x" * 50 not in r.text
        assert consultar(engine, "SELECT count(*) FROM funcionario") == antes

    def test_senha_igual_ao_login_e_recusada(self, http, adm):
        r = http.post(
            EMP,
            json=NOVO | {"login": "paulo.souza.1", "senha_inicial": "paulo.souza.1"},
            headers=adm,
        )
        assert r.status_code == 422

    def test_listar_consultar_e_atualizar(self, http, adm, terminal):
        lista = http.get(EMP, headers=adm).json()
        assert len(lista) == 6 and {f["nome"] for f in lista} >= {"Rita", "Adriano"}
        alvo = f"{EMP}/{terminal.operador.id}"
        assert http.get(alvo, headers=adm).json()["nome"] == "Otávio"
        r = http.patch(alvo, json={"nome": "Otávio Lima", "habilitacoes": ["carga"]}, headers=adm)
        assert r.status_code == 200
        assert r.json()["nome"] == "Otávio Lima" and r.json()["habilitacoes"] == ["carga"]
        assert (
            http.get(f"{EMP}/{terminal.operador.id.__class__(int=1)}", headers=adm).status_code
            == 404
        )

    def test_patch_vazio_ou_com_campo_desconhecido_e_422(self, http, adm, terminal):
        alvo = f"{EMP}/{terminal.operador.id}"
        assert http.patch(alvo, json={}, headers=adm).status_code == 422
        assert http.patch(alvo, json={"login": "x"}, headers=adm).status_code == 422

    def test_criar_acesso_para_quem_ja_tem_e_409(self, http, adm, terminal):
        r = http.post(
            f"{EMP}/{terminal.recepcao.id}/access",
            json={"login": "outro", "senha": "outra-senha-longa-1"},
            headers=adm,
        )
        assert r.status_code == 409

    def test_criar_acesso_para_funcionario_cadastrado_sem_credencial(self, http, adm, fabrica):
        from app.domain.cadastro import Funcionario

        sem_acesso = Funcionario(uuid4(), "Sem Acesso", FuncaoFuncionario.INSPETOR)
        with fabrica() as uow:
            uow.funcionarios.adicionar(sem_acesso)
            uow.commit()
        r = http.post(
            f"{EMP}/{sem_acesso.id}/access",
            json={"login": "sem.acesso", "senha": "senha-longa-nova-1"},
            headers=adm,
        )
        assert r.status_code == 204
        assert (
            http.post(
                LOGIN, json={"login": "sem.acesso", "senha": "senha-longa-nova-1"}
            ).status_code
            == 200
        )

    def test_resposta_nunca_traz_hash_nem_login_na_lista(self, http, adm):
        texto = http.get(EMP, headers=adm).text.lower()
        for proibido in ("argon2", "senha_hash", "$"):
            assert proibido not in texto


class TestGuardasDoAdministrador:
    def test_administrador_nao_desativa_nem_rebaixa_a_si_mesmo(self, http, adm, terminal):
        eu = f"{EMP}/{terminal.administrador.id}"
        for corpo in ({"ativo": False}, {"funcao": "SUPERVISOR"}):
            r = http.patch(eu, json=corpo, headers=adm)
            assert r.status_code == 409, corpo
            assert "próprio" in r.json()["detail"]
        assert http.get("/api/v1/auth/me", headers=adm).status_code == 200

    def test_ultimo_administrador_ativo_nao_some(self, http, adm, terminal):
        """Com dois administradores, um desativa o outro; o que sobrou não pode ser tirado."""
        segundo = http.post(
            EMP, json=NOVO | {"funcao": "ADMINISTRADOR", "habilitacoes": []}, headers=adm
        ).json()
        h2 = entrar(http, "paulo.souza", NOVO["senha_inicial"])
        # o segundo desativa o primeiro (permitido: sobra ele)
        r = http.patch(f"{EMP}/{terminal.administrador.id}", json={"ativo": False}, headers=h2)
        assert r.status_code == 200
        # o primeiro já está inativo: o token dele morreu na hora
        assert http.get("/api/v1/auth/me", headers=adm).status_code == 401
        # o segundo é o último: nem ele mesmo (própria conta) nem ninguém o remove
        r = http.patch(f"{EMP}/{segundo['id']}", json={"ativo": False}, headers=h2)
        assert r.status_code == 409

    def test_nao_gerente_nao_altera_nada(self, http, terminal, engine):
        h = entrar(http, "sonia")  # supervisora não gerencia funcionários
        antes = consultar(
            engine, "SELECT id::text, funcao::text, ativo FROM funcionario ORDER BY id"
        )
        for r in (
            http.patch(
                f"{EMP}/{terminal.recepcao.id}", json={"funcao": "ADMINISTRADOR"}, headers=h
            ),
            http.post(
                f"{EMP}/{terminal.recepcao.id}/reset-password",
                json={"nova_senha": "x" * 14},
                headers=h,
            ),
            http.post(
                f"{EMP}/{terminal.recepcao.id}/access",
                json={"login": "z", "senha": "x" * 14},
                headers=h,
            ),
        ):
            assert r.status_code == 403
        assert (
            consultar(engine, "SELECT id::text, funcao::text, ativo FROM funcionario ORDER BY id")
            == antes
        )


class TestConcorrencia:
    def test_dois_administradores_se_desativando_ao_mesmo_tempo_nao_zeram_a_administracao(
        self, fabrica, relogio_fixo, terminal
    ):
        """A e B são os únicos administradores e cada um tenta desativar o outro, ao mesmo tempo.
        A trava dos administradores ativos serializa: exatamente um consegue, e sobra um ativo."""
        servico = GerenciarFuncionarios(fabrica, relogio_fixo, SENHAS_DE_TESTE)
        from app.application.acesso import ComandoCriarFuncionario

        b = servico.criar(
            terminal.administrador.id,
            ComandoCriarFuncionario(
                "Beto", FuncaoFuncionario.ADMINISTRADOR, [], "beto", "senha-do-beto-123"
            ),
        )
        a = terminal.administrador
        barreira = threading.Barrier(2)
        resultados: list[object] = []

        def desativar(quem, alvo):
            barreira.wait()
            try:
                servico.atualizar(quem.id, ComandoAtualizarFuncionario(alvo.id, ativo=False))
                resultados.append("ok")
            except ErroDeDominio as erro:
                resultados.append(erro)
            except ErroDePermissao as erro:  # o outro já o desativou antes de ele conferir
                resultados.append(erro)

        fios = [
            threading.Thread(target=desativar, args=(a, b)),
            threading.Thread(target=desativar, args=(b, a)),
        ]
        [f.start() for f in fios]
        [f.join(30) for f in fios]
        assert resultados.count("ok") == 1, resultados
        with fabrica() as uow:
            assert uow.funcionarios.contar_administradores_ativos() == 1

    def test_dois_bootstraps_simultaneos_criam_um_administrador_so(self, fabrica, relogio_fixo):
        caso = CriarAdministradorInicial(fabrica, relogio_fixo, SENHAS_DE_TESTE)
        barreira = threading.Barrier(2)
        resultados: list[object] = []

        def criar(login: str):
            barreira.wait()
            try:
                resultados.append(caso.executar("Chefe", login, "senha-longa-do-chefe-1"))
            except ErroDeDominio as erro:
                resultados.append(erro)

        fios = [threading.Thread(target=criar, args=(n,)) for n in ("chefe1", "chefe2")]
        [f.start() for f in fios]
        [f.join(30) for f in fios]
        criados = [r for r in resultados if not isinstance(r, Exception)]
        assert len(criados) == 1, resultados
        with fabrica() as uow:
            assert uow.funcionarios.contar_administradores_ativos() == 1


class TestBootstrapECli:
    def test_cli_cria_o_primeiro_administrador_e_ele_consegue_entrar(
        self, fabrica, relogio_fixo, capsys
    ):
        senhas = iter(["senha-forte-do-admin-1", "senha-forte-do-admin-1"])
        codigo = cli.executar(
            ["criar-administrador", "--nome", "Admin Geral", "--login", "Admin"],
            fabrica=fabrica,
            relogio=relogio_fixo,
            senhas=SENHAS_DE_TESTE,
            ler_senha=lambda _: next(senhas),
        )
        assert codigo == 0
        saida = capsys.readouterr()
        assert "senha-forte" not in saida.out + saida.err
        http = TestClient(app_com_acesso(fabrica, relogio_fixo))
        r = http.post(LOGIN, json={"login": "admin", "senha": "senha-forte-do-admin-1"})
        assert r.status_code == 200 and r.json()["usuario"]["funcao"] == "ADMINISTRADOR"

    def test_cli_recusa_um_segundo_administrador(self, fabrica, relogio_fixo, terminal, capsys):
        senhas = iter(["senha-forte-do-admin-1"] * 2)
        codigo = cli.executar(
            ["criar-administrador", "--nome", "Outro", "--login", "outro"],
            fabrica=fabrica,
            relogio=relogio_fixo,
            senhas=SENHAS_DE_TESTE,
            ler_senha=lambda _: next(senhas),
        )
        assert codigo == 1
        assert "Já existe um administrador ativo" in capsys.readouterr().err

    def test_cli_recusa_senha_fraca_e_senhas_diferentes(self, fabrica, relogio_fixo, capsys):
        for digitadas in (["curta", "curta"], ["senha-forte-do-admin-1", "senha-forte-do-admin-2"]):
            it = iter(digitadas)
            codigo = cli.executar(
                ["criar-administrador", "--nome", "A", "--login", "adm"],
                fabrica=fabrica,
                relogio=relogio_fixo,
                senhas=SENHAS_DE_TESTE,
                ler_senha=lambda _, it=it: next(it),
            )
            assert codigo == 1
        with fabrica() as uow:
            assert uow.funcionarios.contar_administradores_ativos() == 0

    def test_cli_redefine_senha_e_invalida_o_token_anterior(
        self, fabrica, relogio_fixo, terminal, capsys
    ):
        http = TestClient(app_com_acesso(fabrica, relogio_fixo))
        antigo = entrar(http, "rita")
        senhas = iter(["senha-redefinida-pela-cli-1"] * 2)
        relogio_fixo.avancar(timedelta(seconds=5))
        assert (
            cli.executar(
                ["redefinir-senha", "--login", "rita"],
                fabrica=fabrica,
                relogio=relogio_fixo,
                senhas=SENHAS_DE_TESTE,
                ler_senha=lambda _: next(senhas),
            )
            == 0
        )
        assert http.get("/api/v1/auth/me", headers=antigo).status_code == 401
        assert (
            http.post(
                LOGIN, json={"login": "rita", "senha": "senha-redefinida-pela-cli-1"}
            ).status_code
            == 200
        )

    def test_cli_login_inexistente_e_erro_claro(self, fabrica, relogio_fixo, terminal, capsys):
        senhas = iter(["senha-redefinida-pela-cli-1"] * 2)
        codigo = cli.executar(
            ["redefinir-senha", "--login", "ninguem"],
            fabrica=fabrica,
            relogio=relogio_fixo,
            senhas=SENHAS_DE_TESTE,
            ler_senha=lambda _: next(senhas),
        )
        assert codigo == 1

    def test_cli_senha_pela_entrada_padrao(self, fabrica, relogio_fixo, monkeypatch):
        import io

        monkeypatch.setattr("sys.stdin", io.StringIO("senha-via-stdin-123456\n"))
        codigo = cli.executar(
            ["criar-administrador", "--nome", "Via Stdin", "--login", "stdin", "--senha-stdin"],
            fabrica=fabrica,
            relogio=relogio_fixo,
            senhas=SENHAS_DE_TESTE,
        )
        assert codigo == 0

    def test_cli_sem_database_url_falha_sem_conectar(self, settings, capsys):
        assert (
            cli.executar(["redefinir-senha", "--login", "x", "--senha-stdin"], settings=settings)
            == 2
        )

    def test_nao_existe_credencial_padrao_em_banco_vazio(self, fabrica, relogio_fixo):
        with fabrica() as uow:
            assert uow.funcionarios.contar_administradores_ativos() == 0
        http = TestClient(app_com_acesso(fabrica, relogio_fixo))
        for login in ("admin", "administrador", "root", "adriano"):
            for senha in ("admin", "admin123456789", "password1234"):
                assert http.post(LOGIN, json={"login": login, "senha": senha}).status_code == 401
