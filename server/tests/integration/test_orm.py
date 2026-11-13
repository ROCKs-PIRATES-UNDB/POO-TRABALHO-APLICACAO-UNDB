"""O mapeamento ORM: datas com fuso, enums do domínio, arrays, versão e relacionamentos."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import StatementError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.domain.tipos import (
    CaracteristicaCarga as Car,
)
from app.domain.tipos import (
    EstadoCaminhao as E,
)
from app.domain.tipos import (
    FuncaoFuncionario,
    TipoOperacao,
)
from app.infrastructure.db.modelos import (
    EventoHistoricoModelo,
    FuncionarioModelo,
    OperacaoModelo,
)
from tests.integration.cenario import T0

BRASILIA = timezone(timedelta(hours=-3))


class TestDatasComFuso:
    def test_datetime_sem_fuso_e_rejeitado(self, c, sessao):
        with pytest.raises(StatementError, match="sem fuso"):
            c.operacao(chegada_em=datetime(2026, 1, 5, 8, 0))

    def test_o_que_volta_e_utc_e_o_mesmo_instante(self, c, sessao):
        local = datetime(2026, 1, 5, 5, 0, tzinfo=BRASILIA)  # = 08:00 UTC
        op = c.operacao(chegada_em=local)
        sessao.expire_all()
        lida = sessao.get(OperacaoModelo, op.id)
        assert lida.chegada_em == local
        assert lida.chegada_em.utcoffset() == timedelta(0)
        assert lida.chegada_em == T0

    def test_a_coluna_e_timestamptz_e_a_sessao_do_servidor_e_utc(self, engine):
        with engine.connect() as con:
            assert con.execute(text("SHOW timezone")).scalar() == "UTC"
            tipos = (
                con.execute(
                    text(
                        "SELECT DISTINCT data_type FROM information_schema.columns"
                        " WHERE table_schema = 'public'"
                        " AND (column_name LIKE '%\\_em' OR column_name = 'ocorrido_em')"
                    )
                )
                .scalars()
                .all()
            )
        assert tipos == ["timestamp with time zone"]

    def test_o_instante_nao_depende_do_fuso_da_conexao(self, engine, c, sessao):
        c.operacao(chegada_em=T0)
        sessao.commit()  # as tabelas são esvaziadas antes de cada teste (conftest)
        with engine.connect() as con:
            con.execute(text("SET TIME ZONE 'Asia/Tokyo'"))
            lido = con.execute(text("SELECT chegada_em FROM operacao")).scalar()
            assert lido == T0  # mesmo instante, só apresentado em outro fuso


class TestEnumsEArrays:
    def test_ida_e_volta_preserva_os_membros_do_dominio(self, c, sessao):
        op = c.operacao(
            tipo=TipoOperacao.CARGA,
            caracteristicas=[Car.FRAGIL, Car.PRIORITARIA, Car.REFRIGERADA],
            estado=E.AGUARDANDO_INSPECAO,
        )
        sessao.expire_all()
        lida = sessao.get(OperacaoModelo, op.id)
        assert lida.tipo is TipoOperacao.CARGA
        assert lida.estado is E.AGUARDANDO_INSPECAO
        assert set(lida.caracteristicas) == {Car.FRAGIL, Car.PRIORITARIA, Car.REFRIGERADA}
        assert all(isinstance(x, Car) for x in lida.caracteristicas)

    def test_o_banco_guarda_o_nome_ascii_e_nao_o_valor_da_api(self, c, sessao):
        c.operacao(caracteristicas=[Car.FRAGIL, Car.PRIORITARIA])
        guardado = sessao.execute(text("SELECT caracteristicas::text FROM operacao")).scalar()
        assert guardado == "{FRAGIL,PRIORITARIA}"
        assert Car.FRAGIL.value == "frágil"  # o valor com acento continua sendo o da API

    def test_habilitacoes_do_funcionario_voltam_como_enum(self, c, sessao):
        f = c.funcionario(funcao=FuncaoFuncionario.INSPETOR, habilitacoes=[TipoOperacao.DESCARGA])
        sessao.expire_all()
        lido = sessao.get(FuncionarioModelo, f.id)
        assert lido.funcao is FuncaoFuncionario.INSPETOR
        assert lido.habilitacoes == [TipoOperacao.DESCARGA]

    def test_string_fora_do_enum_nao_chega_ao_banco(self, c, sessao):
        with pytest.raises(StatementError):
            c.operacao(estado="NAO_EXISTE")


class TestVersaoOtimista:
    def test_cada_atualizacao_incrementa_a_versao(self, c, sessao):
        op = c.operacao()
        assert op.versao == 1
        op.estado = E.NO_PATIO
        sessao.flush()
        assert op.versao == 2

    def test_duas_sessoes_gravando_sobre_a_mesma_versao_conflitam(self, c, sessao, engine):
        op = c.operacao()
        sessao.commit()
        with Session(engine) as a, Session(engine) as b:
            da_a = a.get(OperacaoModelo, op.id)
            da_b = b.get(OperacaoModelo, op.id)
            da_a.estado = E.NO_PATIO
            a.commit()
            da_b.estado = E.AGUARDANDO_INSPECAO
            with pytest.raises(StaleDataError):
                b.commit()


class TestRelacionamentos:
    def test_a_operacao_enxerga_seus_registros_na_ordem_de_insercao(self, c, sessao):
        op = c.operacao()
        for i in range(5):
            c.evento(op, descricao=f"e{i}", ocorrido_em=T0)  # mesmo instante, de propósito
        c.inspecao(op, resultado="primeira")
        c.inspecao(op, resultado="segunda")
        sessao.expire_all()
        lida = sessao.get(OperacaoModelo, op.id)
        assert [e.descricao for e in lida.eventos] == [f"e{i}" for i in range(5)]
        assert [i.resultado for i in lida.inspecoes] == ["primeira", "segunda"]

    def test_alocacoes_da_operacao_e_recurso_ocupado(self, c, sessao):
        op = c.operacao()
        doca = c.doca()
        vaga = c.vaga()
        c.alocar(op, doca_id=doca.id)
        c.alocar(op, vaga_id=vaga.id)
        sessao.expire_all()
        assert len(sessao.get(OperacaoModelo, op.id).alocacoes) == 2
        assert sessao.get(type(doca), doca.id).alocacao_aberta.operacao_id == op.id
        assert sessao.get(type(vaga), vaga.id).alocacao_aberta.operacao_id == op.id

    def test_recurso_livre_nao_tem_alocacao_aberta(self, c, sessao):
        doca = c.doca()
        outra = c.operacao()
        alocacao = c.alocar(outra, doca_id=doca.id)
        alocacao.liberada_em = T0 + timedelta(hours=1)
        sessao.flush()
        sessao.expire_all()
        assert sessao.get(type(doca), doca.id).alocacao_aberta is None

    def test_viagens_do_caminhao_e_motorista_sao_da_operacao(self, c, sessao):
        op = c.operacao()
        sessao.expire_all()
        lida = sessao.get(OperacaoModelo, op.id)
        assert lida.caminhao.placa.startswith("TST")
        assert lida.motorista.nome.startswith("Motorista")

    def test_historico_consulta_por_ordem(self, c, sessao):
        op = c.operacao()
        a = c.evento(op, descricao="a")
        b = c.evento(op, descricao="b")
        ordens = sessao.scalars(
            select(EventoHistoricoModelo.ordem)
            .where(EventoHistoricoModelo.operacao_id == op.id)
            .order_by(EventoHistoricoModelo.ordem)
        ).all()
        assert ordens == sorted(ordens) and a.ordem < b.ordem
