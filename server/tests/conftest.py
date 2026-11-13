from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.tempo import RelogioFixo
from app.main import create_app

INSTANTE_FIXO = datetime(2026, 11, 13, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _isolar_ambiente(monkeypatch: pytest.MonkeyPatch) -> None:
    """Os testes nunca devem depender do ambiente nem de um .env da máquina."""
    for nome in ("ENV", "LOG_LEVEL", "TERMINAL_TZ", "CORS_ORIGINS", "DATABASE_URL"):
        monkeypatch.delenv(nome, raising=False)


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None, env="test")


@pytest.fixture
def relogio() -> RelogioFixo:
    return RelogioFixo(INSTANTE_FIXO)


@pytest.fixture
def client(settings: Settings, relogio: RelogioFixo) -> TestClient:
    return TestClient(create_app(settings=settings, relogio=relogio))
