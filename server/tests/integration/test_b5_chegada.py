"""B5 · registro de chegada, no PostgreSQL real."""

from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

import pytest

from app.application.casos_de_uso import (
    ConsultarOperacao,
    DadosDoMotorista,
    RegistrarChegada,
)
from app.application.erros import ErroDeInvariante
from app.domain.cadastro import Caminhao, Transportadora
from app.domain.erros import ErroDeDominio, ErroDeValidacao, NaoEncontrado
from app.domain.tipos import CaracteristicaCarga as C
from app.domain.tipos import EstadoCaminhao as E
from app.domain.tipos import TipoEvento
from app.domain.triagem import ServicoDeTriagem
from tests.integration.apoio_b4 import consultar, montar_terminal
from tests.integration.apoio_b5 import comando_chegada, contar, preparar, relogio
from tests.unit.domain.fabrica import corromper


def _caso(fabrica, **kw):
    return RegistrarChegada(fabrica, relogio(), **kw)


def _tabelas_de_chegada(engine) -> dict[str, int]:
    return {
        tabela: contar(engine, tabela)
        for tabela in ("operacao", "caminhao", "transportadora", "motorista", "historico_evento")
    }


class TestChegadaValida:
    def test_caminhao_novo_grava_tudo_e_comeca_aguardando_entrada(self, fabrica, engine):
        t = preparar(fabrica)
        resultado = _caso(fabrica).executar(comando_chegada(t))

        op = resultado.visao.operacao
        assert resultado.caminhao_ja_cadastrado is False
        assert op.estado is E.AGUARDANDO_ENTRADA
        assert resultado.visao.vaga is None
        assert _tabelas_de_chegada(engine) == {
            "operacao": 1,
            "caminhao": 1,
            "transportadora": 1,
            "motorista": 1,
            "historico_evento": 1,
        }
        (linha,) = consultar(
            engine,
            "SELECT o.estado::text, o.versao, c.placa, tr.nome, m.nome, m.documento,"
            " o.descricao_carga, o.tipo::text, o.documentacao_regular, o.exige_inspecao,"
            " o.responsavel_id FROM operacao o JOIN caminhao c ON c.id = o.caminhao_id"
            " JOIN transportadora tr ON tr.id = c.transportadora_id"
            " JOIN motorista m ON m.id = o.motorista_id",
        )
        assert linha == (
            "AGUARDANDO_ENTRADA",
            1,
            "ABC1D23",
            "Rota Sul",
            "João Silva",
            "12345678900",  # D4-M: documento na forma canônica
            "Soja a granel",
            "DESCARGA",
            True,
            False,
            t.recepcao.id,
        )

    def test_a_chegada_fica_no_historico_com_o_responsavel_e_o_instante_do_relogio(
        self, fabrica, engine
    ):
        t = preparar(fabrica)
        relogio_fixo = relogio(150)
        RegistrarChegada(fabrica, relogio_fixo).executar(comando_chegada(t))

        (evento,) = consultar(
            engine, "SELECT tipo::text, responsavel_id, ocorrido_em FROM historico_evento"
        )
        assert evento == (TipoEvento.CHEGADA.name, t.recepcao.id, relogio_fixo.agora())
        (chegada_em,) = consultar(engine, "SELECT chegada_em FROM operacao")[0]
        assert chegada_em == relogio_fixo.agora()

    def test_reabrindo_os_dados_sao_os_mesmos(self, fabrica):
        t = preparar(fabrica)
        criado = _caso(fabrica).executar(comando_chegada(t)).visao.operacao

        lido = ConsultarOperacao(fabrica).executar(criado.id).operacao

        assert lido == criado
        assert lido.motorista.nome == "João Silva"
        assert lido.caminhao.transportadora.nome == "Rota Sul"
        assert lido.carga.caracteristicas == frozenset({C.COMUM})

    @pytest.mark.parametrize(
        ("regular", "exige_inspecao", "esperado"),
        [
            (False, False, E.AGUARDANDO_DOCUMENTACAO),
            (False, True, E.AGUARDANDO_DOCUMENTACAO),
            (True, True, E.AGUARDANDO_INSPECAO),
            (True, False, E.AGUARDANDO_ENTRADA),
        ],
    )
    def test_a_etapa_inicial_e_a_que_o_dominio_define(
        self, fabrica, engine, regular, exige_inspecao, esperado
    ):
        t = preparar(fabrica)
        resultado = _caso(fabrica).executar(
            comando_chegada(t, documentacao_regular=regular, exige_inspecao=exige_inspecao)
        )
        assert resultado.visao.operacao.estado is esperado
        assert consultar(engine, "SELECT estado::text FROM operacao") == [(esperado.name,)]


