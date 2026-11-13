"""Restrições do cadastro: placa única e normalizada, textos obrigatórios, integridade."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from app.domain.cadastro import normalizar_placa
from app.domain.erros import ErroDeValidacao
from app.infrastructure.db.modelos import CaminhaoModelo, MotoristaModelo, TransportadoraModelo
from tests.integration.cenario import aceita, violacao


class TestPlaca:
    def test_placa_e_unica(self, c, sessao):
        c.caminhao(placa="ABC1D23")
        nome = violacao(sessao, lambda: c.caminhao(placa="ABC1D23"))
        assert nome == "uq_caminhao_placa"

    @pytest.mark.parametrize(
        "bruta", ["abc1d23", "ABC1D23 ", " ABC1D23", "", "   ", "ABC1D23\t", "\nABC1D23"]
    )
    def test_o_banco_recusa_placa_que_o_dominio_nao_entregaria(self, c, sessao, bruta):
        """Minúsculas, espaços nas pontas e vazio nunca saem do domínio (``normalizar_placa``)."""
        assert violacao(sessao, lambda: c.caminhao(placa=bruta)) == "ck_caminhao_placa_normalizada"

    @pytest.mark.parametrize("bruta", ["  abc1d23 ", "ABC-1D23", "abc 1d23", "XYZ9999", "ab-12"])
    def test_tudo_que_o_dominio_normaliza_o_banco_aceita(self, c, sessao, bruta):
        aceita(sessao, lambda: c.caminhao(placa=normalizar_placa(bruta)))

    def test_o_dominio_e_o_banco_concordam_sobre_placa_vazia(self, c, sessao):
        with pytest.raises(ErroDeValidacao):
            normalizar_placa("  ")
        assert violacao(sessao, lambda: c.caminhao(placa="")) == "ck_caminhao_placa_normalizada"

    def test_b13_formatos_diferentes_continuam_sendo_placas_diferentes(self, c, sessao):
        """DECISÃO B-13 EM ABERTO: o banco NÃO reescreve o formato. Se a decisão for tratar
        ``ABC1D23`` e ``ABC-1D23`` como o mesmo caminhão, muda ``normalizar_placa`` (e uma
        migração de dados). Este teste documenta o comportamento atual, não uma regra desejada."""
        c.caminhao(placa=normalizar_placa("abc1d23"))
        aceita(sessao, lambda: c.caminhao(placa=normalizar_placa("abc-1d23")))


class TestTextosObrigatorios:
    @pytest.mark.parametrize("nome", ["", "  "])
    def test_transportadora_exige_nome(self, sessao, nome):
        assert (
            violacao(sessao, lambda: sessao.add(TransportadoraModelo(nome=nome)))
            == "ck_transportadora_nome_preenchido"
        )

    @pytest.mark.parametrize("dados", [("", "123"), ("Ana", ""), ("  ", "123"), ("Ana", "  ")])
    def test_motorista_exige_nome_e_documento(self, sessao, dados):
        nome, documento = dados
        assert (
            violacao(sessao, lambda: sessao.add(MotoristaModelo(nome=nome, documento=documento)))
            == "ck_motorista_dados_preenchidos"
        )

    def test_nao_ha_unicidade_de_documento_de_motorista(self, c, sessao):
        """Buscar-ou-criar motorista não foi decidido (só D7.2, que é do caminhão)."""
        c.motorista(documento="123")
        aceita(sessao, lambda: c.motorista(documento="123"))

    def test_nao_ha_unicidade_de_nome_de_transportadora(self, c, sessao):
        c.transportadora(nome="Rota")
        aceita(sessao, lambda: c.transportadora(nome="Rota"))


class TestIntegridadeReferencial:
    def test_caminhao_exige_transportadora_existente(self, sessao):
        from tests.integration.cenario import nova_id

        assert (
            violacao(
                sessao,
                lambda: sessao.add(CaminhaoModelo(placa="ABC1D23", transportadora_id=nova_id())),
            )
            == "fk_caminhao_transportadora_id_transportadora"
        )

    def test_nao_se_apaga_transportadora_com_caminhao(self, c, sessao):
        caminhao = c.caminhao()
        nome = violacao(
            sessao,
            lambda: sessao.execute(
                text("DELETE FROM transportadora WHERE id = :i"), {"i": caminhao.transportadora_id}
            ),
        )
        assert nome == "fk_caminhao_transportadora_id_transportadora"

    def test_operacao_exige_caminhao_e_motorista_existentes(self, c, sessao):
        from tests.integration.cenario import nova_id

        assert (
            violacao(sessao, lambda: c.operacao(caminhao_id=nova_id()))
            == "fk_operacao_caminhao_id_caminhao"
        )
        assert (
            violacao(sessao, lambda: c.operacao(motorista_id=nova_id()))
            == "fk_operacao_motorista_id_motorista"
        )

    def test_nao_se_apaga_caminhao_nem_motorista_com_operacao(self, c, sessao):
        operacao = c.operacao()
        assert (
            violacao(
                sessao,
                lambda: sessao.execute(
                    text("DELETE FROM caminhao WHERE id=:i"), {"i": operacao.caminhao_id}
                ),
            )
            == "fk_operacao_caminhao_id_caminhao"
        )
        assert (
            violacao(
                sessao,
                lambda: sessao.execute(
                    text("DELETE FROM motorista WHERE id=:i"), {"i": operacao.motorista_id}
                ),
            )
            == "fk_operacao_motorista_id_motorista"
        )

    def test_d7_1_o_mesmo_caminhao_tem_motoristas_diferentes_em_operacoes_diferentes(
        self, c, sessao
    ):
        from app.domain.tipos import EstadoCaminhao as E

        caminhao = c.caminhao()
        primeira = c.operacao(caminhao_id=caminhao.id, estado=E.FINALIZADO)
        segunda = c.operacao(caminhao_id=caminhao.id)
        assert primeira.motorista_id != segunda.motorista_id
        sessao.refresh(segunda)
        assert segunda.motorista.id != primeira.motorista.id
        assert not hasattr(CaminhaoModelo, "motorista_id")

    def test_o_mesmo_motorista_pode_estar_em_operacoes_de_caminhoes_diferentes(self, c, sessao):
        """Nenhuma regra aprovada impede; não é inventada uma."""
        motorista = c.motorista()
        c.operacao(motorista_id=motorista.id)
        aceita(sessao, lambda: c.operacao(motorista_id=motorista.id))

    def test_area_com_vaga_nao_e_apagada(self, c, sessao):
        vaga = c.vaga()
        assert (
            violacao(
                sessao,
                lambda: sessao.execute(text("DELETE FROM area WHERE id=:i"), {"i": vaga.area_id}),
            )
            == "fk_vaga_area_id_area"
        )
