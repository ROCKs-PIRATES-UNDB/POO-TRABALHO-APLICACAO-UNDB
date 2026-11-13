"""Garante a regra de dependência entre camadas (ver ``app/__init__.py``).

Lê os ``import`` por análise estática (AST), sem executar o código.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

RAIZ_APP = Path(__file__).resolve().parents[2] / "app"

# camada -> prefixos de módulo que ela NÃO pode importar
PROIBIDO = {
    "domain": (
        "fastapi", "starlette", "pydantic", "sqlalchemy", "alembic", "psycopg",
        "app.api", "app.application", "app.infrastructure",
    ),
    "application": (
        "fastapi", "starlette", "sqlalchemy", "alembic", "psycopg",
        "app.api", "app.infrastructure",
    ),
    "infrastructure": ("fastapi", "starlette", "app.api"),
}


def _importados(arquivo: Path) -> set[str]:
    arvore = ast.parse(arquivo.read_text(encoding="utf-8"))
    nomes: set[str] = set()
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            nomes.update(alias.name for alias in no.names)
        elif isinstance(no, ast.ImportFrom) and no.level == 0 and no.module:
            nomes.add(no.module)
    return nomes


def _viola(modulo: str, prefixo: str) -> bool:
    return modulo == prefixo or modulo.startswith(prefixo + ".")


@pytest.mark.parametrize("camada", sorted(PROIBIDO))
def test_camada_respeita_a_regra_de_dependencia(camada: str):
    arquivos = sorted((RAIZ_APP / camada).rglob("*.py"))
    assert arquivos, f"nenhum arquivo encontrado em app/{camada}"
    violacoes = [
        f"{arquivo.relative_to(RAIZ_APP.parent)} importa {modulo}"
        for arquivo in arquivos
        for modulo in _importados(arquivo)
        for prefixo in PROIBIDO[camada]
        if _viola(modulo, prefixo)
    ]
    assert not violacoes, "\n".join(violacoes)


def test_o_verificador_detecta_uma_violacao(tmp_path: Path):
    """Garante que o teste acima não passa por não enxergar nada."""
    ruim = tmp_path / "ruim.py"
    ruim.write_text("import sqlalchemy\nfrom app.api.v1 import health\n", encoding="utf-8")
    assert _importados(ruim) == {"sqlalchemy", "app.api.v1"}
    assert _viola("app.api.v1", "app.api")
    assert not _viola("app.apix", "app.api")