class TestCaminhaoPelaPlaca:
    def test_placa_e_normalizada_ao_cadastrar(self, fabrica, engine):
        t = preparar(fabrica)
        _caso(fabrica).executar(comando_chegada(t, placa="  abc1d23 "))
        assert consultar(engine, "SELECT placa FROM caminhao") == [("ABC1D23",)]

    def test_caminhao_ja_cadastrado_e_reaproveitado_sem_duplicar(self, fabrica, engine):
        t = preparar(fabrica)
        transportadora = Transportadora(uuid4(), "Cadastrada Antes")
        caminhao = Caminhao(uuid4(), "ABC1D23", transportadora)
        with fabrica() as uow:
            uow.transportadoras.adicionar(transportadora)
            uow.caminhoes.adicionar(caminhao)
            uow.commit()

        # A placa chega com outra grafia. D3-T: o cadastro do caminhão não muda, mas a
        # transportadora informada NÃO é descartada: fica na operação.
        resultado = _caso(fabrica).executar(
            comando_chegada(t, placa=" abc-1d23", transportadora="Outra Qualquer")
        )

        assert resultado.caminhao_ja_cadastrado is True
        assert resultado.transportadora_difere_do_cadastro is True
        assert resultado.visao.operacao.caminhao.id == caminhao.id
        assert resultado.visao.operacao.caminhao.transportadora.nome == "Cadastrada Antes"
        assert resultado.visao.operacao.transportadora.nome == "Outra Qualquer"
        assert contar(engine, "caminhao") == 1
        assert contar(engine, "transportadora") == 2  # a cadastrada antes e a da viagem
        assert contar(engine, "operacao") == 1

    def test_depois_de_finalizada_a_operacao_o_mesmo_caminhao_chega_de_novo(self, fabrica, engine):
        t = montar_terminal()
        # Operação anterior do mesmo caminhão, já FINALIZADA (D7.3: só uma ATIVA por caminhão).
        anterior = t.levar_a(t.chegar(placa="ABC1D23"), E.FINALIZADO)
        preparar(fabrica, t)

        resultado = _caso(fabrica).executar(comando_chegada(t, placa="abc1d23"))

        assert resultado.caminhao_ja_cadastrado is True
        assert resultado.visao.operacao.id != anterior.id
        assert contar(engine, "caminhao") == 1
        assert contar(engine, "operacao") == 2
        assert contar(engine, "operacao", "estado <> 'FINALIZADO'") == 1


class TestMotoristaPertenceAOperacao:
    def test_cada_chegada_leva_o_motorista_informado(self, fabrica, engine):
        t = montar_terminal()
        t.levar_a(t.chegar(placa="ABC1D23"), E.FINALIZADO)
        preparar(fabrica, t)

        nova = _caso(fabrica).executar(
            comando_chegada(t, motorista=DadosDoMotorista("Maria Souza", "987"))
        )

        motoristas = consultar(
            engine,
            "SELECT o.id, m.nome FROM operacao o JOIN motorista m ON m.id = o.motorista_id",
        )
        por_operacao = {operacao_id: nome for operacao_id, nome in motoristas}
        assert por_operacao[nova.visao.operacao.id] == "Maria Souza"
        assert len(por_operacao) == 2 and len(set(por_operacao.values())) == 2
        # O caminhão não guarda motorista (D7.1): a coluna nem existe na tabela.
        colunas = consultar(
            engine,
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'caminhao'",
        )
        assert ("motorista_id",) not in colunas


class TestOperacaoAtivaDuplicada:
    @pytest.mark.parametrize("estado", [E.AGUARDANDO_ENTRADA, E.NO_PATIO, E.AGUARDANDO_LIBERACAO])
    def test_segunda_chegada_com_operacao_ativa_e_recusada_sem_gravar_nada(
        self, fabrica, engine, estado
    ):
        t = montar_terminal()
        t.levar_a(t.chegar(placa="ABC1D23"), estado)
        preparar(fabrica, t)
        antes = _tabelas_de_chegada(engine)

        with pytest.raises(ErroDeDominio, match="já possui uma operação ativa"):
            _caso(fabrica).executar(comando_chegada(t, placa="abc1d23"))

        assert _tabelas_de_chegada(engine) == antes  # nem motorista nem evento ficaram


