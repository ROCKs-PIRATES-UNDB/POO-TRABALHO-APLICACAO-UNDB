# ruff: noqa: E501
"""Seed da demonstração completa (``carregar-demonstracao-completa``): PostgreSQL real.

Duas famílias de teste:

* **Banco carregado uma vez** (fixture de módulo ``carga``): a primeira execução, a repetição, os
  totais, os cenários C1–C17 e a cobertura funcional da checklist, tudo lido pela API real. Os testes
  dessa família só LEEM; os que escrevem ficam no fim do arquivo, porque dependem de a carga ainda
  estar como saiu do comando.
* **Bancos descartáveis** (``banco_pronto``): recusas, condições inseguras, parciais, conflitos,
  falha no meio, ambiente de produção e variável de ambiente, cada um num banco só seu.

A carga usa um hasher barato (como os demais testes) só para ser rápida; o caminho de hash é o
mesmo do sistema.
"""

from __future__ import annotations

import io
from collections.abc import Iterator
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import patch
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app import cli
from app.application.acesso import (
    ComandoCriarFuncionario,
    CriarAdministradorInicial,
    GerenciarFuncionarios,
)
from app.application.casos_de_uso import ComandoRegistrarChegada, DadosDoMotorista, RegistrarChegada
from app.application.demonstracao import CarregarRecursosDeDemonstracao
from app.application.demonstracao_completa import catalogo as cat
from app.application.demonstracao_completa import linha_do_tempo
from app.application.invariantes import confirmar_se_consistente
from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho
from app.core.config import Settings
from app.core.tempo import RelogioFixo
from app.domain.contexto import Contexto
from app.domain.recursos import Area
from app.domain.tipos import CaracteristicaCarga, FuncaoFuncionario, TipoOperacao
from app.infrastructure.db.engine import criar_engine
from app.infrastructure.db.migracoes import atualizar
from app.infrastructure.db.uow import criar_fabrica_de_uow
from app.main import create_app
from tests.integration.apoio_b5 import SEGREDO, SENHAS_DE_TESTE
from tests.integration.conftest import banco_temporario

AGORA = datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc)
SENHA_DEMO = "senha-demo-123456"
ADMIN_LOGIN, ADMIN_SENHA = "admin.teste", "senha-do-admin-1234"
API = "/api/v1"

TABELAS = (
    "funcionario",
    "credencial",
    "area",
    "vaga",
    "doca",
    "equipamento",
    "transportadora",
    "motorista",
    "caminhao",
    "operacao",
    "historico_evento",
    "inspecao",
    "ocorrencia",
    "interrupcao",
    "alocacao",
)
# Totais reais da carga determinística (documentados em docs/demonstracao-completa.md).
TOTAIS = {
    "funcionario": 11,  # 10 de demonstração + o administrador
    "credencial": 10,  # 9 com acesso + o administrador (a "Débora" não tem)
    "area": 5,
    "vaga": 14,
    "doca": 7,
    "equipamento": 7,
    "transportadora": 8,
    "motorista": 12,
    "caminhao": 17,
    "operacao": 85,  # 15 ativas + 70 finalizadas
    "ocorrencia": 79,
    "interrupcao": 11,
}


# --- infraestrutura dos testes --------------------------------------------------------------------
@dataclass
class Banco:
    url: str
    motor: Engine
    fabrica: FabricaDeUnidadeDeTrabalho
    admin_id: UUID


@contextmanager
def banco_pronto() -> Iterator[Banco]:
    """Banco novo, migrado, só com o administrador (o pré-requisito do comando)."""
    with banco_temporario() as url:
        atualizar(url)
        motor = criar_engine(url)
        try:
            fabrica = criar_fabrica_de_uow(motor)
            admin = CriarAdministradorInicial(
                fabrica, RelogioFixo(AGORA), SENHAS_DE_TESTE
            ).executar("Admin Teste", ADMIN_LOGIN, ADMIN_SENHA)
            yield Banco(url, motor, fabrica, admin.id)
        finally:
            motor.dispose()


def _sem_terminal(_prompt: str) -> str:
    raise AssertionError("o comando não deveria pedir a senha no terminal neste teste")


def rodar(
    banco: Banco,
    *flags: str,
    senha: str = SENHA_DEMO,
    env: str = "test",
    ambiente: dict[str, str] | None = None,
    por_stdin: bool = True,
    agora: datetime = AGORA,
) -> tuple[int, str, str]:
    """Executa o subcomando como o shell faria; devolve (código de saída, stdout, stderr)."""
    argv = ["carregar-demonstracao-completa", *flags]
    if por_stdin:
        argv.append("--senha-stdin")
    saida, erro = io.StringIO(), io.StringIO()
    with (
        patch("sys.stdin", io.StringIO(senha + "\n")),
        redirect_stdout(saida),
        redirect_stderr(erro),
    ):
        codigo = cli.executar(
            argv,
            engine=banco.motor,
            settings=Settings(_env_file=None, env=env),
            relogio=RelogioFixo(agora),
            senhas=SENHAS_DE_TESTE,  # type: ignore[arg-type]
            ambiente=ambiente if ambiente is not None else {},
            ler_senha=_sem_terminal,
        )
    return codigo, saida.getvalue(), erro.getvalue()


CONFIRMADO = ("--confirmo-ambiente-de-demonstracao",)


def contar(motor: Engine, tabela: str, onde: str = "true") -> int:
    assert tabela in TABELAS  # nome de tabela constante, nunca dado externo
    with motor.connect() as c:
        return c.execute(text(f"select count(*) from {tabela} where {onde}")).scalar_one()  # noqa: S608


def retrato(motor: Engine) -> dict[str, int]:
    return {t: contar(motor, t) for t in TABELAS}


def hash_de(motor: Engine, login: str) -> str:
    with motor.connect() as c:
        return c.execute(
            text("select senha_hash from credencial where login = :l"), {"l": login}
        ).scalar_one()


