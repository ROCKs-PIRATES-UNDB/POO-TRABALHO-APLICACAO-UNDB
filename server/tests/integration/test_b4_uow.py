"""Unidade de trabalho: quem abre, confirma e encerra a transação."""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.application.erros import PlacaJaCadastrada, UnidadeDeTrabalhoEncerrada
from app.domain.cadastro import Caminhao, Transportadora
from app.domain.erros import NaoEncontrado
from app.infrastructure.db.engine import criar_fabrica_de_sessoes
from app.infrastructure.db.uow import UnidadeDeTrabalhoSqlAlchemy, criar_fabrica_de_uow
from tests.integration.apoio_b4 import consultar, pid_de


def _transportadora(nome="Rota Sul") -> Transportadora:
    return Transportadora(uuid4(), nome)


class TestConfirmarEDesfazer:
    def test_commit_torna_visivel_para_outra_conexao(self, fabrica, engine):
        with fabrica() as uow:
            uow.transportadoras.adicionar(_transportadora())
            assert consultar(engine, "SELECT count(*) FROM transportadora") == [(0,)]  # ainda não
            uow.commit()
        assert consultar(engine, "SELECT count(*) FROM transportadora") == [(1,)]

    def test_sair_sem_commit_desfaz(self, fabrica, engine):
        with fabrica() as uow:
            uow.transportadoras.adicionar(_transportadora())
        assert consultar(engine, "SELECT count(*) FROM transportadora") == [(0,)]

    def test_excecao_desfaz_e_nao_e_engolida(self, fabrica, engine):
        class Falha(Exception):
            pass

        with pytest.raises(Falha), fabrica() as uow:
            uow.transportadoras.adicionar(_transportadora())
            raise Falha
        assert consultar(engine, "SELECT count(*) FROM transportadora") == [(0,)]

    def test_rollback_explicito_desfaz_e_encerra(self, fabrica, engine):
        with fabrica() as uow:
            uow.transportadoras.adicionar(_transportadora())
            uow.rollback()
            with pytest.raises(UnidadeDeTrabalhoEncerrada):
                uow.transportadoras.adicionar(_transportadora())
        assert consultar(engine, "SELECT count(*) FROM transportadora") == [(0,)]

    def test_rollback_repetido_e_inofensivo(self, fabrica):
        with fabrica() as uow:
            uow.rollback()
            uow.rollback()

    def test_commit_confirma_so_o_que_veio_antes_dele(self, fabrica, engine):
        """Depois do commit a unidade está encerrada: não há uma segunda transação escondida."""
        with fabrica() as uow:
            uow.transportadoras.adicionar(_transportadora("antes"))
            uow.commit()
            with pytest.raises(UnidadeDeTrabalhoEncerrada):
                uow.transportadoras.adicionar(_transportadora("depois"))
        assert consultar(engine, "SELECT nome FROM transportadora") == [("antes",)]


class TestAtomicidade:
    def test_erro_no_meio_desfaz_tudo_o_que_veio_antes(self, fabrica, engine):
        t = _transportadora()
        with fabrica() as uow:
            uow.transportadoras.adicionar(t)
            uow.caminhoes.adicionar(Caminhao(uuid4(), "AAA1A11", t))
            uow.commit()
        outra = _transportadora("Outra")
        with fabrica() as uow, pytest.raises(PlacaJaCadastrada):
            uow.transportadoras.adicionar(outra)
            uow.caminhoes.adicionar(Caminhao(uuid4(), "AAA1A11", outra))  # placa repetida
            uow.commit()
        assert consultar(engine, "SELECT nome FROM transportadora") == [("Rota Sul",)]
        assert consultar(engine, "SELECT count(*) FROM caminhao") == [(1,)]

    def test_nao_ve_o_que_outra_unidade_ainda_nao_confirmou(self, fabrica):
        t = _transportadora()
        with fabrica() as a, fabrica() as b:
            a.transportadoras.adicionar(t)
            with pytest.raises(NaoEncontrado):
                b.transportadoras.obter(t.id)