class TestRecusasSemEfeito:
    @pytest.mark.parametrize(
        ("alteracao", "erro"),
        [
            ({"placa": "   "}, ErroDeValidacao),
            ({"transportadora": "  "}, ErroDeValidacao),
            ({"motorista": DadosDoMotorista("  ", "123")}, ErroDeValidacao),
            ({"motorista": DadosDoMotorista("João", " ")}, ErroDeValidacao),
            ({"descricao_carga": " "}, ErroDeValidacao),
            ({"caracteristicas": []}, ErroDeValidacao),
            ({"caracteristicas": [C.COMUM, C.FRAGIL]}, ErroDeValidacao),
            ({"responsavel_id": uuid4()}, NaoEncontrado),
        ],
        ids=[
            "placa em branco",
            "transportadora em branco",
            "motorista sem nome",
            "motorista sem documento",
            "carga sem descricao",
            "carga sem caracteristica",
            "carga comum combinada",
            "responsavel inexistente",
        ],
    )
    def test_dado_invalido_nao_grava_nada(self, fabrica, engine, alteracao, erro):
        t = preparar(fabrica)
        antes = _tabelas_de_chegada(engine)

        with pytest.raises(erro):
            _caso(fabrica).executar(comando_chegada(t, **alteracao))

        assert _tabelas_de_chegada(engine) == antes


class TestRollbackEInvariantes:
    def test_invariante_violada_desfaz_tudo_inclusive_o_cadastro_novo(self, fabrica, engine):
        class TriagemComDefeito(ServicoDeTriagem):
            """Simula um caminho que entregou a operação já no pátio, sem vaga."""

            def criar_operacao(self, *args, **kwargs):
                operacao = super().criar_operacao(*args, **kwargs)
                corromper(operacao, estado=E.NO_PATIO)
                return operacao

        t = preparar(fabrica)
        antes = _tabelas_de_chegada(engine)

        with pytest.raises(ErroDeInvariante) as info:
            _caso(fabrica, triagem=TriagemComDefeito()).executar(comando_chegada(t))

        assert "VAGA_AUSENTE" in {v.codigo for v in info.value.violacoes}
        assert _tabelas_de_chegada(engine) == antes  # caminhão, transportadora e motorista novos
        # ... e o terminal continua aceitando chegadas.
        _caso(fabrica).executar(comando_chegada(t))
        assert contar(engine, "operacao") == 1

    def test_erro_do_banco_no_meio_desfaz_o_que_ja_foi_gravado(self, fabrica, engine):
        t = preparar(fabrica)
        # Motorista com id repetido: a PK recusa depois de caminhão e transportadora já gravados.
        repetido = {"n": 0}

        class UowQueRepeteOMotorista:
            def __init__(self, uow):
                self._uow = uow

            def __enter__(self):
                self._uow.__enter__()
                return self

            def __exit__(self, *args):
                return self._uow.__exit__(*args)

            def __getattr__(self, nome):
                return getattr(self._uow, nome)

            @property
            def motoristas(self):
                outer = self

                class Repo:
                    def __getattr__(self, nome):  # busca por documento etc.: do repositório real
                        return getattr(outer._uow.motoristas, nome)

                    def adicionar(self, motorista):
                        outer._uow.motoristas.adicionar(motorista)
                        repetido["n"] += 1
                        outer._uow.motoristas.adicionar(motorista)  # mesma PK: o banco recusa

                return Repo()

        antes = _tabelas_de_chegada(engine)
        with pytest.raises(Exception) as info:  # noqa: PT011 - a classe exata é de persistência
            RegistrarChegada(lambda: UowQueRepeteOMotorista(fabrica()), relogio()).executar(
                comando_chegada(t)
            )

        assert repetido["n"] == 1
        assert type(info.value).__module__.startswith("app.application.erros")
        assert _tabelas_de_chegada(engine) == antes


def test_chegada_com_responsavel_diferente_grava_o_responsavel_informado(fabrica, engine):
    t = preparar(fabrica)
    _caso(fabrica).executar(replace(comando_chegada(t), responsavel_id=t.supervisor.id))
    assert consultar(engine, "SELECT responsavel_id FROM operacao") == [(t.supervisor.id,)]