def ids_de(motor: Engine, tabela: str) -> set[UUID]:
    assert tabela in TABELAS
    with motor.connect() as c:
        return {linha[0] for linha in c.execute(text(f"select id from {tabela}"))}  # noqa: S608


def http_para(banco: Banco) -> TestClient:
    app = create_app(
        settings=Settings(_env_file=None, env="test", auth_secret_key=SEGREDO),
        relogio=RelogioFixo(AGORA),
        fabrica_de_uow=banco.fabrica,
        servico_de_senha=SENHAS_DE_TESTE,
    )
    return TestClient(app)


def entrar(http: TestClient, login: str, senha: str = SENHA_DEMO) -> dict[str, str]:
    r = http.post(f"{API}/auth/login", json={"login": login, "senha": senha})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def funcionario_externo(banco: Banco, login: str = "externo.um") -> UUID:
    """Um funcionário que não é da demonstração (criado pelo caso de uso real)."""
    criado = GerenciarFuncionarios(banco.fabrica, RelogioFixo(AGORA), SENHAS_DE_TESTE).criar(
        banco.admin_id,
        ComandoCriarFuncionario(
            "Externo Um", FuncaoFuncionario.RECEPCAO, frozenset(), login, "outra-senha-1234"
        ),
    )
    return criado.id


def chegada_externa(banco: Banco, placa: str, recepcionista: UUID) -> None:
    RegistrarChegada(banco.fabrica, RelogioFixo(AGORA)).executar(
        ComandoRegistrarChegada(
            placa=placa,
            transportadora="Transportadora Externa",
            motorista=DadosDoMotorista("Motorista Externo", "DOC-EXTERNO-1"),
            descricao_carga="Carga de outro uso",
            caracteristicas=[CaracteristicaCarga.COMUM],
            tipo=TipoOperacao.DESCARGA,
            documentacao_regular=True,
            exige_inspecao=False,
            responsavel_id=recepcionista,
        )
    )


# --- banco carregado uma vez ----------------------------------------------------------------------
@dataclass
class Carga:
    banco: Banco
    http: TestClient
    codigo: int
    saida: str
    erro: str
    antes_da_repeticao: dict[str, int]


@pytest.fixture(scope="module")
def carga() -> Iterator[Carga]:
    with banco_pronto() as banco:
        codigo, saida, erro = rodar(banco, *CONFIRMADO)
        depois = retrato(banco.motor)
        yield Carga(banco, http_para(banco), codigo, saida, erro, depois)


@pytest.fixture(scope="module")
def supervisao(carga: Carga) -> dict[str, str]:
    return entrar(carga.http, "demo.supervisora")


@pytest.fixture(scope="module")
def admin(carga: Carga) -> dict[str, str]:
    return entrar(carga.http, ADMIN_LOGIN, ADMIN_SENHA)


def _get(carga: Carga, cabecalho: dict[str, str], caminho: str, **params: Any) -> Any:
    r = carga.http.get(f"{API}{caminho}", headers=cabecalho, params=params)
    assert r.status_code == 200, f"{caminho}: {r.status_code} {r.text}"
    return r.json()


def _periodo(dias: int) -> dict[str, str]:
    fim = AGORA
    return {"de": (fim - timedelta(days=dias)).isoformat(), "ate": fim.isoformat()}


# --- primeira execução, totais e relacionamentos --------------------------------------------------
def test_a_primeira_execucao_termina_bem_e_resume_a_carga(carga: Carga):
    assert carga.codigo == 0, carga.erro
    assert "Demonstração completa carregada." in carga.saida
    assert "15 ativas e 70 históricas" in carga.saida


def test_totais_por_entidade(carga: Carga):
    atual = retrato(carga.banco.motor)
    for tabela, esperado in TOTAIS.items():
        assert atual[tabela] == esperado, tabela
    # o histórico imutável existe e é proporcional (ao menos um evento por operação)
    assert atual["historico_evento"] >= atual["operacao"]
    assert atual["inspecao"] > 0 and atual["alocacao"] > 0


def test_relacionamentos_consistentes(carga: Carga):
    m = carga.banco.motor
    sem_pai = {
        "operação sem caminhão": "select count(*) from operacao o left join caminhao c on c.id=o.caminhao_id where c.id is null",
        "operação sem motorista": "select count(*) from operacao o left join motorista m on m.id=o.motorista_id where m.id is null",
        "operação sem transportadora": "select count(*) from operacao o left join transportadora t on t.id=o.transportadora_id where t.id is null",
        "ocorrência sem operação": "select count(*) from ocorrencia x left join operacao o on o.id=x.operacao_id where o.id is null",
        "evento sem operação": "select count(*) from historico_evento e left join operacao o on o.id=e.operacao_id where o.id is null",
        "vaga sem área": "select count(*) from vaga v left join area a on a.id=v.area_id where a.id is null",
    }
    with m.connect() as c:
        for rotulo, sql in sem_pai.items():
            assert c.execute(text(sql)).scalar_one() == 0, rotulo
        # toda operação finalizada e não cancelada foi iniciada e tem ao menos uma alocação
        sem_alocacao = c.execute(
            text(
                "select count(*) from operacao o where o.estado='FINALIZADO' and not o.cancelada "
                "and not exists (select 1 from alocacao a where a.operacao_id=o.id)"
            )
        ).scalar_one()
        assert sem_alocacao == 0


def test_o_resumo_do_comando_bate_com_o_banco(carga: Carga):
    m = carga.banco.motor
    abertas = contar(m, "ocorrencia", "estado = 'ABERTA'")
    assert f"ocorrências {TOTAIS['ocorrencia']} ({abertas} abertas)" in carga.saida
    assert f"interrupções {TOTAIS['interrupcao']}" in carga.saida


