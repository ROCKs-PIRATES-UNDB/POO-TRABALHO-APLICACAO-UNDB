"""Migração 0002 sobre dados reais: o que ela funde, normaliza, recusa e desfaz.

Cada teste sobe até ``0001``, grava dados como a versão anterior os gravava (com duplicatas que a
nova regra proíbe), aplica a ``0002`` e confere o resultado no PostgreSQL de verdade.
"""

from __future__ import annotations

from uuid import UUID

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from app.infrastructure.db.migracoes import atualizar, reverter

T0 = "2026-01-05 08:00:00+00"


def _ids(n: int) -> list[UUID]:
    return [UUID(int=i + 1) for i in range(n)]


def _sql(motor, comando: str, **parametros):
    with motor.begin() as con:
        resultado = con.execute(text(comando), parametros)
        return list(resultado.all()) if resultado.returns_rows else []


def _transportadora(motor, id_: UUID, nome: str) -> None:
    _sql(motor, "INSERT INTO transportadora (id, nome) VALUES (:i, :n)", i=id_, n=nome)


def _motorista(motor, id_: UUID, nome: str, documento: str) -> None:
    _sql(
        motor,
        "INSERT INTO motorista (id, nome, documento) VALUES (:i, :n, :d)",
        i=id_,
        n=nome,
        d=documento,
    )


def _caminhao(motor, id_: UUID, placa: str, transportadora_id: UUID) -> None:
    _sql(
        motor,
        "INSERT INTO caminhao (id, placa, transportadora_id) VALUES (:i, :p, :t)",
        i=id_,
        p=placa,
        t=transportadora_id,
    )


def _operacao(motor, id_: UUID, caminhao_id: UUID, motorista_id: UUID, estado: str) -> None:
    _sql(
        motor,
        "INSERT INTO operacao (id, caminhao_id, motorista_id, tipo, descricao_carga,"
        " caracteristicas, chegada_em, estado, documentacao_regular)"
        " VALUES (:i, :c, :m, 'CARGA', 'x', ARRAY['COMUM']::caracteristica_carga[], :t, :e, true)",
        i=id_,
        c=caminhao_id,
        m=motorista_id,
        t=T0,
        e=estado,
    )


@pytest.fixture
def motor_em_0001(banco_vazio):
    atualizar(banco_vazio, "0001")
    motor = create_engine(banco_vazio)
    try:
        yield banco_vazio, motor
    finally:
        motor.dispose()


def test_transportadoras_com_o_mesmo_nome_sao_fundidas_e_as_operacoes_acompanham(motor_em_0001):
    url, motor = motor_em_0001
    t1, t2, t3 = _ids(3)
    c1, c2, c3 = UUID(int=11), UUID(int=12), UUID(int=13)
    m1, m2, m3 = UUID(int=21), UUID(int=22), UUID(int=23)
    for t, nome in ((t1, "Rota Sul"), (t2, "  rota   SUL "), (t3, "Outra")):
        _transportadora(motor, t, nome)
    for m, doc in ((m1, "A1"), (m2, "A2"), (m3, "A3")):
        _motorista(motor, m, f"Motorista {doc}", doc)
    for c, placa, t in ((c1, "AAA1111", t1), (c2, "BBB2222", t2), (c3, "CCC3333", t3)):
        _caminhao(motor, c, placa, t)
    for i, (c, m) in enumerate(((c1, m1), (c2, m2), (c3, m3))):
        _operacao(motor, UUID(int=100 + i), c, m, "FINALIZADO")

    atualizar(url)

    assert _sql(motor, "SELECT count(*) FROM transportadora") == [(2,)]
    sobrevivente = _sql(motor, "SELECT id FROM transportadora WHERE nome = 'Rota Sul'")[0][0]
    assert sobrevivente == t1  # a de menor id fica
    assert _sql(
        motor, "SELECT DISTINCT transportadora_id FROM caminhao WHERE id IN (:a, :b)", a=c1, b=c2
    ) == [(t1,)]
    # D3-T: toda operação existente tem a transportadora que o caminhão tinha (agora a fundida)
    por_op = dict(_sql(motor, "SELECT id, transportadora_id FROM operacao"))
    assert por_op == {UUID(int=100): t1, UUID(int=101): t1, UUID(int=102): t3}