class TestSessaoEncerrada:
    def test_nao_se_reutiliza_a_unidade(self, fabrica):
        uow = fabrica()
        with uow:
            pass
        with pytest.raises(UnidadeDeTrabalhoEncerrada), uow:
            pass

    def test_nao_se_reabre_depois_do_commit(self, fabrica):
        uow = fabrica()
        with uow:
            uow.commit()
        with pytest.raises(UnidadeDeTrabalhoEncerrada):
            uow.__enter__()

    def test_depois_de_sair_nada_funciona(self, fabrica):
        with fabrica() as uow:
            pass
        with pytest.raises(UnidadeDeTrabalhoEncerrada):
            uow.politica_fila.vigente()
        with pytest.raises(UnidadeDeTrabalhoEncerrada):
            uow.commit()

    def test_repositorio_antes_de_abrir(self, fabrica):
        uow = fabrica()
        with pytest.raises(UnidadeDeTrabalhoEncerrada, match="ainda não foi aberta"):
            uow.recursos.carregar()

    def test_commit_duas_vezes(self, fabrica):
        with fabrica() as uow:
            uow.commit()
            with pytest.raises(UnidadeDeTrabalhoEncerrada):
                uow.commit()

    def test_rollback_depois_de_commit_nao_finge_desfazer(self, fabrica):
        with fabrica() as uow:
            uow.commit()
            with pytest.raises(UnidadeDeTrabalhoEncerrada):
                uow.rollback()

    def test_cada_pedido_a_fabrica_traz_uma_unidade_e_uma_sessao_novas(self, fabrica):
        with fabrica() as a, fabrica() as b:
            assert a is not b and a._sessao is not b._sessao
            assert pid_de(a) != pid_de(b)

    def test_a_conexao_volta_ao_pool_em_todos_os_desfechos(self, fabrica, engine):
        base = engine.pool.checkedout()
        with fabrica() as uow:
            uow.commit()
        with fabrica():
            pass
        with pytest.raises(RuntimeError), fabrica():
            raise RuntimeError
        with fabrica() as uow:
            uow.rollback()
        assert engine.pool.checkedout() == base


class TestErrosDoBanco:
    def test_erro_inesperado_nao_e_traduzido_e_desfaz_tudo(self, fabrica, engine):
        """Uma queda de conexão não é regra de negócio: sobe como veio e a unidade se fecha."""
        uow = fabrica()
        with uow:
            uow.transportadoras.adicionar(_transportadora())
            pid = pid_de(uow)
            with engine.connect() as admin:
                admin.execute(text("SELECT pg_terminate_backend(:p)"), {"p": pid})
            with pytest.raises(DBAPIError):
                uow.commit()
            with pytest.raises(UnidadeDeTrabalhoEncerrada):
                uow.commit()
        assert consultar(engine, "SELECT count(*) FROM transportadora") == [(0,)]

    def test_depois_de_um_erro_de_persistencia_so_resta_desfazer(self, fabrica, engine):
        """Quem captura o erro e tenta seguir não consegue confirmar uma escrita pela metade."""
        t = _transportadora()
        with fabrica() as uow:
            uow.transportadoras.adicionar(t)
            uow.caminhoes.adicionar(Caminhao(uuid4(), "BBB2B22", t))
            uow.commit()
        with fabrica() as uow:
            uow.transportadoras.adicionar(_transportadora("Nova"))
            with pytest.raises(PlacaJaCadastrada):
                uow.caminhoes.adicionar(Caminhao(uuid4(), "BBB2B22", t))
            with pytest.raises(UnidadeDeTrabalhoEncerrada, match="só pode ser desfeita"):
                uow.transportadoras.adicionar(_transportadora("Outra"))
            with pytest.raises(UnidadeDeTrabalhoEncerrada, match="não pode ser confirmada"):
                uow.commit()
            with pytest.raises(UnidadeDeTrabalhoEncerrada):
                uow.commit()
        assert consultar(engine, "SELECT nome FROM transportadora") == [("Rota Sul",)]

    def test_recusa_de_entrada_nao_inutiliza_a_unidade(self, fabrica, engine):
        """Dado inválido (antes de qualquer escrita) não é falha de persistência."""
        from app.domain.erros import ErroDeValidacao
        from app.domain.fila import PoliticaFila
        from tests.integration.apoio_b4 import T0

        with fabrica() as uow:
            with pytest.raises(ErroDeValidacao):
                uow.politica_fila.definir(PoliticaFila(), T0.replace(tzinfo=None))
            uow.transportadoras.adicionar(_transportadora())
            uow.commit()
        assert consultar(engine, "SELECT count(*) FROM transportadora") == [(1,)]


class TestTempoMaximoDeEspera:
    def test_vale_so_dentro_da_transacao(self, engine):
        fabrica = criar_fabrica_de_uow(engine, tempo_maximo_de_espera_por_trava_ms=1234)
        with fabrica() as uow:
            dentro = uow._sessao.execute(text("SHOW lock_timeout")).scalar_one()
        assert dentro == "1234ms" or dentro == "1.234s"
        with engine.connect() as con:  # a conexão volta ao pool sem o ajuste
            assert con.execute(text("SHOW lock_timeout")).scalar_one() == "0"

    def test_pode_ser_desligado(self, engine):
        fabrica = criar_fabrica_de_uow(engine, tempo_maximo_de_espera_por_trava_ms=None)
        with fabrica() as uow:
            assert uow._sessao.execute(text("SHOW lock_timeout")).scalar_one() == "0"

    def test_padrao_e_de_cinco_segundos(self, engine):
        with criar_fabrica_de_uow(engine)() as uow:
            assert uow._sessao.execute(text("SHOW lock_timeout")).scalar_one() == "5s"

    def test_construcao_direta_com_a_fabrica_de_sessoes(self, engine):
        uow = UnidadeDeTrabalhoSqlAlchemy(criar_fabrica_de_sessoes(engine))
        with uow:
            uow.commit()
