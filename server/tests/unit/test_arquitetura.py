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
        "fastapi",
        "starlette",
        "pydantic",
        "sqlalchemy",
        "alembic",
        "psycopg",
        "app.api",
        "app.application",
        "app.infrastructure",
    ),
    "application": (
        "fastapi",
        "starlette",
        "sqlalchemy",
        "alembic",
        "psycopg",
        # D5-R: a aplicação conhece só as PORTAS de senha e de token, nunca a tecnologia.
        "argon2",
        "jwt",
        "app.api",
        "app.infrastructure",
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


# --- ciclo de vida da operação: uma porta só (A-02) ------------------------------------------
# Métodos de ``Operacao`` que mudam a etapa e têm efeito sobre vaga, doca ou equipamento. Quem
# está fora do domínio chama ``ServicoDominioTerminal`` (ou o Proxy), que muda a operação e os
# recursos juntos. ``interromper`` continua sendo o nome do método do serviço; o de ``Operacao``
# é ``registrar_interrupcao`` (ver ``test_operacao_nao_tem_interromper``).
CICLO_DE_VIDA_PROIBIDO_FORA_DO_DOMINIO = frozenset(
    {
        "registrar_entrada_no_patio",
        "registrar_inicio",
        "registrar_espera_por_recurso",
        "registrar_cancelamento",
        "registrar_finalizacao",
        "registrar_liberacao",
        "registrar_interrupcao",
        "interromper",
    }
)
# ``interromper`` é o nome da ação no serviço; só a chamada em objeto que não é o serviço é um
# desvio (o teste não distingue o receptor), então ele é checado pelo nome da variável.
RECEPTORES_DO_SERVICO = frozenset({"servico", "servicos", "protegido", "self"})


def _chamadas_proibidas(arquivo: Path) -> list[str]:
    arvore = ast.parse(arquivo.read_text(encoding="utf-8"))
    achadas: list[str] = []
    for no in ast.walk(arvore):
        if not (isinstance(no, ast.Call) and isinstance(no.func, ast.Attribute)):
            continue
        nome = no.func.attr
        if nome not in CICLO_DE_VIDA_PROIBIDO_FORA_DO_DOMINIO:
            continue
        receptor = no.func.value
        # ``self.servico.interromper(...)`` / ``servico.interromper(...)``: é a porta, não o desvio.
        if nome == "interromper" and _nome_do_receptor(receptor) in RECEPTORES_DO_SERVICO:
            continue
        achadas.append(f"{arquivo.name}:{no.lineno} chama .{nome}()")
    return achadas


def _nome_do_receptor(no: ast.expr) -> str:
    if isinstance(no, ast.Name):
        return no.id
    if isinstance(no, ast.Attribute):
        return no.attr
    return ""


@pytest.mark.parametrize("camada", ["application", "api"])
def test_fora_do_dominio_ninguem_chama_o_ciclo_de_vida_direto(camada: str):
    pasta = RAIZ_APP / camada
    arquivos = sorted(pasta.rglob("*.py"))
    assert arquivos, f"nenhum arquivo encontrado em app/{camada}"
    violacoes = [v for arquivo in arquivos for v in _chamadas_proibidas(arquivo)]
    assert not violacoes, "\n".join(violacoes)


def test_o_verificador_de_ciclo_de_vida_detecta_o_desvio(tmp_path: Path):
    """Sem isto o teste acima passaria mesmo que o verificador não enxergasse nada."""
    ruim = tmp_path / "caso_de_uso.py"
    ruim.write_text(
        "def finalizar(operacao, servico, ctx, quem):\n"
        "    operacao.registrar_finalizacao(ctx, quem.id)\n"
        "    operacao.registrar_cancelamento('x', ctx)\n"
        "    operacao.registrar_inicio(ctx)\n"
        "    operacao.registrar_liberacao(ctx)\n"
        "    operacao.registrar_entrada_no_patio(ctx)\n"
        "    operacao.registrar_interrupcao('x', ctx)\n"
        "    operacao.interromper('x', ctx)\n"
        "    servico.interromper(operacao, 'x', quem, ctx)\n"
        "    servico.finalizar_operacao(operacao, quem, ctx)\n",
        encoding="utf-8",
    )
    achadas = _chamadas_proibidas(ruim)
    assert len(achadas) == 7, achadas
    assert not any("finalizar_operacao" in a or ":9 " in a for a in achadas)


def test_operacao_nao_tem_interromper():
    """O nome ``interromper`` só existe na porta (o serviço); na operação é ``registrar_*``."""
    from app.domain.operacao import Operacao
    from app.domain.servico import ServicoDominioTerminal

    assert not hasattr(Operacao, "interromper")
    assert hasattr(Operacao, "registrar_interrupcao")
    assert hasattr(ServicoDominioTerminal, "interromper")


def test_o_domain_nao_expoe_porta_alternativa_para_mudar_a_etapa():
    """``mudar_estado`` é interno: a etapa só muda por um ``registrar_*`` que valida antes."""
    from app.domain.operacao import Operacao

    assert not hasattr(Operacao, "mudar_estado")


# --- sem ciclos entre módulos (A-02/arquitetura) ---------------------------------------------
def _grafo_de_modulos() -> dict[str, set[str]]:
    modulos = {
        ".".join(arquivo.relative_to(RAIZ_APP.parent).with_suffix("").parts): arquivo
        for arquivo in RAIZ_APP.rglob("*.py")
    }
    grafo: dict[str, set[str]] = {}
    for nome, arquivo in modulos.items():
        alvos: set[str] = set()
        for importado in _importados(arquivo):
            # só importa dependência entre módulos do próprio ``app``
            if importado in modulos and importado != nome:
                alvos.add(importado)
        grafo[nome] = alvos
    return grafo


def _achar_ciclo(grafo: dict[str, set[str]]) -> list[str] | None:
    visitando: list[str] = []
    concluidos: set[str] = set()

    def visitar(no: str) -> list[str] | None:
        if no in concluidos:
            return None
        if no in visitando:
            return [*visitando[visitando.index(no) :], no]
        visitando.append(no)
        for vizinho in sorted(grafo[no]):
            ciclo = visitar(vizinho)
            if ciclo:
                return ciclo
        visitando.pop()
        concluidos.add(no)
        return None

    for no in sorted(grafo):
        ciclo = visitar(no)
        if ciclo:
            return ciclo
    return None


def test_nao_ha_dependencia_circular_entre_modulos():
    ciclo = _achar_ciclo(_grafo_de_modulos())
    assert ciclo is None, " -> ".join(ciclo or [])


def test_o_detector_de_ciclo_enxerga_um_ciclo():
    assert _achar_ciclo({"a": {"b"}, "b": {"c"}, "c": {"a"}}) == ["a", "b", "c", "a"]
    assert _achar_ciclo({"a": {"b"}, "b": set(), "c": {"b"}}) is None


def test_dominio_nao_conhece_a_tecnologia_de_autenticacao():
    for arquivo in sorted((RAIZ_APP / "domain").rglob("*.py")):
        for modulo in _importados(arquivo):
            assert not (_viola(modulo, "argon2") or _viola(modulo, "jwt")), (arquivo.name, modulo)


def test_acesso_nao_toca_em_operacao_nem_em_recurso():
    """``acesso.py`` (login e funcionários) não passa por ``confirmar_se_consistente`` porque não
    mexe em operação; este teste garante que continue sem mexer."""
    fonte = (RAIZ_APP / "application" / "acesso.py").read_text(encoding="utf-8")
    arvore = ast.parse(fonte)
    atributos = {no.attr for no in ast.walk(arvore) if isinstance(no, ast.Attribute)}
    assert not {"operacoes", "recursos"} & atributos


def test_so_a_infraestrutura_de_seguranca_importa_argon2_e_jwt():
    for arquivo in sorted(RAIZ_APP.rglob("*.py")):
        relativo = arquivo.relative_to(RAIZ_APP).as_posix()
        if relativo.startswith("infrastructure/seguranca/"):
            continue
        for modulo in _importados(arquivo):
            assert not (_viola(modulo, "argon2") or _viola(modulo, "jwt")), (relativo, modulo)
