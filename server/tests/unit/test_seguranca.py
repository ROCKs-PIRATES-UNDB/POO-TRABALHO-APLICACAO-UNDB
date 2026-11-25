"""D5-R · senha, token, login e política de senha (sem banco)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
import pytest
from argon2 import PasswordHasher

from app.application.autenticacao import (
    Credencial,
    exigir_ativo,
    normalizar_login,
    validar_senha_nova,
)
from app.application.erros import CredenciaisInvalidas, ErroDeAutenticacao
from app.domain.cadastro import Funcionario
from app.domain.erros import ErroDeValidacao
from app.domain.tipos import FuncaoFuncionario
from app.infrastructure.seguranca.senha import ServicoDeSenhaArgon2
from app.infrastructure.seguranca.token import ALGORITMO, EmissorDeTokenJwt

T0 = datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc)
SEGREDO = "x" * 40
BARATO = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)


class TestSenha:
    def test_hash_e_argon2id_com_sal_e_verifica(self):
        s = ServicoDeSenhaArgon2(BARATO)
        h1, h2 = s.gerar_hash("uma senha bem longa"), s.gerar_hash("uma senha bem longa")
        assert h1.startswith("$argon2id$") and h1 != h2  # sal aleatório
        assert s.verificar(h1, "uma senha bem longa")
        assert not s.verificar(h1, "uma senha bem longa ")
        assert not s.verificar(h1, "")

    def test_hash_corrompido_ou_de_outro_formato_nao_verifica_nem_estoura(self):
        s = ServicoDeSenhaArgon2(BARATO)
        for lixo in ("", "texto", "$argon2id$v=19$lixo", "$2b$12$abcdefghijklmnopqrstuv"):
            assert s.verificar(lixo, "qualquer") is False

    def test_padrao_de_producao_e_mais_forte_que_o_barato(self):
        padrao = ServicoDeSenhaArgon2()
        h = padrao.gerar_hash("uma senha bem longa")
        assert not padrao.precisa_de_novo_hash(h)
        assert padrao.precisa_de_novo_hash(
            ServicoDeSenhaArgon2(BARATO).gerar_hash("outra senha longa")
        )

    def test_hash_invalido_pede_novo_hash(self):
        assert ServicoDeSenhaArgon2(BARATO).precisa_de_novo_hash("lixo") is True


class TestToken:
    def _emissor(self, validade: timedelta = timedelta(hours=8)):
        return EmissorDeTokenJwt(SEGREDO, validade)

    def test_ida_e_volta(self):
        e, quem = self._emissor(), uuid4()
        emitido = e.emitir(quem, 123, T0)
        lido = e.ler(emitido.token)
        assert lido.funcionario_id == quem and lido.versao_da_senha == 123
        assert lido.emitido_em == T0 and lido.expira_em == T0 + timedelta(hours=8)
        assert emitido.expira_em == lido.expira_em

    def test_o_token_nao_leva_dado_pessoal_nem_senha(self):
        token = self._emissor().emitir(uuid4(), 1, T0).token
        claims = jwt.decode(token, options={"verify_signature": False})
        assert set(claims) == {"iss", "aud", "sub", "iat", "exp", "jti", "sv"}

    def test_chave_curta_nao_sobe(self):
        with pytest.raises(ValueError):
            EmissorDeTokenJwt("curta", timedelta(hours=1))

    def test_dois_tokens_tem_jti_diferente(self):
        e, quem = self._emissor(), uuid4()
        a = jwt.decode(e.emitir(quem, 1, T0).token, options={"verify_signature": False})
        b = jwt.decode(e.emitir(quem, 1, T0).token, options={"verify_signature": False})
        assert a["jti"] != b["jti"]

    def test_chave_diferente_e_recusada(self):
        token = self._emissor().emitir(uuid4(), 1, T0).token
        with pytest.raises(ErroDeAutenticacao):
            EmissorDeTokenJwt("y" * 40, timedelta(hours=8)).ler(token)

    @pytest.mark.parametrize("lixo", ["", "a.b.c", "abc", "a" * 10000, "..", "Bearer x"])
    def test_texto_qualquer_e_recusado_sem_excecao_estranha(self, lixo):
        with pytest.raises(ErroDeAutenticacao):
            self._emissor().ler(lixo)

    def test_alg_none_e_outros_algoritmos_sao_recusados(self):
        e = self._emissor()
        claims = jwt.decode(e.emitir(uuid4(), 1, T0).token, options={"verify_signature": False})
        sem = jwt.encode(claims, key="", algorithm="none")
        with pytest.raises(ErroDeAutenticacao):
            e.ler(sem)
        assert ALGORITMO == "HS256"
        with pytest.raises(ErroDeAutenticacao):
            e.ler(jwt.encode(claims, SEGREDO * 2, algorithm="HS512"))

    def test_sv_precisa_ser_inteiro(self):
        e = self._emissor()
        claims = jwt.decode(e.emitir(uuid4(), 1, T0).token, options={"verify_signature": False})
        for ruim in ("1", True, 1.5, None):
            with pytest.raises(ErroDeAutenticacao):
                e.ler(jwt.encode(claims | {"sv": ruim}, SEGREDO, algorithm="HS256"))

    def test_validade_nao_e_conferida_na_leitura(self):
        """Quem confere a validade é a aplicação, com o relógio injetado."""
        e = self._emissor(timedelta(seconds=1))
        assert e.ler(e.emitir(uuid4(), 1, T0 - timedelta(days=30)).token).expira_em < T0


class TestLoginESenha:
    @pytest.mark.parametrize("bom", ["rita", "  RITA ", "a.b-c_d@x", "abc", "x" * 64])
    def test_login_aceito_e_normalizado(self, bom):
        assert normalizar_login(bom) == bom.strip().lower()

    @pytest.mark.parametrize("ruim", ["", "  ", "ab", "x" * 65, "com espaço", "a;b", "á", None, 5])
    def test_login_recusado(self, ruim):
        with pytest.raises(ErroDeValidacao):
            normalizar_login(ruim)  # type: ignore[arg-type]

    def test_politica_de_senha(self):
        assert validar_senha_nova("doze caracteres") == "doze caracteres"
        for ruim in ("", " " * 20, "curta", "x" * 129, None):
            with pytest.raises(ErroDeValidacao):
                validar_senha_nova(ruim)  # type: ignore[arg-type]
        with pytest.raises(ErroDeValidacao, match="igual ao login"):
            validar_senha_nova("paulo.souza.1", "Paulo.Souza.1")

    def test_credenciais_invalidas_e_generica(self):
        erro = CredenciaisInvalidas()
        assert erro.codigo == "NAO_AUTENTICADO" and erro.mensagem == "Login ou senha inválidos."
        assert ErroDeAutenticacao().mensagem != erro.mensagem  # token ruim tem outra mensagem


class TestCredencial:
    def _c(self, **kw):
        base = dict(
            funcionario_id=uuid4(), login="rita", senha_hash="h", senha_alterada_em=T0, criada_em=T0
        )
        return Credencial(**(base | kw))

    def test_bloqueio_apos_o_limite_e_liberacao_pelo_tempo(self):
        c = self._c()
        for i in range(4):
            c = c.com_falha(T0, 5, 15)
            assert not c.bloqueada(T0) and c.falhas_consecutivas == i + 1
        c = c.com_falha(T0, 5, 15)
        assert c.bloqueada(T0) and c.falhas_consecutivas == 0
        assert c.bloqueada(T0 + timedelta(minutes=14, seconds=59))
        assert not c.bloqueada(T0 + timedelta(minutes=15))

    def test_nova_senha_muda_a_versao_e_limpa_o_bloqueio(self):
        c = self._c().com_falha(T0, 1, 15)
        assert c.bloqueada(T0)
        nova = c.com_nova_senha("h2", T0 + timedelta(seconds=1))
        assert nova.versao_da_senha() != c.versao_da_senha() and not nova.bloqueada(T0)
        assert nova.senha_hash == "h2" and nova.falhas_consecutivas == 0

    def test_versao_distingue_microssegundos(self):
        a = self._c(senha_alterada_em=T0)
        b = self._c(senha_alterada_em=T0 + timedelta(microseconds=1))
        assert a.versao_da_senha() != b.versao_da_senha()

    def test_inativo_nao_autentica(self):
        ativo = Funcionario(uuid4(), "A", FuncaoFuncionario.RECEPCAO)
        assert exigir_ativo(ativo) is ativo
        with pytest.raises(ErroDeAutenticacao):
            exigir_ativo(Funcionario(uuid4(), "B", FuncaoFuncionario.RECEPCAO, ativo=False))