# --- idempotência ---------------------------------------------------------------------------------
def test_segunda_execucao_nao_duplica_nada(carga: Carga):
    antes = retrato(carga.banco.motor)
    ids_antes = {t: ids_de(carga.banco.motor, t) for t in ("operacao", "funcionario", "vaga")}
    for _ in range(2):  # execuções sucessivas
        codigo, saida, erro = rodar(carga.banco, *CONFIRMADO)
        assert codigo == 0, erro
        assert "já está carregada" in saida and "Nada foi alterado" in saida
    assert retrato(carga.banco.motor) == antes == carga.antes_da_repeticao
    assert {t: ids_de(carga.banco.motor, t) for t in ids_antes} == ids_antes


def test_carregar_recursos_da_demonstracao_depois_da_carga_completa_nao_muda_nada(carga: Carga):
    antes = retrato(carga.banco.motor)
    CarregarRecursosDeDemonstracao(carga.banco.fabrica, RelogioFixo(AGORA)).executar()
    assert retrato(carga.banco.motor) == antes


# --- cenários C1 a C17 ----------------------------------------------------------------------------
ESTADO_POR_PLACA = {
    "DEM1A01": "AGUARDANDO_DOCUMENTACAO",  # C1
    "DEM1A02": "AGUARDANDO_DOCUMENTACAO",  # C7
    "DEM1A03": "AGUARDANDO_INSPECAO",  # C8 (pendente)
    "DEM1A04": "AGUARDANDO_INSPECAO",  # C8 (reprovada)
    "DEM1A05": "AGUARDANDO_ENTRADA",  # C3 refrigerada + prioritária
    "DEM1A06": "AGUARDANDO_ENTRADA",  # C4 perigosa
    "DEM1A07": "NO_PATIO",  # C2 comum esperando
    "DEM1A08": "NO_PATIO",  # C2 prioritária recém-chegada
    "DEM1A09": "AGUARDANDO_RECURSO",  # C5 frágil esperando equipamento
    "DEM1A10": "EM_OPERACAO",  # C5 frágil com o único equipamento
    "DEM1A11": "EM_OPERACAO",  # C4
    "DEM1A12": "EM_OPERACAO",  # C3
    "DEM1A13": "AGUARDANDO_RECURSO",  # C6 equipamento quebrado
    "DEM1A14": "AGUARDANDO_LIBERACAO",  # C12 pendência
    "DEM1A15": "AGUARDANDO_LIBERACAO",  # C9 cancelada
}


def test_cada_cenario_com_operacao_ativa_esta_no_estado_documentado(carga: Carga):
    with carga.banco.motor.connect() as c:
        linhas = c.execute(
            text(
                "select ca.placa, o.estado, o.cancelada from operacao o "
                "join caminhao ca on ca.id=o.caminhao_id where o.estado <> 'FINALIZADO'"
            )
        ).all()
    assert {p: e for p, e, _ in linhas} == ESTADO_POR_PLACA
    assert {p for p, _, cancelada in linhas if cancelada} == {"DEM1A15"}


def test_c1_a_c17_todos_os_cenarios_estao_cobertos_no_plano(carga: Carga):
    from app.application.demonstracao_completa.ativas import CENARIOS
    from app.application.demonstracao_completa.plano import construir_plano

    plano = construir_plano(AGORA, "America/Sao_Paulo")
    usados = {c for cenarios in plano.cenarios_por_placa.values() for c in cenarios}
    # C10, C11 e C13-C17 não têm uma placa só: são propriedades do conjunto (conferidas abaixo)
    assert set(CENARIOS) >= usados
    assert len(CENARIOS) == 17


def test_c2_fila_prioritaria_x_comum_com_justificativa(carga: Carga, supervisao):
    fila = _get(carga, supervisao, "/queue")
    assert [i["posicao"] for i in fila] == list(range(1, len(fila) + 1))
    pontos = [i["pontuacao"] for i in fila]
    assert pontos == sorted(pontos, reverse=True)
    for item in fila:
        assert item["operacao"]["estado"] in {
            "AGUARDANDO_ENTRADA",
            "NO_PATIO",
            "AGUARDANDO_RECURSO",
        }
        assert sum(f["pontos"] for f in item["fatores"]) == pytest.approx(item["pontuacao"])
    por_placa = {i["operacao"]["placa"]: i for i in fila}
    prioritaria, comum = por_placa["DEM1A08"], por_placa["DEM1A07"]
    assert "prioritária" in prioritaria["operacao"]["caracteristicas"]
    assert "prioritária" in {f["origem"] for f in prioritaria["fatores"]}
    assert comum["espera_minutos"] > prioritaria["espera_minutos"] + 60  # comum espera há horas
    assert prioritaria["posicao"] < comum["posicao"] or prioritaria["pontuacao"] > 0


def test_c3_c4_opcoes_de_entrada_trazem_vaga_livre_ocupada_manutencao_e_interditada(
    carga: Carga, supervisao
):
    ativas = {
        a["caminhao"]["placa"]: a for a in _get(carga, supervisao, "/operations/active-details")
    }
    opcoes = {}
    for placa in ("DEM1A05", "DEM1A06"):  # refrigerada e perigosa, aguardando entrada
        r = _get(carga, supervisao, f"/operations/{ativas[placa]['id']}/yard-entry-options")
        opcoes[placa] = r["vagas"]
    refrigerada = opcoes["DEM1A05"]
    assert any(v["disponivel"] for v in refrigerada)  # vaga livre na câmara fria
    assert {v["motivo"] for v in refrigerada} >= {
        "Ocupada",
        "Em manutenção",
        "Área sem refrigeração",
    }
    perigosa = opcoes["DEM1A06"]
    assert any(v["disponivel"] for v in perigosa)
    assert any("Ocupada" == v["motivo"] for v in perigosa)
    assert any("interdit" in (v["motivo"] or "").lower() for v in perigosa)  # área interditada
    assert any("não autorizada" in (v["motivo"] or "").lower() for v in perigosa)


