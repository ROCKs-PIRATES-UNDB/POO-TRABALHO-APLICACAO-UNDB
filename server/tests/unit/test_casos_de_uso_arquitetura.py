"""Regras estruturais dos casos de uso (B5), conferidas por AST.

1. Nenhum caso de uso chama ``.commit()`` à mão: a confirmação acontece num único ponto, depois de
   ``confirmar_se_consistente`` (B4.1). Quem confirma é ``confirmar_se_consistente``.
2. Todo caso de uso que MUDA dados (``salvar``/``adicionar``) chama ``confirmar_se_consistente``.
3. As rotas não abrem sessão nem unidade de trabalho: isso é do caso de uso.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2] / "app"
CASOS = sorted(
    p
    for p in (RAIZ / "application" / "casos_de_uso").glob("*.py")
    if p.name not in {"__init__.py", "visao.py"}
)
MUTANTES = {
    "registrar_chegada.py",
    "validar_documentacao.py",
    "registrar_inspecao.py",
    "autorizar_entrada.py",
    # B6 e B7
    "execucao.py",
    "ocorrencias.py",
    "recursos_admin.py",
    # RF10
    "capacidade.py",
}


def _chamadas(codigo: str) -> list[ast.Call]:
    return [n for n in ast.walk(ast.parse(codigo)) if isinstance(n, ast.Call)]


def _nome(chamada: ast.Call) -> str:
    f = chamada.func
    return f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")


def commits_diretos(codigo: str) -> list[int]:
    return [c.lineno for c in _chamadas(codigo) if _nome(c) in {"commit", "rollback"}]


def muda_dados(codigo: str) -> bool:
    return any(_nome(c) in {"salvar", "adicionar"} for c in _chamadas(codigo))


def confere_invariantes(codigo: str) -> bool:
    return any(_nome(c) == "confirmar_se_consistente" for c in _chamadas(codigo))


@pytest.mark.parametrize("arquivo", CASOS, ids=lambda p: p.name)
def test_caso_de_uso_nao_confirma_nem_desfaz_a_mao(arquivo: Path):
    assert commits_diretos(arquivo.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("arquivo", CASOS, ids=lambda p: p.name)
def test_caso_que_muda_dados_confere_as_invariantes(arquivo: Path):
    codigo = arquivo.read_text(encoding="utf-8")
    if muda_dados(codigo):
        assert confere_invariantes(codigo)
    else:
        assert arquivo.name not in MUTANTES


def test_os_casos_que_mudam_dados_foram_reconhecidos():
    reconhecidos = {p.name for p in CASOS if muda_dados(p.read_text(encoding="utf-8"))}
    assert reconhecidos == MUTANTES


@pytest.mark.parametrize("nome", ["consultar_operacao.py", "consultas.py"])
def test_consulta_nao_grava_nada(nome: str):
    codigo = (RAIZ / "application" / "casos_de_uso" / nome).read_text(encoding="utf-8")
    assert not muda_dados(codigo) and commits_diretos(codigo) == []


def test_toda_acao_da_matriz_tem_um_caso_de_uso_que_a_verifica():
    """Nenhuma ação da matriz (D4-P) fica sem quem a confira: o nome da constante aparece em
    algum caso de uso (ou em ``acesso.py``, para a gestão de funcionários)."""
    from app.domain import permissoes as p

    constantes = {
        nome
        for nome, valor in vars(p).items()
        if nome.isupper() and isinstance(valor, str) and valor in p.POLITICA_VIGENTE.acoes
    }
    assert constantes, "nenhuma constante de ação encontrada"
    fontes = [
        *(RAIZ / "application" / "casos_de_uso").glob("*.py"),
        RAIZ / "application" / "acesso.py",
    ]
    texto = "\n".join(f.read_text(encoding="utf-8") for f in fontes)
    sem_dono = sorted(c for c in constantes if c not in texto)
    assert sem_dono == []


@pytest.mark.parametrize("arquivo", sorted((RAIZ / "api").rglob("*.py")), ids=lambda p: p.name)
def test_a_api_nao_abre_transacao_nem_sessao(arquivo: Path):
    nomes = {_nome(c) for c in _chamadas(arquivo.read_text(encoding="utf-8"))}
    assert not nomes & {
        "commit",
        "rollback",
        "Session",
        "sessionmaker",
        "begin",
        "criar_fabrica_de_uow",
    } - {"criar_fabrica_de_uow" if arquivo.name == "main.py" else ""}


def test_os_detectores_enxergam_o_que_procuram():
    ruim = "def f(uow):\n    uow.operacoes.salvar(x)\n    uow.commit()\n"
    assert commits_diretos(ruim) == [3]
    assert muda_dados(ruim) and not confere_invariantes(ruim)
    bom = "def f(uow):\n    uow.operacoes.salvar(x)\n    confirmar_se_consistente(uow, [x], r)\n"
    assert commits_diretos(bom) == [] and confere_invariantes(bom)
