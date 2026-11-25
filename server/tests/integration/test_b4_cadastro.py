"""Repositórios de cadastro: transportadora, motorista, caminhão e funcionário."""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.application.erros import PlacaJaCadastrada, ReferenciaInexistente
from app.domain.cadastro import Caminhao, Funcionario, Motorista, Transportadora
from app.domain.erros import NaoEncontrado
from app.domain.tipos import FuncaoFuncionario, TipoOperacao
from tests.integration.apoio_b4 import consultar


def _transportadora() -> Transportadora:
    return Transportadora(uuid4(), "Rota Sul")


class TestIdaEVolta:
    def test_transportadora(self, fabrica, engine):
        t = _transportadora()
        with fabrica() as uow:
            uow.transportadoras.adicionar(t)
            uow.commit()
        assert consultar(engine, "SELECT nome FROM transportadora") == [("Rota Sul",)]
        with fabrica() as uow:
            assert uow.transportadoras.obter(t.id) == t

    def test_motorista(self, fabrica, engine):
        m = Motorista(uuid4(), "Ana", "123.456.789-00")
        with fabrica() as uow:
            uow.motoristas.adicionar(m)
            uow.commit()
        # D4-M: o documento é guardado na forma de comparação (só letras e dígitos).
        assert consultar(engine, "SELECT documento FROM motorista") == [("12345678900",)]
        with fabrica() as uow:
            assert uow.motoristas.obter(m.id) == m

    def test_funcionario_com_habilitacoes(self, fabrica):
        f = Funcionario(
            uuid4(),
            "Otávio",
            FuncaoFuncionario.OPERADOR,
            frozenset({TipoOperacao.CARGA, TipoOperacao.DESCARGA}),
        )
        sem = Funcionario(uuid4(), "Rita", FuncaoFuncionario.RECEPCAO)
        with fabrica() as uow:
            uow.funcionarios.adicionar(f)
            uow.funcionarios.adicionar(sem)
            uow.commit()
        with fabrica() as uow:
            assert uow.funcionarios.obter(f.id) == f
            assert uow.funcionarios.obter(sem.id).habilitacoes == frozenset()

    def test_caminhao_traz_a_transportadora(self, fabrica):
        t = _transportadora()
        c = Caminhao(uuid4(), "abc1d23", t)  # o domínio normaliza para ABC1D23
        with fabrica() as uow:
            uow.transportadoras.adicionar(t)
            uow.caminhoes.adicionar(c)
            uow.commit()
        with fabrica() as uow:
            lido = uow.caminhoes.obter(c.id)
        assert lido == c and lido.placa == "ABC1D23" and lido.transportadora == t


class TestBuscaPorPlaca:
    def test_acha_com_espacos_e_minusculas(self, fabrica):
        t = _transportadora()
        c = Caminhao(uuid4(), "ABC1D23", t)
        with fabrica() as uow:
            uow.transportadoras.adicionar(t)
            uow.caminhoes.adicionar(c)
            uow.commit()
        with fabrica() as uow:
            assert uow.caminhoes.buscar_por_placa("  abc1d23 ") == c

    def test_devolve_none_quando_nao_ha(self, fabrica):
        with fabrica() as uow:
            assert uow.caminhoes.buscar_por_placa("ZZZ9Z99") is None

    def test_placa_com_e_sem_hifen_e_a_mesma_placa(self, fabrica):
        """B-13: a placa é guardada na forma canônica; ``ABC-1D23`` e ``ABC1D23`` se encontram."""
        t = _transportadora()
        with fabrica() as uow:
            uow.transportadoras.adicionar(t)
            uow.caminhoes.adicionar(Caminhao(uuid4(), "abc-1d23", t))
            uow.commit()
        with fabrica() as uow:
            assert uow.caminhoes.buscar_por_placa("ABC1D23") is not None
            assert uow.caminhoes.buscar_por_placa(" abc-1d23 ") is not None


class TestErros:
    @pytest.mark.parametrize(
        "obter",
        [
            lambda u, i: u.transportadoras.obter(i),
            lambda u, i: u.motoristas.obter(i),
            lambda u, i: u.caminhoes.obter(i),
            lambda u, i: u.funcionarios.obter(i),
        ],
        ids=["transportadora", "motorista", "caminhao", "funcionario"],
    )
    def test_obter_inexistente(self, fabrica, obter):
        with fabrica() as uow, pytest.raises(NaoEncontrado):
            obter(uow, uuid4())

    def test_placa_repetida_vira_erro_compreensivel(self, fabrica, engine):
        t = _transportadora()
        with fabrica() as uow:
            uow.transportadoras.adicionar(t)
            uow.caminhoes.adicionar(Caminhao(uuid4(), "ABC1D23", t))
            uow.commit()
        with fabrica() as uow, pytest.raises(PlacaJaCadastrada) as info:
            uow.caminhoes.adicionar(Caminhao(uuid4(), " abc1d23", t))
        erro = info.value
        assert erro.codigo == "PLACA_JA_CADASTRADA"
        # Nada de SQL nem nome interno na mensagem; o nome técnico fica só para o log.
        for proibido in ("uq_", "caminhao_placa", "INSERT", "violates", "constraint"):
            assert proibido not in str(erro)
        assert erro.restricao == "uq_caminhao_placa"
        assert consultar(engine, "SELECT count(*) FROM caminhao") == [(1,)]

    def test_transportadora_inexistente(self, fabrica):
        with fabrica() as uow, pytest.raises(ReferenciaInexistente) as info:
            uow.caminhoes.adicionar(Caminhao(uuid4(), "ABC1D23", _transportadora()))
        assert "transportadora" in str(info.value) and "fk_" not in str(info.value)

    def test_sem_commit_nada_fica(self, fabrica, engine):
        with fabrica() as uow:
            uow.transportadoras.adicionar(_transportadora())
        assert consultar(engine, "SELECT count(*) FROM transportadora") == [(0,)]