def test_c5_c6_aguardando_recurso_e_equipamento_quebrado(carga: Carga, supervisao):
    ativas = {
        a["caminhao"]["placa"]: a for a in _get(carga, supervisao, "/operations/active-details")
    }
    assert ativas["DEM1A09"]["estado"] == "AGUARDANDO_RECURSO"  # frágil sem equipamento que aceite
    assert ativas["DEM1A13"]["estado"] == "AGUARDANDO_RECURSO"  # equipamento em manutenção
    recursos = _get(carga, supervisao, "/resources")
    quebrado = [e for e in recursos["equipamentos"] if e["estado"] == "EM_MANUTENCAO"]
    assert [e["nome"] for e in quebrado] == ["Empilhadeira 1"]
    assert contar(carga.banco.motor, "interrupcao") == TOTAIS["interrupcao"]
    assert contar(carga.banco.motor, "ocorrencia", "tipo = 'EQUIPAMENTO_QUEBRADO'") >= 1


def test_c7_c8_documentacao_irregular_e_inspecoes(carga: Carga, supervisao):
    ativas = {
        a["caminhao"]["placa"]: a for a in _get(carga, supervisao, "/operations/active-details")
    }
    assert ativas["DEM1A02"]["estado"] == "AGUARDANDO_DOCUMENTACAO"
    assert contar(carga.banco.motor, "ocorrencia", "tipo = 'DOCUMENTACAO_IRREGULAR'") >= 1
    with carga.banco.motor.connect() as c:
        resultados = {
            linha[0]
            for linha in c.execute(
                text(
                    "select distinct ca.placa from inspecao i join operacao o on o.id=i.operacao_id "
                    "join caminhao ca on ca.id=o.caminhao_id where o.estado='AGUARDANDO_INSPECAO'"
                )
            )
        }
    assert "DEM1A04" in resultados  # reprovada: tem inspeção registrada e segue aguardando
    assert "DEM1A03" not in resultados  # pendente: nenhuma inspeção ainda


def test_c9_cancelamento_com_motivo(carga: Carga):
    assert (
        contar(carga.banco.motor, "operacao", "cancelada and motivo_cancelamento is not null") >= 1
    )
    assert (
        contar(
            carga.banco.motor,
            "operacao",
            "cancelada and (motivo_cancelamento is null or motivo_cancelamento = '')",
        )
        == 0
    )


def test_c10_operador_sem_habilitacao_existe(carga: Carga):
    with carga.banco.motor.connect() as c:
        habilitacoes = dict(
            c.execute(text("select nome, cardinality(habilitacoes) from funcionario")).all()
        )
    assert habilitacoes["Rafael Moura"] == 0  # operador3: sem habilitação
    assert habilitacoes["Larissa Pires"] == 1  # só descarga
    assert habilitacoes["Bruno Tavares"] == 2  # carga e descarga


def test_c11_interdicao_e_manutencao_de_vaga_e_doca(carga: Carga, supervisao):
    recursos = _get(carga, supervisao, "/resources")
    assert [a["nome"] for a in recursos["areas"] if a["interditada"]] == ["Área de contingência"]
    assert [v["codigo"] for v in recursos["vagas"] if v["estado"] == "EM_MANUTENCAO"] == ["V-11"]
    assert [d["codigo"] for d in recursos["docas"] if d["estado"] == "EM_MANUTENCAO"] == ["D-07"]
    area = next(a for a in recursos["areas"] if a["interditada"])
    assert area["motivo_interdicao"] == cat.MOTIVO_DA_INTERDICAO


def test_c12_pendencias_de_finalizadas_sao_tres(carga: Carga):
    pendentes = contar(
        carga.banco.motor,
        "operacao",
        "estado = 'FINALIZADO' and exists (select 1 from ocorrencia x where x.operacao_id = operacao.id and x.estado = 'ABERTA')",
    )
    assert pendentes == 3


def test_c13_placa_com_operacao_ativa_e_motorista_com_duas_transportadoras(
    carga: Carga, supervisao
):
    with carga.banco.motor.connect() as c:
        linha = c.execute(
            text(
                "select motorista_id from operacao group by motorista_id "
                "having count(distinct transportadora_id) = 2"
            )
        ).all()
    assert len(linha) >= 1
    transportadoras = _get(carga, supervisao, f"/drivers/{linha[0][0]}/carriers")
    assert len(transportadoras["transportadoras"]) == 2
    # a placa de uma operação ativa não aceita nova chegada (autopreenchimento + bloqueio)
    r = carga.http.get(f"{API}/operations/active-details", headers=supervisao)
    assert any(a["caminhao"]["placa"] == "DEM1A01" for a in r.json())


def test_c14_relatorios_de_7_e_30_dias(carga: Carga, supervisao):
    sete = _get(carga, supervisao, "/reports/summary", **_periodo(7))
    trinta = _get(carga, supervisao, "/reports/summary", **_periodo(30))
    for r in (sete, trinta):
        assert r["finalizadas"] == r["concluidas"] + r["canceladas"] > 0
        assert r["caminhoes_atendidos"] > 0
        assert r["tempo_medio_operado_minutos"] is not None
        assert r["espera_media_ate_inicio_minutos"] is not None
        assert sum(r["ocorrencias_por_tipo"].values()) > 0
        assert r["interrupcoes"] > 0
        assert len(r["maiores_esperas"]) > 0
        assert r["canceladas"] > 0
    assert trinta["finalizadas"] == TOTAIS["operacao"] - 15  # todo o histórico cabe em 30 dias
    assert trinta["finalizadas"] > sete["finalizadas"]