def test_motoristas_com_o_mesmo_documento_sao_fundidos(motor_em_0001):
    url, motor = motor_em_0001
    (t1,) = _ids(1)
    _transportadora(motor, t1, "Rota")
    ma, mb, mc = UUID(int=21), UUID(int=22), UUID(int=23)
    _motorista(motor, ma, "Ana", "123.456.789-00")
    _motorista(motor, mb, "Ana Souza", "12345678900")
    _motorista(motor, mc, "Ana", "987.654.321-00")  # mesmo nome, outro documento: NÃO funde
    for i, placa in enumerate(("AAA1111", "BBB2222", "CCC3333")):
        _caminhao(motor, UUID(int=11 + i), placa, t1)
    _operacao(motor, UUID(int=100), UUID(int=11), ma, "FINALIZADO")
    _operacao(motor, UUID(int=101), UUID(int=12), mb, "FINALIZADO")
    _operacao(motor, UUID(int=102), UUID(int=13), mc, "FINALIZADO")

    atualizar(url)

    assert _sql(motor, "SELECT count(*) FROM motorista") == [(2,)]
    assert _sql(motor, "SELECT documento FROM motorista ORDER BY documento") == [
        ("12345678900",),
        ("98765432100",),
    ]
    por_op = dict(_sql(motor, "SELECT id, motorista_id FROM operacao"))
    assert por_op == {UUID(int=100): ma, UUID(int=101): ma, UUID(int=102): mc}


def test_placas_que_passam_a_coincidir_sao_fundidas_e_o_historico_fica_no_sobrevivente(
    motor_em_0001,
):
    url, motor = motor_em_0001
    (t1,) = _ids(1)
    _transportadora(motor, t1, "Rota")
    m1, m2 = UUID(int=21), UUID(int=22)
    _motorista(motor, m1, "A", "1A")
    _motorista(motor, m2, "B", "2B")
    ca, cb = UUID(int=11), UUID(int=12)
    _caminhao(motor, ca, "ABC-1D23", t1)
    _caminhao(motor, cb, "ABC1D23", t1)
    _operacao(motor, UUID(int=100), ca, m1, "FINALIZADO")
    _operacao(motor, UUID(int=101), cb, m2, "AGUARDANDO_ENTRADA")

    atualizar(url)

    assert _sql(motor, "SELECT id, placa FROM caminhao") == [(ca, "ABC1D23")]
    assert _sql(motor, "SELECT count(*) FROM operacao WHERE caminhao_id = :c", c=ca) == [(2,)]


def test_duas_operacoes_ativas_em_placas_que_coincidem_param_a_migracao_sem_alterar_nada(
    motor_em_0001,
):
    """Decisão que precisa de pessoa: a migração não escolhe qual operação ativa descartar."""
    url, motor = motor_em_0001
    (t1,) = _ids(1)
    _transportadora(motor, t1, "Rota")
    m1, m2 = UUID(int=21), UUID(int=22)
    _motorista(motor, m1, "A", "1A")
    _motorista(motor, m2, "B", "2B")
    ca, cb = UUID(int=11), UUID(int=12)
    _caminhao(motor, ca, "ABC-1D23", t1)
    _caminhao(motor, cb, "ABC1D23", t1)
    _operacao(motor, UUID(int=100), ca, m1, "AGUARDANDO_ENTRADA")
    _operacao(motor, UUID(int=101), cb, m2, "AGUARDANDO_ENTRADA")

    with pytest.raises(DBAPIError):
        atualizar(url)

    assert _sql(motor, "SELECT version_num FROM alembic_version") == [("0001",)]
    assert _sql(motor, "SELECT placa FROM caminhao ORDER BY placa") == [("ABC-1D23",), ("ABC1D23",)]
    assert _sql(motor, "SELECT count(*) FROM operacao") == [(2,)]


def test_ocorrencias_de_documentacao_abertas_repetidas_ficam_so_a_mais_antiga_aberta(
    motor_em_0001,
):
    url, motor = motor_em_0001
    (t1,) = _ids(1)
    _transportadora(motor, t1, "Rota")
    _motorista(motor, UUID(int=21), "A", "1A")
    _caminhao(motor, UUID(int=11), "AAA1111", t1)
    _operacao(motor, UUID(int=100), UUID(int=11), UUID(int=21), "AGUARDANDO_DOCUMENTACAO")
    for _ in range(3):
        _sql(
            motor,
            "INSERT INTO ocorrencia (operacao_id, tipo, descricao, criada_em, severidade,"
            " impacto) VALUES (:o, 'DOCUMENTACAO_IRREGULAR', 'Documentação irregular na"
            " chegada.', :t, 'MEDIA', 'OPERACAO')",
            o=UUID(int=100),
            t=T0,
        )

    atualizar(url)

    estados = _sql(motor, "SELECT estado::text FROM ocorrencia ORDER BY ordem")
    assert estados == [("ABERTA",), ("RESOLVIDA",), ("RESOLVIDA",)]
    assert _sql(motor, "SELECT count(*) FROM ocorrencia") == [(3,)]  # nada apagado


