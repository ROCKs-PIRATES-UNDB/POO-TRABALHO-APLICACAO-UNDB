"""O plano da demonstração completa é puro (sem banco): dá para conferi-lo em muitas datas."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.application.demonstracao_completa import catalogo as cat
from app.application.demonstracao_completa.ativas import CENARIOS, CENARIOS_COM_OPERACAO_ATIVA
from app.application.demonstracao_completa.linha_do_tempo import ErroDaDemonstracao
from app.application.demonstracao_completa.plano import construir_plano

FUSO = "America/Sao_Paulo"
BASE = datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc)
# Sete dias seguidos (cobre todos os dias da semana) e dois meses diferentes.
DATAS = [BASE + timedelta(days=i) for i in range(7)] + [
    datetime(2027, 3, 3, 9, 30, tzinfo=timezone.utc),
    datetime(2026, 2, 28, 23, 59, tzinfo=timezone.utc),
]


def test_os_cenarios_c1_a_c17_estao_declarados():
    assert list(CENARIOS) == [f"C{i}" for i in range(1, 18)]
    assert set(CENARIOS_COM_OPERACAO_ATIVA) <= set(CENARIOS)


@pytest.mark.parametrize("agora", DATAS, ids=lambda d: d.isoformat())
def test_o_plano_tem_o_mesmo_volume_em_qualquer_data(agora: datetime):
    plano = construir_plano(agora, FUSO)
    assert len(plano.ativas) == 15
    assert len(plano.historicas) == 70
    assert len(plano.transportadoras) == 8
    assert plano.operacoes_por_placa["DEM1A01"] == 23  # o caminhão recorrente (C17)


@pytest.mark.parametrize("agora", DATAS, ids=lambda d: d.isoformat())
def test_nenhum_passo_do_plano_esta_no_futuro(agora: datetime):
    plano = construir_plano(agora, FUSO)
    assert plano.roteiro.ultimo <= agora
    ordem = [(p.quando, p.sequencia) for p in plano.roteiro.ordenados()]
    assert ordem == sorted(ordem)


def test_o_plano_e_deterministico():
    a = construir_plano(BASE, FUSO)
    b = construir_plano(BASE, FUSO)
    assert [(p.quando, p.cenario, p.descricao) for p in a.roteiro.ordenados()] == [
        (p.quando, p.cenario, p.descricao) for p in b.roteiro.ordenados()
    ]


def test_as_placas_e_documentos_do_catalogo_nao_colidem():
    placas = {cat.placa_do_caminhao(i) for i in range(1, cat.QUANTIDADE_DE_CAMINHOES + 1)}
    documentos = {cat.documento_do_motorista(i) for i in range(1, len(cat.MOTORISTAS) + 1)}
    assert len(placas) == cat.QUANTIDADE_DE_CAMINHOES
    assert len(documentos) == len(cat.MOTORISTAS)


def test_os_logins_de_demonstracao_sao_unicos_e_ha_funcionario_sem_acesso_e_inativo():
    logins = [f.login for f in cat.FUNCIONARIOS if f.login]
    assert len(logins) == len(set(logins))
    assert any(f.login is None for f in cat.FUNCIONARIOS)
    assert any(not f.ativo for f in cat.FUNCIONARIOS)


def test_data_no_passado_remoto_ou_sem_fuso_e_recusada():
    with pytest.raises((ErroDaDemonstracao, ValueError)):
        construir_plano(datetime(2026, 12, 1, 15, 0), FUSO)  # noqa: DTZ001 (ingênua de propósito)
