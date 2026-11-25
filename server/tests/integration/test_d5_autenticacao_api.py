"""D5-R · autenticação e autorização pela API, ponta a ponta sobre PostgreSQL (sem mocks de banco).

Cobre: login (ok, falha, bloqueio, mensagem única), 401 em todas as formas de token ruim (ausente,
malformado, assinatura errada, ``alg=none``, adulterado, vencido, emitido no futuro, outro
emissor/audiência), funcionário inativo, troca/redefinição de senha, matriz de permissão (403) e
o responsável sempre vindo do token.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from dataclasses import replace
from datetime import timedelta
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.tempo import RelogioFixo
from app.main import create_app
from tests.integration.apoio_b4 import consultar
from tests.integration.apoio_b5 import (
    LOGINS,
    SEGREDO,
    SENHA,
    SENHAS_DE_TESTE,
    app_com_acesso,
    credenciar,
    entrar,
    preparar,
    relogio,
)

BASE = "/api/v1/operations"
LOGIN = "/api/v1/auth/login"
ME = "/api/v1/auth/me"
CHEGADA = {
    "placa": "ABC1D23",
    "transportadora": "Rota Sul",
    "motorista": {"nome": "João Silva", "documento": "123.456.789-00"},
    "descricao_carga": "Soja a granel",
    "caracteristicas": ["comum"],
    "tipo": "descarga",
    "documentacao_regular": True,
    "exige_inspecao": False,
}
GENERICO = "Login ou senha inválidos."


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


def _b64(dado: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(dado).encode()).rstrip(b"=").decode()


def _token_valido(http: TestClient, login: str = "rita") -> str:
    return entrar(http, login)["Authorization"].removeprefix("Bearer ")


def _claims(token: str) -> dict:
    return jwt.decode(token, options={"verify_signature": False})


def _forjar(claims: dict, chave: str = SEGREDO, algoritmo: str = "HS256") -> str:
    return jwt.encode(claims, chave, algorithm=algoritmo)


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class TestLogin:
    def test_login_devolve_token_usuario_e_permissoes(self, http, terminal):
        r = http.post(LOGIN, json={"login": "rita", "senha": SENHA})
        assert r.status_code == 200
        corpo = r.json()
        assert corpo["token_type"] == "bearer" and corpo["access_token"]
        assert corpo["expires_in"] == 480 * 60
        assert corpo["usuario"]["id"] == str(terminal.recepcao.id)
        assert corpo["usuario"]["funcao"] == "RECEPCAO"
        assert "registrar_chegada" in corpo["usuario"]["permissoes"]
        assert "gerenciar_funcionarios" not in corpo["usuario"]["permissoes"]
        assert r.headers["Cache-Control"] == "no-store"
        texto = r.text.lower()
        assert "senha_hash" not in texto and "argon2" not in texto

    def test_permissoes_de_auth_me_sao_exatamente_as_da_matriz_para_cada_funcao(self, http):
        """O Front mostra só o que `/auth/me` lista: tem de ser a matriz, sem sobras (RF03)."""
        from app.domain.permissoes import POLITICA_VIGENTE
        from app.domain.tipos import FuncaoFuncionario as F

        por_papel = {
            "recepcao": F.RECEPCAO,
            "inspetor": F.INSPETOR,
            "operador": F.OPERADOR,
            "supervisor": F.SUPERVISOR,
            "administrador": F.ADMINISTRADOR,
        }
        iniciam = []
        for papel, funcao in por_papel.items():
            r = http.get(ME, headers=entrar(http, LOGINS[papel]))
            assert r.json()["funcao"] == funcao.value
            assert r.json()["permissoes"] == POLITICA_VIGENTE.acoes_da_funcao(funcao), papel
            if "iniciar_operacao" in r.json()["permissoes"]:
                iniciam.append(papel)
        assert iniciam == ["operador"]

    def test_login_ignora_caixa_e_espacos(self, http):
        assert http.post(LOGIN, json={"login": "  RITA ", "senha": SENHA}).status_code == 200

    def test_me_devolve_o_usuario_do_token(self, http, terminal):
        r = http.get(ME, headers=entrar(http, "adriano"))
        assert r.status_code == 200
        assert r.json()["id"] == str(terminal.administrador.id)
        assert "gerenciar_funcionarios" in r.json()["permissoes"]

    def test_falhas_tem_a_mesma_mensagem_e_o_mesmo_status(self, http, terminal, engine):
        # funcionário inativo com senha correta também recebe a mesma resposta
        with http.app.state.fabrica_de_uow() as uow:
            f = uow.funcionarios.obter(terminal.operador.id)
            uow.funcionarios.salvar(replace(f, ativo=False))
            uow.commit()
        respostas = [
            http.post(LOGIN, json={"login": "rita", "senha": "errada-errada-1"}),
            http.post(LOGIN, json={"login": "nao-existe", "senha": SENHA}),
            http.post(LOGIN, json={"login": "otavio", "senha": SENHA}),
            http.post(LOGIN, json={"login": "!!! inválido !!!", "senha": SENHA}),
        ]
        for r in respostas:
            assert r.status_code == 401, r.text
            assert r.json()["codigo"] == "NAO_AUTENTICADO"
            assert r.json()["detail"] == GENERICO
            assert r.headers["WWW-Authenticate"] == "Bearer"

    def test_bloqueio_apos_falhas_mesmo_com_senha_correta(self, http, relogio_fixo):
        for _ in range(5):
            assert (
                http.post(LOGIN, json={"login": "rita", "senha": "errada-errada-1"}).status_code
                == 401
            )
        r = http.post(LOGIN, json={"login": "rita", "senha": SENHA})
        assert r.status_code == 401 and r.json()["detail"] == GENERICO
        relogio_fixo.avancar(timedelta(minutes=16))
        assert http.post(LOGIN, json={"login": "rita", "senha": SENHA}).status_code == 200

    def test_sucesso_zera_o_contador_de_falhas(self, http):
        for _ in range(4):
            http.post(LOGIN, json={"login": "rita", "senha": "errada-errada-1"})
        assert http.post(LOGIN, json={"login": "rita", "senha": SENHA}).status_code == 200
        for _ in range(4):
            http.post(LOGIN, json={"login": "rita", "senha": "errada-errada-1"})
        assert http.post(LOGIN, json={"login": "rita", "senha": SENHA}).status_code == 200

    def test_corpo_invalido_e_422_e_senha_nao_aparece_na_resposta(self, http):
        r = http.post(LOGIN, json={"login": "rita", "senha": "x" * 300})
        assert r.status_code == 422
        assert "x" * 50 not in r.text
        assert http.post(LOGIN, json={"login": "rita"}).status_code == 422
        assert (
            http.post(LOGIN, json={"login": "rita", "senha": SENHA, "extra": 1}).status_code == 422
        )

    def test_hash_gravado_e_argon2id_e_nunca_a_senha(self, http, engine):
        linhas = consultar(engine, "SELECT senha_hash FROM credencial")
        assert linhas and all(h.startswith("$argon2id$") for (h,) in linhas)
        assert all(SENHA not in h for (h,) in linhas)


class TestToken401:
    ROTAS = [
        ("get", f"{BASE}/{uuid4()}"),
        ("post", BASE),
        ("get", ME),
        ("get", "/api/v1/employees"),
        ("post", "/api/v1/auth/change-password"),
    ]

    @pytest.mark.parametrize(("metodo", "url"), ROTAS)
    def test_sem_token_e_401_em_toda_rota_protegida(self, http, metodo, url):
        r = getattr(http, metodo)(url, **({"json": {}} if metodo == "post" else {}))
        assert r.status_code == 401
        assert r.json()["codigo"] == "NAO_AUTENTICADO"
        assert r.headers["WWW-Authenticate"] == "Bearer"

    def test_esquema_errado_cabecalho_vazio_ou_lixo(self, http):
        for cab in ("Basic abc", "Bearer", "Bearer ", "bearer", "Token xyz", ""):
            r = http.get(ME, headers={"Authorization": cab})
            assert r.status_code == 401, cab
        assert http.get(ME, headers=_bearer("isto.nao.e-um-jwt")).status_code == 401
        assert http.get(ME, headers=_bearer("a" * 5000)).status_code == 401

    def test_assinatura_com_outra_chave(self, http, terminal):
        valido = _claims(_token_valido(http))
        assert http.get(ME, headers=_bearer(_forjar(valido, chave="x" * 40))).status_code == 401

    def test_alg_none_e_recusado(self, http):
        valido = _claims(_token_valido(http))
        sem_assinatura = f"{_b64({'alg': 'none', 'typ': 'JWT'})}.{_b64(valido)}."
        assert http.get(ME, headers=_bearer(sem_assinatura)).status_code == 401

    def test_algoritmo_diferente_do_fixado_e_recusado(self, http):
        valido = _claims(_token_valido(http))
        # Assinado à mão (HMAC-SHA512 com a chave CERTA): o PyJWT avisa de chaves curtas para
        # HS512, e o teste precisa justamente da chave do servidor, então não passa por ele.
        corpo = f"{_b64({'alg': 'HS512', 'typ': 'JWT'})}.{_b64(valido)}"
        assinatura = hmac.new(SEGREDO.encode(), corpo.encode(), hashlib.sha512).digest()
        forjado = f"{corpo}.{base64.urlsafe_b64encode(assinatura).rstrip(b'=').decode()}"
        assert http.get(ME, headers=_bearer(forjado)).status_code == 401

    def test_payload_adulterado_para_outro_funcionario(self, http, terminal):
        token = _token_valido(http)
        cab, _, assinatura = token.split(".")
        claims = _claims(token) | {"sub": str(terminal.administrador.id)}
        adulterado = f"{cab}.{_b64(claims)}.{assinatura}"
        assert http.get(ME, headers=_bearer(adulterado)).status_code == 401

    def test_token_vencido(self, http, relogio_fixo):
        token = _token_valido(http)
        relogio_fixo.avancar(timedelta(minutes=481))
        assert http.get(ME, headers=_bearer(token)).status_code == 401

    def test_token_ainda_valido_um_minuto_antes_de_vencer(self, http, relogio_fixo):
        token = _token_valido(http)
        relogio_fixo.avancar(timedelta(minutes=479))
        assert http.get(ME, headers=_bearer(token)).status_code == 200

    def test_emitido_no_futuro(self, http, relogio_fixo):
        token = _token_valido(http)
        c = _claims(token)
        futuro = c | {"iat": c["iat"] + 7200, "exp": c["exp"] + 7200}
        assert http.get(ME, headers=_bearer(_forjar(futuro))).status_code == 401

    @pytest.mark.parametrize(
        "alteracao", [{"iss": "outro"}, {"aud": "outra"}, {"sv": 1}, {"sub": "nao-uuid"}]
    )
    def test_reivindicacoes_erradas(self, http, alteracao):
        c = _claims(_token_valido(http)) | alteracao
        assert http.get(ME, headers=_bearer(_forjar(c))).status_code == 401

    @pytest.mark.parametrize("faltando", ["iss", "aud", "sub", "iat", "exp", "sv", "jti"])
    def test_reivindicacao_ausente(self, http, faltando):
        c = _claims(_token_valido(http))
        c.pop(faltando)
        assert http.get(ME, headers=_bearer(_forjar(c))).status_code == 401

    def test_funcionario_inexistente_no_token(self, http):
        c = _claims(_token_valido(http)) | {"sub": str(uuid4())}
        assert http.get(ME, headers=_bearer(_forjar(c))).status_code == 401

    def test_o_responsavel_e_do_token_nunca_de_outro_lugar(self, http, terminal, engine):
        r = http.post(BASE, json=CHEGADA, headers=entrar(http, "rita"))
        assert r.status_code == 201, r.text
        quem = consultar(
            engine, "SELECT responsavel_id::text FROM historico_evento ORDER BY ordem LIMIT 1"
        )
        assert quem == [(str(terminal.recepcao.id),)]


class TestInativoESenha:
    def test_desativar_derruba_o_token_na_hora(self, http, terminal):
        recepcao = entrar(http, "rita")
        adm = entrar(http, "adriano")
        assert http.get(ME, headers=recepcao).status_code == 200
        r = http.patch(
            f"/api/v1/employees/{terminal.recepcao.id}", json={"ativo": False}, headers=adm
        )
        assert r.status_code == 200 and r.json()["ativo"] is False
        assert http.get(ME, headers=recepcao).status_code == 401
        assert http.post(LOGIN, json={"login": "rita", "senha": SENHA}).status_code == 401

    def test_reativar_nao_ressuscita_token_mas_permite_novo_login(self, http, terminal):
        adm = entrar(http, "adriano")
        http.patch(f"/api/v1/employees/{terminal.recepcao.id}", json={"ativo": False}, headers=adm)
        http.patch(f"/api/v1/employees/{terminal.recepcao.id}", json={"ativo": True}, headers=adm)
        assert http.post(LOGIN, json={"login": "rita", "senha": SENHA}).status_code == 200

    def test_trocar_a_propria_senha_invalida_o_token_antigo_e_devolve_novo(
        self, http, relogio_fixo
    ):
        antigo = entrar(http, "rita")
        nova = "outra-senha-bem-longa-9"
        r = http.post(
            "/api/v1/auth/change-password",
            json={"senha_atual": SENHA, "nova_senha": nova},
            headers=antigo,
        )
        assert r.status_code == 200, r.text
        assert http.get(ME, headers=antigo).status_code == 401
        assert http.get(ME, headers=_bearer(r.json()["access_token"])).status_code == 200
        assert http.post(LOGIN, json={"login": "rita", "senha": SENHA}).status_code == 401
        assert http.post(LOGIN, json={"login": "rita", "senha": nova}).status_code == 200

    def test_trocar_senha_exige_a_senha_atual(self, http):
        r = http.post(
            "/api/v1/auth/change-password",
            json={"senha_atual": "errada-errada-1", "nova_senha": "outra-senha-bem-longa-9"},
            headers=entrar(http, "rita"),
        )
        # 422 (e não 401): o Front não deve tratar "senha atual errada" como sessão expirada.
        assert r.status_code == 422
        assert r.json()["detail"] == "Senha atual incorreta."
        assert http.post(LOGIN, json={"login": "rita", "senha": SENHA}).status_code == 200

    @pytest.mark.parametrize("nova", ["curta", SENHA, "x" * 129])
    def test_senha_nova_fraca_ou_igual_e_recusada(self, http, nova):
        r = http.post(
            "/api/v1/auth/change-password",
            json={"senha_atual": SENHA, "nova_senha": nova},
            headers=entrar(http, "rita"),
        )
        assert r.status_code in (409, 422), r.text

    def test_admin_redefine_senha_de_outro_e_derruba_sessoes(self, http, terminal):
        recepcao = entrar(http, "rita")
        r = http.post(
            f"/api/v1/employees/{terminal.recepcao.id}/reset-password",
            json={"nova_senha": "senha-nova-redefinida-1"},
            headers=entrar(http, "adriano"),
        )
        assert r.status_code == 204
        assert http.get(ME, headers=recepcao).status_code == 401
        assert (
            http.post(LOGIN, json={"login": "rita", "senha": "senha-nova-redefinida-1"}).status_code
            == 200
        )


class TestMatrizDePermissao403:
    """A decisão é do servidor: a função errada recebe 403 mesmo autenticada e antes de qualquer
    efeito (nada gravado, nenhuma operação alterada)."""

    def test_so_a_administracao_gerencia_funcionarios(self, http):
        for login in ("rita", "iago", "otavio", "sonia"):
            h = entrar(http, login)
            assert http.get("/api/v1/employees", headers=h).status_code == 403, login
            r = http.post(
                "/api/v1/employees",
                json={
                    "nome": "Novo",
                    "funcao": "RECEPCAO",
                    "login": "novo",
                    "senha_inicial": "senha-inicial-longa-1",
                },
                headers=h,
            )
            assert r.status_code == 403, login
        assert http.get("/api/v1/employees", headers=entrar(http, "adriano")).status_code == 200

    def test_inspetor_e_operador_nao_registram_chegada(self, http, engine):
        for login in ("iago", "otavio"):
            r = http.post(BASE, json=CHEGADA, headers=entrar(http, login))
            assert r.status_code == 403
            assert r.json()["codigo"] == "PERMISSAO_NEGADA"
        assert consultar(engine, "SELECT count(*) FROM operacao") == [(0,)]

    def test_recepcao_nao_registra_inspecao_e_operacao_nao_muda(self, http, engine):
        recepcao = entrar(http, "rita")
        op = http.post(
            BASE,
            json=CHEGADA | {"documentacao_regular": False, "exige_inspecao": True},
            headers=recepcao,
        ).json()
        http.post(f"{BASE}/{op['id']}/documentation", json={"regular": True}, headers=recepcao)
        r = http.post(
            f"{BASE}/{op['id']}/inspections",
            json={"resultado": "ok", "aprovado": True},
            headers=recepcao,
        )
        assert r.status_code == 403
        assert consultar(engine, "SELECT estado::text FROM operacao") == [("AGUARDANDO_INSPECAO",)]
        assert consultar(engine, "SELECT count(*) FROM inspecao") == [(0,)]

    def test_inspetor_nao_valida_documentacao_nem_autoriza_entrada(self, http):
        op = http.post(
            BASE, json=CHEGADA | {"documentacao_regular": False}, headers=entrar(http, "rita")
        ).json()
        insp = entrar(http, "iago")
        assert (
            http.post(
                f"{BASE}/{op['id']}/documentation", json={"regular": True}, headers=insp
            ).status_code
            == 403
        )
        assert (
            http.post(
                f"{BASE}/{op['id']}/yard-entry", json={"vaga_id": str(uuid4())}, headers=insp
            ).status_code
            == 403
        )

    def test_supervisao_e_administracao_executam_a_triagem(self, http):
        for login in ("sonia", "adriano"):
            h = entrar(http, login)
            placa = "ABC1D23" if login == "sonia" else "XYZ9K88"
            doc = "111" if login == "sonia" else "222"
            r = http.post(
                BASE,
                json=CHEGADA | {"placa": placa, "motorista": {"nome": "M", "documento": doc}},
                headers=h,
            )
            assert r.status_code == 201, (login, r.text)

    def test_permissao_vem_antes_do_404(self, http):
        """Quem não pode também não descobre se a operação existe."""
        r = http.post(
            f"{BASE}/{uuid4()}/inspections",
            json={"resultado": "ok", "aprovado": True},
            headers=entrar(http, "rita"),
        )
        assert r.status_code == 403


class TestSemAutenticacaoConfigurada:
    def test_sem_chave_o_login_e_as_rotas_protegidas_respondem_503(self, fabrica, terminal):
        app = create_app(
            settings=Settings(_env_file=None, env="test"),
            relogio=relogio(),
            fabrica_de_uow=fabrica,
            servico_de_senha=SENHAS_DE_TESTE,
        )
        c = TestClient(app)
        r = c.post(LOGIN, json={"login": "rita", "senha": SENHA})
        assert r.status_code == 503
        assert r.json()["codigo"] == "AUTENTICACAO_NAO_CONFIGURADA"
        assert c.get(f"{BASE}/{uuid4()}", headers=_bearer("qualquer")).status_code == 503

    def test_chave_curta_impede_a_configuracao(self):
        with pytest.raises(ValueError):
            Settings(_env_file=None, env="test", auth_secret_key="curta")

    def test_health_continua_aberto(self, fabrica, terminal):
        app = create_app(
            settings=Settings(_env_file=None, env="test"),
            relogio=relogio(),
            fabrica_de_uow=fabrica,
        )
        assert TestClient(app).get("/api/v1/health").status_code == 200
