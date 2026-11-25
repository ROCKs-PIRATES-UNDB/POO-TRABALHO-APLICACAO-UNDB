"""O contrato publicado em ``docs/openapi-v1.json`` não pode divergir da API real."""

from __future__ import annotations

import json
from pathlib import Path

from app.core.config import Settings
from app.main import create_app

ARQUIVO = Path(__file__).resolve().parents[2] / "docs" / "openapi-v1.json"


def test_openapi_documentado_igual_ao_gerado():
    gerado = create_app(Settings(ambiente="test")).openapi()
    documentado = json.loads(ARQUIVO.read_text(encoding="utf-8"))
    # Regenerar: json.dump(app.openapi(), indent=2, sort_keys=True, ensure_ascii=False)
    assert documentado == json.loads(json.dumps(gerado)), (
        "docs/openapi-v1.json está desatualizado em relação às rotas"
    )
