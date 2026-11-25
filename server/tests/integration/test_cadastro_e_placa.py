"""Restrições do cadastro: placa única e normalizada, textos obrigatórios, integridade."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from app.domain.cadastro import normalizar_placa
from app.domain.erros import ErroDeValidacao
from app.infrastructure.db.modelos import CaminhaoModelo, MotoristaModelo, TransportadoraModelo
from tests.integration.cenario import aceita, violacao


class TestPlaca:
    CHECK = "ck_caminhao_placa_canonica"

    def test_placa_e_unica(self, c, sessao):
        c.caminhao(placa="ABC1D23")
        nome = violacao(sessao, lambda: c.caminhao(placa="ABC1D23"))
        assert nome == "uq_caminhao_placa"

    @pytest.mark.parametrize(
        "bruta",
        ["abc1d23", "ABC1D23 ", " ABC1D23", "", "   ", "ABC1D23\t", "\nABC1D23", "ABC-1D23"]
        + ["ABC 1D23", "ABC.1D23", "1234567", "ABCDEFG", "AB1", "ABC123456"],
    )
    def test_o_banco_recusa_placa_que_o_dominio_nao_entregaria(self, c, sessao, bruta):
        """Minúsculas, separadores, vazio, só letras/só dígitos e tamanho absurdo nunca saem do
        domínio (``normalizar_placa``); o banco repete a regra."""
        assert violacao(sessao, lambda: c.caminhao(placa=bruta)) == self.CHECK

    @pytest.mark.parametrize(
        "bruta", ["  abc1d23 ", "ABC-1D23", "abc 1d23", "XYZ9999", "ab-123", "ABCD1234", "AB123"]
    )
    def test_tudo_que_o_dominio_normaliza_o_banco_aceita(self, c, sessao, bruta):
        """Padrão antigo, Mercosul e variações de 5 a 8 caracteres: nenhum formato legítimo é
        recusado pelo banco se o domínio o aceita."""
        aceita(sessao, lambda: c.caminhao(placa=normalizar_placa(bruta)))

    def test_o_dominio_e_o_banco_concordam_sobre_placa_vazia(self, c, sessao):
        with pytest.raises(ErroDeValidacao):
            normalizar_placa("  ")
        assert violacao(sessao, lambda: c.caminhao(placa="")) == self.CHECK

    def test_b13_grafias_da_mesma_placa_viram_um_so_caminhao(self, c, sessao):
        """B-13 (altera a D7.2): com a forma canônica, ``abc-1d23`` e ``ABC1D23`` colidem."""
        c.caminhao(placa=normalizar_placa("abc1d23"))
        nome = violacao(sessao, lambda: c.caminhao(placa=normalizar_placa("abc-1d23")))
        assert nome == "uq_caminhao_placa"


class TestTextosObrigatorios:
    @pytest.mark.parametrize("nome", ["", "  "])
    def test_transportadora_exige_nome(self, sessao, nome):
        assert (
            violacao(sessao, lambda: sessao.add(TransportadoraModelo(nome=nome)))
            == "ck_transportadora_nome_preenchido"
        )

    @pytest.mark.parametrize(
        ("nome", "documento", "restricao"),
        [
            ("", "123", "ck_motorista_nome_preenchido"),
            ("  ", "123", "ck_motorista_nome_preenchido"),
            ("Ana", "", "ck_motorista_documento_canonico"),
            ("Ana", "  ", "ck_motorista_documento_canonico"),
        ],
    )
    def test_motorista_exige_nome_e_documento(self, sessao, nome, documento, restricao):
        recusa = violacao(
            sessao, lambda: sessao.add(MotoristaModelo(nome=nome, documento=documento))
        )
        assert recusa == restricao

    def test_documento_de_motorista_e_unico(self, c, sessao):
        """D4-M: o documento identifica o motorista; o nome nunca."""
        c.motorista(documento="12345678900")
        assert (
            violacao(sessao, lambda: c.motorista(documento="12345678900"))
            == "uq_motorista_documento"
        )

    def test_motoristas_com_o_mesmo_nome_e_documentos_diferentes_convivem(self, c, sessao):
        c.motorista(nome="João Silva", documento="111")
        aceita(sessao, lambda: c.motorista(nome="João Silva", documento="222"))

    @pytest.mark.parametrize("documento", ["123.456.789-00", "abc123", "12 34", "12-34", "é1"])
    def test_o_banco_recusa_documento_fora_da_forma_canonica(self, c, sessao, documento):
        assert (
            violacao(sessao, lambda: c.motorista(documento=documento))
            == "ck_motorista_documento_canonico"
        )

    @pytest.mark.parametrize("outra_grafia", ["rota", " ROTA ", "Rota  ", "rOtA"])
    def test_nome_de_transportadora_e_unico_sem_distinguir_grafia(self, c, sessao, outra_grafia):
        c.transportadora(nome="Rota")
        assert (
            violacao(sessao, lambda: c.transportadora(nome=outra_grafia))
            == "uq_transportadora_nome_normalizado"
        )

    def test_espacos_internos_repetidos_nao_criam_outra_transportadora(self, c, sessao):
        c.transportadora(nome="Rota Norte Ltda")
        nome = violacao(sessao, lambda: c.transportadora(nome="rota   norte  ltda"))
        assert nome == "uq_transportadora_nome_normalizado"

    def test_transportadoras_de_nomes_diferentes_convivem(self, c, sessao):
        c.transportadora(nome="Rota Norte")
        aceita(sessao, lambda: c.transportadora(nome="Rota Sul 2"))


class TestCodigoDeRecurso:
    """D8: o código da vaga e o da doca identificam o recurso para quem opera o pátio."""

    def test_codigo_de_vaga_e_unico_sem_distinguir_grafia(self, c, sessao):
        c.vaga(codigo="P-01")
        assert violacao(sessao, lambda: c.vaga(codigo=" p-01")) == "uq_vaga_codigo_normalizado"

    def test_codigo_de_doca_e_unico_sem_distinguir_grafia(self, c, sessao):
        c.doca(codigo="D-01")
        assert violacao(sessao, lambda: c.doca(codigo="d-01 ")) == "uq_doca_codigo_normalizado"

    def test_vaga_e_doca_podem_ter_o_mesmo_codigo(self, c, sessao):
        c.vaga(codigo="X-1")
        aceita(sessao, lambda: c.doca(codigo="X-1"))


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