def test_codigos_de_vaga_repetidos_param_a_migracao(motor_em_0001):
    url, motor = motor_em_0001
    area = UUID(int=1)
    _sql(motor, "INSERT INTO area (id, nome) VALUES (:i, 'Pátio')", i=area)
    for i, codigo in enumerate(("P-01", " p-01")):
        _sql(
            motor,
            "INSERT INTO vaga (id, codigo, area_id) VALUES (:i, :c, :a)",
            i=UUID(int=50 + i),
            c=codigo,
            a=area,
        )

    with pytest.raises(DBAPIError):
        atualizar(url)

    assert _sql(motor, "SELECT version_num FROM alembic_version") == [("0001",)]


def test_a_reversao_e_recusada_enquanto_ha_linha_com_valor_novo_e_funciona_sem_ela(
    motor_em_0001,
):
    url, motor = motor_em_0001
    atualizar(url)
    (t1,) = _ids(1)
    _transportadora(motor, t1, "Rota")
    _motorista(motor, UUID(int=21), "A", "1A")
    _caminhao(motor, UUID(int=11), "AAA1111", t1)
    _sql(
        motor,
        "INSERT INTO operacao (id, caminhao_id, motorista_id, transportadora_id, tipo,"
        " descricao_carga, caracteristicas, chegada_em, estado, documentacao_regular)"
        " VALUES (:i, :c, :m, :t, 'CARGA', 'x', ARRAY['COMUM']::caracteristica_carga[], :h,"
        " 'AGUARDANDO_ENTRADA', true)",
        i=UUID(int=100),
        c=UUID(int=11),
        m=UUID(int=21),
        t=t1,
        h=T0,
    )
    _sql(
        motor,
        "INSERT INTO ocorrencia (operacao_id, tipo, descricao, criada_em, severidade,"
        " impacto) VALUES (:o, 'CAMINHAO_COM_PROBLEMA', 'Pneu', :t, 'MEDIA', 'OPERACAO')",
        o=UUID(int=100),
        t=T0,
    )

    with pytest.raises(Exception, match="Não é possível reverter"):
        reverter(url, "0001")
    assert _sql(motor, "SELECT version_num FROM alembic_version") == [("0002",)]

    _sql(motor, "DELETE FROM ocorrencia")
    reverter(url, "0001")
    assert _sql(motor, "SELECT version_num FROM alembic_version") == [("0001",)]
    atualizar(url)  # volta a subir com os dados que ficaram
    assert _sql(motor, "SELECT count(*) FROM operacao") == [(1,)]


def test_a_reversao_so_desfaz_o_esquema_e_nao_restaura_fusoes_nem_credenciais(motor_em_0001):
    """Sem falsa promessa: depois de subir e descer, os cadastros seguem fundidos e normalizados."""
    url, motor = motor_em_0001
    t1, t2 = _ids(2)
    _transportadora(motor, t1, "Rota Sul")
    _transportadora(motor, t2, "rota  sul")
    _motorista(motor, UUID(int=21), "A", "123-4")
    _motorista(motor, UUID(int=22), "B", "1234")
    _caminhao(motor, UUID(int=11), "ABC-1D23", t1)
    _operacao(motor, UUID(int=100), UUID(int=11), UUID(int=22), "AGUARDANDO_ENTRADA")

    atualizar(url)
    _sql(
        motor,
        "INSERT INTO funcionario (id, nome, funcao) VALUES (:i, 'Ana', 'OPERADOR')",
        i=UUID(int=300),
    )
    _sql(
        motor,
        "INSERT INTO credencial (funcionario_id, login, senha_hash, senha_alterada_em, criada_em)"
        " VALUES (:i, 'ana', 'hash', :t, :t)",
        i=UUID(int=300),
        t=T0,
    )
    reverter(url, "0001")

    assert _sql(motor, "SELECT version_num FROM alembic_version") == [("0001",)]
    # cadastros continuam fundidos e normalizados
    assert _sql(motor, "SELECT count(*) FROM transportadora") == [(1,)]
    assert _sql(motor, "SELECT count(*) FROM motorista") == [(1,)]
    assert _sql(motor, "SELECT placa FROM caminhao") == [("ABC1D23",)]
    # a operação continua apontando para cadastros que existem (nada órfão)
    assert _sql(
        motor,
        "SELECT count(*) FROM operacao o JOIN caminhao c ON c.id = o.caminhao_id"
        " JOIN motorista m ON m.id = o.motorista_id",
    ) == [(1,)]
    # esquema da 0001 de volta: sem credencial, sem transportadora por operação, sem `ativo`
    assert _sql(motor, "SELECT to_regclass('credencial')") == [(None,)]
    colunas = {
        c
        for (c,) in _sql(
            motor,
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name IN ('operacao', 'funcionario')",
        )
    }
    assert "transportadora_id" not in colunas and "ativo" not in colunas