def test_c15_funcionarios_filtros_inativo_e_sem_acesso(carga: Carga, admin):
    todos = _get(carga, admin, "/employees")
    assert len(todos) == TOTAIS["funcionario"]
    assert {f["funcao"] for f in todos} >= {
        "ADMINISTRADOR",
        "SUPERVISOR",
        "RECEPCAO",
        "INSPETOR",
        "OPERADOR",
    }
    assert sorted(f["nome"] for f in todos if not f["ativo"]) == ["Tiago Brandão"]
    # cada login de demonstração entra; o inativo e o sem acesso não
    for login in cat.LOGINS:
        r = carga.http.post(f"{API}/auth/login", json={"login": login, "senha": SENHA_DEMO})
        assert r.status_code == (401 if login == "demo.inativo" else 200), login
    assert contar(carga.banco.motor, "credencial") == TOTAIS["credencial"]


def test_c16_ocorrencias_com_paginacao(carga: Carga, supervisao):
    primeira = _get(carga, supervisao, "/occurrences", limite=20, deslocamento=0)
    segunda = _get(carga, supervisao, "/occurrences", limite=20, deslocamento=20)
    assert primeira["total"] == segunda["total"] == TOTAIS["ocorrencia"] > 50
    assert primeira["abertas"] + primeira["resolvidas"] == primeira["total"]
    ids1 = {i["ocorrencia"]["id"] for i in primeira["itens"]}
    ids2 = {i["ocorrencia"]["id"] for i in segunda["itens"]}
    assert len(ids1) == len(ids2) == 20 and not ids1 & ids2
    so_abertas = _get(carga, supervisao, "/occurrences", estado="ABERTA", limite=100)
    assert so_abertas["total"] == primeira["abertas"]


def test_c17_caminhao_recorrente_tem_mais_de_20_viagens(carga: Carga, supervisao):
    historico = _get(carga, supervisao, "/operations/history", placa="DEM1A01", limite=100)
    assert len(historico["itens"]) > 20
    estados = {i["estado"] for i in historico["itens"]}
    assert "FINALIZADO" in estados


def test_dashboard_reflete_o_terminal_carregado(carga: Carga, supervisao):
    d = _get(carga, supervisao, "/dashboard")
    assert d["operacoes_ativas"] == 15
    assert sum(d["operacoes_por_estado"].values()) == 15
    assert d["areas_interditadas"] == 1
    assert d["fila_tamanho"] == len(_get(carga, supervisao, "/queue"))
    assert d["vagas"]["por_estado"].get("EM_MANUTENCAO") == 1
    assert d["equipamentos"]["por_estado"].get("EM_MANUTENCAO") == 1


def test_equipamentos_restritos_e_compatibilidade(carga: Carga):
    with carga.banco.motor.connect() as c:
        linhas = c.execute(
            text("select nome, tipos_compativeis::text, aceita_carga_fragil from equipamento")
        ).all()
    assert any(frag for _, _, frag in linhas)  # há quem aceite carga frágil
    assert any(not frag for _, _, frag in linhas)  # e quem não aceite
    assert any(
        "CARGA" not in tipos or "DESCARGA" not in tipos for _, tipos, _ in linhas
    )  # tipo restrito


# --- segurança e logs -----------------------------------------------------------------------------
def test_a_senha_nao_aparece_na_saida_nem_no_banco_em_claro(carga: Carga):
    assert SENHA_DEMO not in carga.saida + carga.erro
    for login in cat.LOGINS:
        armazenada = hash_de(carga.banco.motor, login)
        assert SENHA_DEMO not in armazenada and armazenada.startswith("$argon2")


def test_o_banco_nao_aparece_na_saida(carga: Carga):
    assert carga.banco.url not in carga.saida + carga.erro
    assert "postgresql" not in (carga.saida + carga.erro).lower()


# --- bancos descartáveis: recusas e condições inseguras -------------------------------------------
def test_recusa_sem_a_confirmacao_e_nao_le_a_senha_nem_grava():
    with banco_pronto() as b:
        antes = retrato(b.motor)
        codigo, saida, erro = rodar(b)  # sem --confirmo-ambiente-de-demonstracao
        assert codigo == 2 and "--confirmo-ambiente-de-demonstracao" in erro
        assert "Nada foi gravado" in erro
        assert retrato(b.motor) == antes


def test_producao_exige_a_segunda_confirmacao():
    with banco_pronto() as b:
        antes = retrato(b.motor)
        codigo, _, erro = rodar(b, *CONFIRMADO, env="production")
        assert codigo == 1 and "--confirmo-producao-dedicada" in erro
        assert retrato(b.motor) == antes


def test_producao_dedicada_com_as_duas_confirmacoes_e_senha_pela_variavel_de_ambiente():
    with banco_pronto() as b:
        codigo, saida, erro = rodar(
            b,
            *CONFIRMADO,
            "--confirmo-producao-dedicada",
            env="production",
            por_stdin=False,
            ambiente={cli.VARIAVEL_DA_SENHA_DE_DEMONSTRACAO: SENHA_DEMO},
        )
        assert codigo == 0, erro
        assert retrato(b.motor)["operacao"] == TOTAIS["operacao"]
        assert SENHA_DEMO not in saida + erro
        # a senha da variável chegou ao hash: o login funciona
        entrar(http_para(b), "demo.supervisora")


@pytest.mark.parametrize("senha", ["abc123", "x" * 129])
def test_senha_invalida_e_recusada_antes_de_gravar(senha: str):
    with banco_pronto() as b:
        antes = retrato(b.motor)
        codigo, saida, erro = rodar(b, *CONFIRMADO, senha=senha)
        assert codigo == 1
        assert retrato(b.motor) == antes
        assert senha not in saida + erro


