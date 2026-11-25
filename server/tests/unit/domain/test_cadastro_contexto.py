"""Cadastro (motorista, caminhão, carga, funcionário), contexto e recursos básicos."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.domain.cadastro import (
    Caminhao,
    Carga,
    Funcionario,
    Motorista,
    Transportadora,
    normalizar_placa,
)
from app.domain.contexto import Contexto
from app.domain.erros import ErroDeDominio, ErroDeValidacao
from app.domain.recursos import Area, Doca, Equipamento, Recursos, Vaga
from app.domain.tipos import CaracteristicaCarga as C
from app.domain.tipos import EstadoRecurso, FuncaoFuncionario, TipoOperacao, TipoRecurso
from tests.unit.domain.fabrica import T0, uid


def _caminhao(placa: str = "abc1d23") -> Caminhao:
    return Caminhao(uid(1), placa, Transportadora(uid(3), "Rota"))


class TestCaminhao:
    def test_placa_sem_espacos_nas_pontas_e_em_maiusculas(self):
        assert _caminhao("  abc1d23 ").placa == "ABC1D23"

    @pytest.mark.parametrize("placa", ["", "   ", None])
    def test_placa_vazia_e_recusada(self, placa):
        with pytest.raises(ErroDeValidacao):
            _caminhao(placa)

    def test_placa_tem_forma_canonica_sem_separadores(self):
        """B-13 (altera a D7.2, documentado): maiúsculas e sem espaço, hífen, ponto ou sublinhado,
        de modo que ``abc-1d23`` e ``ABC1D23`` são a MESMA placa."""
        assert normalizar_placa(" abc-1d23\t") == "ABC1D23"
        assert normalizar_placa("abc1d23") == normalizar_placa("abc-1d23") == "ABC1D23"
        assert normalizar_placa("abc 1234") == normalizar_placa("ABC-1234") == "ABC1234"

    @pytest.mark.parametrize("placa", ["ABC-1234", "ABC1D23", "abc.1d23", "AB12345", "ABCD12"])
    def test_formatos_legitimos_sao_aceitos(self, placa):
        """Padrão antigo, Mercosul e variações estrangeiras de 5 a 8 caracteres."""
        assert normalizar_placa(placa) == placa.replace("-", "").replace(".", "").upper()

    @pytest.mark.parametrize("placa", ["1234567", "ABCDEFG", "AB-1", "ABC123456", "ABC@123"])
    def test_placas_sem_letra_ou_sem_digito_ou_de_tamanho_absurdo_sao_recusadas(self, placa):
        with pytest.raises(ErroDeValidacao, match="Placa inválida"):
            normalizar_placa(placa)

    def test_o_caminhao_nao_guarda_motorista(self):
        """D7.1: o motorista é da operação."""
        assert not hasattr(_caminhao(), "motorista")

    def test_motorista_exige_nome_e_documento(self):
        with pytest.raises(ErroDeValidacao, match="nome e documento"):
            Motorista(uid(2), " ", "123")
        with pytest.raises(ErroDeValidacao, match="nome e documento"):
            Motorista(uid(2), "Ana", "")

    def test_transportadora_exige_nome(self):
        with pytest.raises(ErroDeValidacao):
            Transportadora(uid(3), "  ")

    def test_nomes_sao_aparados(self):
        assert Motorista(uid(2), "  Ana ", " 123 ").nome == "Ana"


class TestCarga:
    def test_carga_valida_e_consulta_por_caracteristica(self):
        carga = Carga(" Vacinas ", {C.REFRIGERADA, C.PRIORITARIA})
        assert carga.descricao == "Vacinas"
        assert carga.tem(C.REFRIGERADA) and not carga.tem(C.PERIGOSA)

    @pytest.mark.parametrize("descricao", ["", "  "])
    def test_exige_descricao(self, descricao):
        with pytest.raises(ErroDeValidacao, match="descrição"):
            Carga(descricao, {C.COMUM})

    def test_exige_ao_menos_uma_caracteristica(self):
        with pytest.raises(ErroDeValidacao, match="característica"):
            Carga("Soja", set())

    def test_comum_nao_se_combina_com_outras(self):
        with pytest.raises(ErroDeValidacao, match="comum"):
            Carga("Soja", {C.COMUM, C.FRAGIL})

    def test_varias_caracteristicas_sem_comum_sao_aceitas(self):
        assert len(Carga("Mix", {C.FRAGIL, C.PERIGOSA, C.REFRIGERADA}).caracteristicas) == 3


class TestFuncionario:
    def test_habilitacao_por_tipo(self):
        f = Funcionario(uid(1), "Olga", FuncaoFuncionario.OPERADOR, {TipoOperacao.CARGA})
        assert f.habilitado_para(TipoOperacao.CARGA)
        assert not f.habilitado_para(TipoOperacao.DESCARGA)

    @pytest.mark.parametrize(
        ("funcao", "supervisao"),
        [
            (FuncaoFuncionario.SUPERVISOR, True),
            (FuncaoFuncionario.ADMINISTRADOR, True),
            (FuncaoFuncionario.OPERADOR, False),
            (FuncaoFuncionario.RECEPCAO, False),
            (FuncaoFuncionario.INSPETOR, False),
        ],
    )
    def test_supervisao(self, funcao, supervisao):
        assert Funcionario(uid(1), "X", funcao).e_supervisao is supervisao


class TestContexto:
    def test_instante_sem_fuso_e_recusado(self):
        with pytest.raises(ErroDeValidacao, match="fuso"):
            Contexto(instante=datetime(2026, 1, 5, 8, 0))

    def test_instante_e_normalizado_para_utc(self):
        brasilia = timezone(timedelta(hours=-3))
        ctx = Contexto(instante=datetime(2026, 1, 5, 5, 0, tzinfo=brasilia))
        assert ctx.instante == T0
        assert ctx.instante.utcoffset() == timedelta(0)

    def test_depois_desloca_o_instante_e_mantem_os_ids(self):
        ctx = Contexto(instante=T0)
        novo = ctx.depois(timedelta(minutes=10))
        assert novo.instante == T0 + timedelta(minutes=10)
        assert novo.novo_id is ctx.novo_id


class TestRecursos:
    def test_ids_repetidos_sao_recusados(self):
        area = Area(uid(1), "A")
        with pytest.raises(ErroDeValidacao, match="vagas"):
            Recursos(areas=[area], vagas=[Vaga(uid(2), "V1", area), Vaga(uid(2), "V2", area)])

    def test_ocupar_exige_recurso_livre(self):
        area = Area(uid(1), "A")
        vaga = Vaga(uid(2), "V1", area)
        vaga.ocupar(uid(9))
        assert vaga.estado is EstadoRecurso.OCUPADO and vaga.operacao_id == uid(9)
        with pytest.raises(ErroDeDominio, match="indisponível"):
            vaga.ocupar(uid(8))

    def test_equipamento_livre_e_disponivel_nao_livre(self):
        equipamento = Equipamento(uid(3), "Guindaste")
        assert equipamento.estado is EstadoRecurso.DISPONIVEL and equipamento.livre
        equipamento.ocupar(uid(9))
        equipamento.liberar()
        assert equipamento.estado is EstadoRecurso.DISPONIVEL and equipamento.operacao_id is None

    def test_manutencao_de_recurso_ocupado_e_recusada(self):
        doca = Doca(uid(4), "D1", Area(uid(1), "A"))
        doca.ocupar(uid(9))
        with pytest.raises(ErroDeDominio, match="ocupado"):
            doca.alterar_manutencao(True)
        assert doca.estado is EstadoRecurso.OCUPADO

    def test_manutencao_liga_e_desliga(self):
        doca = Doca(uid(4), "D1", Area(uid(1), "A"))
        doca.alterar_manutencao(True)
        assert doca.estado is EstadoRecurso.EM_MANUTENCAO
        doca.alterar_manutencao(False)
        assert doca.estado is EstadoRecurso.LIVRE

    def test_manutencao_de_area_nao_existe(self, t):
        with pytest.raises(ErroDeValidacao):
            t.recursos.alterar_manutencao(TipoRecurso.AREA, t.area_comum.id, True)

    def test_existe_e_obter(self, t):
        assert t.recursos.existe(TipoRecurso.VAGA, t.vaga_comum.id)
        assert not t.recursos.existe(TipoRecurso.DOCA, t.vaga_comum.id)
        assert t.recursos.obter_equipamento(t.equip_geral.id) is t.equip_geral
        with pytest.raises(ErroDeDominio, match="Doca não encontrada"):
            t.recursos.obter_doca(uid(999))
