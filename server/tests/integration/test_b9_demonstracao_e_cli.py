"""B9 · recursos de demonstração, CLI de migração e a API funcionando sobre eles."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import cli
from app.application.acesso import CriarAdministradorInicial
from app.application.demonstracao import (
    AREAS,
    DOCAS,
    EQUIPAMENTOS,
    VAGAS,
    CarregarRecursosDeDemonstracao,
)
from app.core.config import Settings
from tests.integration.apoio_b4 import consultar
from tests.integration.apoio_b5 import SENHAS_DE_TESTE, app_com_acesso, entrar, relogio

BASE = "/api/v1/operations"


def test_demonstracao_cria_so_recursos_e_e_idempotente(fabrica, engine):
    caso = CarregarRecursosDeDemonstracao(fabrica, relogio())
    primeira = caso.executar()
    assert (primeira.areas, primeira.vagas, primeira.docas, primeira.equipamentos) == (
        len(AREAS),
        len(VAGAS),
        len(DOCAS),
        len(EQUIPAMENTOS),
    )
    segunda = caso.executar()
    assert segunda.total == 0
    assert consultar(engine, "SELECT count(*) FROM vaga") == [(len(VAGAS),)]
    # nenhum usuário, nenhuma credencial: não existe acesso padrão
    assert consultar(engine, "SELECT count(*) FROM funcionario") == [(0,)]
    assert consultar(engine, "SELECT count(*) FROM credencial") == [(0,)]


def test_demonstracao_completa_apenas_o_que_falta(fabrica, engine):
    CarregarRecursosDeDemonstracao(fabrica, relogio()).executar()
    with fabrica() as uow:
        r = uow.recursos.carregar()
        assert len(r.areas) == len(AREAS) and len(r.equipamentos) == len(EQUIPAMENTOS)
    # remove "na mão" um equipamento e roda de novo: só ele volta
    with engine.begin() as con:
        con.execute(text("DELETE FROM equipamento WHERE nome = 'Ponte rolante 1'"))
    refeito = CarregarRecursosDeDemonstracao(fabrica, relogio()).executar()
    assert refeito.total == 1 and refeito.equipamentos == 1


def test_jornada_completa_sobre_os_recursos_de_demonstracao(fabrica, engine):
    """Bootstrap -> administrador cria equipe -> chegada -> pátio -> início -> fim -> liberação."""
    clock = relogio()
    CarregarRecursosDeDemonstracao(fabrica, clock).executar()
    CriarAdministradorInicial(fabrica, clock, SENHAS_DE_TESTE).executar(
        "Admin", "admin", "senha-forte-do-admin-1"
    )
    http = TestClient(app_com_acesso(fabrica, clock))
    adm = entrar(http, "admin", "senha-forte-do-admin-1")
    for nome, login, funcao, hab in (
        ("Rita", "rita", "RECEPCAO", []),
        ("Otávio", "otavio", "OPERADOR", ["carga", "descarga"]),
    ):
        r = http.post(
            "/api/v1/employees",
            json={
                "nome": nome,
                "funcao": funcao,
                "habilitacoes": hab,
                "login": login,
                "senha_inicial": "senha-longa-de-teste-1",
            },
            headers=adm,
        )
        assert r.status_code == 201, r.text
    rec = entrar(http, "rita", "senha-longa-de-teste-1")
    ope = entrar(http, "otavio", "senha-longa-de-teste-1")
    vagas = http.get("/api/v1/resources", headers=rec).json()["vagas"]
    v = next(x for x in vagas if x["codigo"] == "V-01")
    op = http.post(
        BASE,
        json={
            "placa": "ABC1D23",
            "transportadora": "Rota Sul",
            "motorista": {"nome": "João", "documento": "123"},
            "descricao_carga": "Soja",
            "caracteristicas": ["comum"],
            "tipo": "descarga",
            "documentacao_regular": True,
            "exige_inspecao": False,
        },
        headers=rec,
    ).json()
    assert (
        http.post(
            f"{BASE}/{op['id']}/yard-entry", json={"vaga_id": v["id"]}, headers=rec
        ).status_code
        == 200
    )
    ini = http.post(f"{BASE}/{op['id']}/start", headers=ope).json()
    # descarga comum: D-02 (Pátio A, tipo descarga) antes de D-01 (Pátio A, sem tipo)
    assert ini["iniciada"] is True and ini["doca"]["codigo"] == "D-02"
    assert (
        http.post(f"{BASE}/{op['id']}/finish", headers=ope).json()["estado"]
        == "AGUARDANDO_LIBERACAO"
    )
    assert http.post(f"{BASE}/{op['id']}/release", headers=rec).json()["estado"] == "FINALIZADO"
    painel = http.get("/api/v1/dashboard", headers=rec).json()
    assert painel["operacoes_ativas"] == 0
    assert painel["vagas"]["por_estado"] == {"LIVRE": len(VAGAS)}


def test_cli_migrar_e_demonstracao(banco_vazio, monkeypatch, capsys):
    from app.infrastructure.db.engine import criar_engine

    settings = Settings(_env_file=None, env="test", database_url=banco_vazio)
    assert cli.executar(["migrar"], settings=settings) == 0
    assert cli.executar(["migrar"], settings=settings) == 0  # idempotente
    assert cli.executar(["carregar-recursos-demonstracao"], settings=settings) == 0
    saida = capsys.readouterr().out
    assert f"{len(VAGAS)} vagas" in saida
    assert cli.executar(["carregar-recursos-demonstracao"], settings=settings) == 0
    assert "Criados: 0 áreas" in capsys.readouterr().out
    motor = criar_engine(banco_vazio)
    try:
        with motor.connect() as con:
            assert con.execute(text("SELECT count(*) FROM area")).scalar() == len(AREAS)
            assert con.execute(text("SELECT count(*) FROM funcionario")).scalar() == 0
    finally:
        motor.dispose()


def test_cli_migrar_sem_database_url_falha_sem_conectar(settings):
    assert cli.executar(["migrar"], settings=settings) == 2
    assert cli.executar(["carregar-recursos-demonstracao"], settings=settings) == 2


@pytest.mark.parametrize("comando", ["", "inexistente"])
def test_cli_comando_invalido_e_uso_incorreto(comando):
    with pytest.raises(SystemExit) as saida:
        cli.executar([comando] if comando else [])
    assert saida.value.code == 2