def test_sem_administrador_a_carga_e_recusada():
    with banco_temporario() as url:
        atualizar(url)
        motor = criar_engine(url)
        try:
            b = Banco(url, motor, criar_fabrica_de_uow(motor), UUID(int=0))
            antes = retrato(motor)
            codigo, _, erro = rodar(b, *CONFIRMADO)
            assert codigo == 1 and "administrador" in erro.lower()
            assert retrato(motor) == antes
        finally:
            motor.dispose()


def test_operacao_fora_do_conjunto_da_demonstracao_bloqueia_a_carga():
    with banco_pronto() as b:
        recepcao = funcionario_externo(b)
        chegada_externa(b, "XYZ9Z99", recepcao)
        antes = retrato(b.motor)
        codigo, _, erro = rodar(b, *CONFIRMADO)
        assert codigo == 1 and "Diagnóstico" in erro
        assert retrato(b.motor) == antes  # nada gravado, nada apagado


def test_funcionario_externo_bloqueia_a_carga_e_nao_e_alterado():
    with banco_pronto() as b:
        funcionario_externo(b)
        antes = retrato(b.motor)
        hash_admin = hash_de(b.motor, ADMIN_LOGIN)
        codigo, _, erro = rodar(b, *CONFIRMADO)
        assert codigo == 1 and "Diagnóstico" in erro
        assert retrato(b.motor) == antes
        assert hash_de(b.motor, ADMIN_LOGIN) == hash_admin


def test_recurso_fora_do_estado_inicial_bloqueia_a_carga():
    with banco_pronto() as b:
        CarregarRecursosDeDemonstracao(b.fabrica, RelogioFixo(AGORA)).executar()
        with b.motor.begin() as c:
            c.execute(text("update vaga set em_manutencao = true where codigo = 'V-01'"))
        antes = retrato(b.motor)
        codigo, _, erro = rodar(b, *CONFIRMADO)
        assert codigo == 1 and "não estão no estado inicial" in erro
        assert retrato(b.motor) == antes


def test_conflito_de_cadastro_e_diagnosticado_como_inconsistente():
    with banco_pronto() as b:
        recepcao = funcionario_externo(b)
        chegada_externa(
            b, cat.placa_do_caminhao(3), recepcao
        )  # placa da demonstração, outra operação
        antes = retrato(b.motor)
        codigo, _, erro = rodar(b, *CONFIRMADO)
        assert codigo == 1
        assert "inconsistente" in erro.lower() or "bloque" in erro.lower() or "Diagnóstico" in erro
        assert retrato(b.motor) == antes


def test_carga_parcial_e_detectada_e_preservada_sem_completar():
    with banco_pronto() as b:
        gestao = GerenciarFuncionarios(b.fabrica, RelogioFixo(AGORA), SENHAS_DE_TESTE)
        gestao.criar(
            b.admin_id,
            ComandoCriarFuncionario(
                "Helena Duarte",
                FuncaoFuncionario.SUPERVISOR,
                frozenset(),
                "demo.supervisora",
                "outra-senha-1234",
            ),
        )
        antes = retrato(b.motor)
        hash_antes = hash_de(b.motor, "demo.supervisora")
        codigo, _, erro = rodar(b, *CONFIRMADO)
        assert codigo == 1 and "Diagnóstico" in erro
        assert retrato(b.motor) == antes  # não completou
        assert hash_de(b.motor, "demo.supervisora") == hash_antes  # não sobrescreveu


def test_nao_apaga_nem_sobrescreve_o_que_ja_existia():
    with banco_pronto() as b:
        CarregarRecursosDeDemonstracao(b.fabrica, RelogioFixo(AGORA)).executar()
        areas, vagas = ids_de(b.motor, "area"), ids_de(b.motor, "vaga")
        hash_admin = hash_de(b.motor, ADMIN_LOGIN)
        codigo, _, erro = rodar(b, *CONFIRMADO)
        assert codigo == 0, erro
        assert areas <= ids_de(b.motor, "area") and vagas <= ids_de(b.motor, "vaga")
        assert hash_de(b.motor, ADMIN_LOGIN) == hash_admin
        assert contar(b.motor, "funcionario") == TOTAIS["funcionario"]


def test_falha_no_meio_desfaz_tudo_e_nao_vaza_detalhes():
    segredo = "segredo-que-nao-pode-vazar-9999"
    chamadas = {"n": 0}
    original = linha_do_tempo.LinhaDoTempo.ir_para

    def falha_na_trigesima(self, instante):  # noqa: ANN001
        chamadas["n"] += 1
        if chamadas["n"] == 30:
            raise RuntimeError(segredo)
        return original(self, instante)

    with banco_pronto() as b:
        antes = retrato(b.motor)
        hash_admin = hash_de(b.motor, ADMIN_LOGIN)
        with patch.object(linha_do_tempo.LinhaDoTempo, "ir_para", falha_na_trigesima):
            codigo, saida, erro = rodar(b, *CONFIRMADO)
        assert chamadas["n"] >= 30
        assert codigo == 1
        assert "RuntimeError" in erro and "nada foi gravado" in erro
        assert segredo not in saida + erro and SENHA_DEMO not in saida + erro
        assert (
            retrato(b.motor) == antes
        )  # tudo ou nada: nem os recursos nem os funcionários ficaram
        assert hash_de(b.motor, ADMIN_LOGIN) == hash_admin
        # e o banco continua carregável depois da falha
        codigo, _, erro = rodar(b, *CONFIRMADO)
        assert codigo == 0, erro


def test_o_comando_antigo_de_recursos_continua_igual():
    with banco_pronto() as b:
        saida = io.StringIO()
        with redirect_stdout(saida):
            codigo = cli.executar(["carregar-recursos-demonstracao"], fabrica=b.fabrica)
        assert codigo == 0 and "Criados" in saida.getvalue()
        assert contar(b.motor, "operacao") == 0 and contar(b.motor, "funcionario") == 1


def test_carga_parcial_de_recursos_e_recusada_sem_completar():
    with banco_pronto() as b:
        CarregarRecursosDeDemonstracao(b.fabrica, RelogioFixo(AGORA)).executar()
        ctx = Contexto(instante=AGORA)
        with b.fabrica() as uow:  # só UMA das áreas adicionais: uma carga interrompida
            recursos = uow.recursos.carregar(bloquear=True)
            recursos.areas.append(Area(ctx.novo_id(), "Pátio B", False, False))
            uow.recursos.salvar(recursos, ctx.instante)
            confirmar_se_consistente(uow, [], recursos)
        antes = retrato(b.motor)
        codigo, _, erro = rodar(b, *CONFIRMADO)
        assert codigo == 1
        assert "Recursos adicionais: parcial" in erro
        assert retrato(b.motor) == antes  # não completou as vagas, docas e equipamentos que faltam


def _desativar_livres_da_demonstracao(b: Banco) -> list[tuple[str, str, str]]:
    """Desativa, pelo caso de uso real do RF10, um recurso livre de cada tipo: um do seed base e um
    do adicional. Devolve (tabela, coluna, valor) de cada um."""
    from app.application.casos_de_uso import ComandoDesativarRecurso, DesativarRecurso
    from app.domain.tipos import TipoRecurso

    alvos = [
        (TipoRecurso.VAGA, "vaga", "codigo", "V-05"),  # base
        (TipoRecurso.VAGA, "vaga", "codigo", "V-10"),  # adicional
        (TipoRecurso.DOCA, "doca", "codigo", "D-01"),  # base
        (TipoRecurso.DOCA, "doca", "codigo", "D-06"),  # adicional
        (TipoRecurso.EQUIPAMENTO, "equipamento", "nome", "Ponte rolante 1"),  # base
        (TipoRecurso.EQUIPAMENTO, "equipamento", "nome", "Esteira de carga 1"),  # adicional
    ]
    caso = DesativarRecurso(b.fabrica, RelogioFixo(AGORA))
    for tipo, tabela, coluna, valor in alvos:
        with b.motor.connect() as c:
            id_ = c.execute(
                text(f"select id from {tabela} where {coluna} = :v"),  # noqa: S608
                {"v": valor},
            ).scalar_one()
        caso.executar(ComandoDesativarRecurso(b.admin_id, tipo, id_))
    return [(t, c, v) for _, t, c, v in alvos]


def test_repetir_a_carga_depois_de_desativar_recursos_da_demonstracao_nao_muda_nada():
    with banco_pronto() as b:
        codigo, _, erro = rodar(b, *CONFIRMADO)
        assert codigo == 0, erro
        alvos = _desativar_livres_da_demonstracao(b)
        antes = retrato(b.motor)

        codigo, saida, erro = rodar(b, *CONFIRMADO)

        assert codigo == 0, erro
        assert "já está carregada" in saida and "Nada foi alterado" in saida
        assert retrato(b.motor) == antes  # nada recriado nem duplicado
        for tabela, coluna, valor in alvos:  # cada um continua uma única linha, desativada
            with b.motor.connect() as c:
                linhas = c.execute(
                    text(f"select ativo from {tabela} where {coluna} = :v"),  # noqa: S608
                    {"v": valor},
                ).all()
            assert [tuple(x) for x in linhas] == [(False,)], (tabela, valor)


def test_codigo_da_demonstracao_ja_desativado_antes_da_carga_recusa_sem_gravar():
    """Um código reservado por recurso desativado não pode ser recriado: a carga ainda não
    aconteceu, então recusa com o diagnóstico em vez de seguir e falhar no meio."""
    from app.application.casos_de_uso import ComandoDesativarRecurso, DesativarRecurso
    from app.domain.tipos import TipoRecurso

    with banco_pronto() as b:
        CarregarRecursosDeDemonstracao(b.fabrica, RelogioFixo(AGORA)).executar()
        with b.motor.connect() as c:
            vaga = c.execute(text("select id from vaga where codigo = 'V-03'")).scalar_one()
        DesativarRecurso(b.fabrica, RelogioFixo(AGORA)).executar(
            ComandoDesativarRecurso(b.admin_id, TipoRecurso.VAGA, vaga)
        )
        antes = retrato(b.motor)

        codigo, _, erro = rodar(b, *CONFIRMADO)

        assert codigo == 1
        assert "Recursos adicionais: parcial" in erro
        assert retrato(b.motor) == antes


def test_carga_parcial_de_operacoes_e_recusada_sem_completar():
    with banco_pronto() as b:
        # uma operação em placa da demonstração (a DEM1A02 deveria ter 4): histórico incompleto
        chegada_externa(b, "DEM1A02", b.admin_id)
        antes = retrato(b.motor)
        codigo, _, erro = rodar(b, *CONFIRMADO)
        assert codigo == 1
        assert "Histórico e relatórios (C14, C16, C17): parcial" in erro
        assert "DEM1A02: esperadas 4 operações, há 1." in erro
        assert retrato(b.motor) == antes


# --- cobertura funcional que escreve no banco carregado (por último, de propósito) ----------------
def test_funcionaria_sem_acesso_ganha_acesso_e_entra(carga: Carga, admin):
    todos = _get(carga, admin, "/employees")
    debora = next(f for f in todos if f["nome"] == "Débora Freitas")
    r = carga.http.post(
        f"{API}/employees/{debora['id']}/access",
        headers=admin,
        json={"login": "demo.debora", "senha": SENHA_DEMO},
    )
    assert r.status_code == 204, r.text
    entrar(carga.http, "demo.debora")


def test_operador_habilitado_inicia_a_operacao_no_patio_e_o_sem_habilitacao_nao(
    carga: Carga, supervisao
):
    ativas = {
        a["caminhao"]["placa"]: a for a in _get(carga, supervisao, "/operations/active-details")
    }
    alvo = ativas["DEM1A07"]  # C2: no pátio, descarga comum
    sem_habilitacao = entrar(carga.http, "demo.operador3")
    r = carga.http.post(f"{API}/operations/{alvo['id']}/start", headers=sem_habilitacao)
    assert r.status_code in (403, 409, 422), r.text  # recusado: nada mudou
    assert _get(carga, supervisao, f"/operations/{alvo['id']}")["estado"] == "NO_PATIO"
    habilitado = entrar(carga.http, "demo.operador1")
    r = carga.http.post(f"{API}/operations/{alvo['id']}/start", headers=habilitado)
    assert r.status_code == 200, r.text
    assert _get(carga, supervisao, f"/operations/{alvo['id']}")["estado"] == "EM_OPERACAO"


def test_recepcao_nao_resolve_ocorrencia_e_supervisao_resolve(carga: Carga, supervisao):
    abertas = _get(carga, supervisao, "/occurrences", estado="ABERTA", limite=1)["itens"][0]
    op, oc = abertas["operacao"]["id"], abertas["ocorrencia"]["id"]
    recepcao = entrar(carga.http, "demo.recepcao1")
    r = carga.http.post(
        f"{API}/operations/{op}/occurrences/{oc}/resolve", headers=recepcao, json={}
    )
    assert r.status_code == 403, r.text
    r = carga.http.post(
        f"{API}/operations/{op}/occurrences/{oc}/resolve", headers=supervisao, json={}
    )
    assert r.status_code == 200, r.text


def _ativas_por_placa(carga: Carga, cabecalho: dict[str, str]) -> dict[str, Any]:
    return {a["caminhao"]["placa"]: a for a in _get(carga, cabecalho, "/operations/active-details")}


def test_depois_de_usar_a_demonstracao_repetir_o_comando_nao_grava_nada(carga: Carga):
    """Os testes acima já iniciaram operação e resolveram ocorrência; a carga segue reconhecível.

    A quantidade de operações por placa é a mesma, então o comando responde "já carregada" e não
    restaura o estado inicial das operações. (Fica antes do C13, que cria uma operação a mais.)
    """
    antes = retrato(carga.banco.motor)
    ids = ids_de(carga.banco.motor, "operacao")
    codigo, saida, erro = rodar(carga.banco, *CONFIRMADO)
    assert codigo == 0, erro
    assert "já está carregada" in saida and "Nada foi alterado" in saida
    assert retrato(carga.banco.motor) == antes
    assert ids_de(carga.banco.motor, "operacao") == ids


def test_c13_placa_com_operacao_ativa_e_recusada_e_placa_cadastrada_e_aceita(
    carga: Carga,
):
    recepcao = entrar(carga.http, "demo.recepcao1")
    corpo = {
        "placa": "DEM1A01",
        "transportadora": "Translog Norte",
        "motorista": {"nome": "Cláudio Rocha", "documento": cat.documento_do_motorista(9)},
        "descricao_carga": "Carga de teste",
        "caracteristicas": ["comum"],
        "tipo": "descarga",
        "documentacao_regular": True,
        "exige_inspecao": False,
    }
    r = carga.http.post(f"{API}/operations", headers=recepcao, json=corpo)
    assert r.status_code == 409 and "já possui uma operação ativa" in r.text
    r = carga.http.post(f"{API}/operations", headers=recepcao, json=corpo | {"placa": "DEM1A16"})
    assert r.status_code == 201, r.text
    assert r.json()["caminhao"]["placa"] == "DEM1A16"
    assert contar(carga.banco.motor, "caminhao") == TOTAIS["caminhao"]  # reaproveitou o cadastro


def test_c6_supervisao_tira_o_equipamento_da_manutencao_e_o_operador_retoma(
    carga: Carga, supervisao
):
    ativas = _ativas_por_placa(carga, supervisao)
    recursos = _get(carga, supervisao, "/resources")
    quebrado = next(e for e in recursos["equipamentos"] if e["nome"] == "Empilhadeira 1")
    operador = entrar(carga.http, "demo.operador1")
    # sem a supervisão, a recepção não mexe na manutenção
    r = carga.http.put(
        f"{API}/resources/equipment/{quebrado['id']}/maintenance",
        headers=entrar(carga.http, "demo.recepcao1"),
        json={"em_manutencao": False},
    )
    assert r.status_code == 403
    r = carga.http.put(
        f"{API}/resources/equipment/{quebrado['id']}/maintenance",
        headers=supervisao,
        json={"em_manutencao": False},
    )
    assert r.status_code == 200, r.text
    r = carga.http.post(f"{API}/operations/{ativas['DEM1A13']['id']}/start", headers=operador)
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "EM_OPERACAO"


def test_c5_ao_finalizar_a_fragil_em_operacao_a_que_esperava_consegue_equipamento(
    carga: Carga, supervisao
):
    ativas = _ativas_por_placa(carga, supervisao)
    assert ativas["DEM1A09"]["estado"] == "AGUARDANDO_RECURSO"
    operador = entrar(carga.http, "demo.operador1")
    r = carga.http.post(f"{API}/operations/{ativas['DEM1A10']['id']}/finish", headers=operador)
    assert r.status_code == 200, r.text
    r = carga.http.post(f"{API}/operations/{ativas['DEM1A09']['id']}/start", headers=operador)
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "EM_OPERACAO"


def test_operacao_a_mais_numa_placa_da_demonstracao_vira_conflito_depois_do_uso(carga: Carga):
    """Depois do C13 (chegada aceita em DEM1A16, que passa a ter 4 operações) a carga é inconsistente."""
    antes = retrato(carga.banco.motor)
    codigo, _, erro = rodar(carga.banco, *CONFIRMADO)
    assert codigo == 1
    assert "DEM1A16: esperadas 3 operações, há 4." in erro
    assert retrato(carga.banco.motor) == antes
