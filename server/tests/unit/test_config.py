from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import ORIGENS_PADRAO, Settings


def criar(**campos) -> Settings:
    return Settings(_env_file=None, **campos)


def test_padroes_seguros_sem_segredos():
    s = criar()
    assert s.env == "development"
    assert s.log_level == "INFO"
    assert s.terminal_tz == "America/Sao_Paulo"
    assert s.cors_origins == ORIGENS_PADRAO
    assert s.database_url is None


def test_le_variaveis_de_ambiente(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("LOG_LEVEL", "warning")
    monkeypatch.setenv("TERMINAL_TZ", "America/Fortaleza")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@db:5432/x")
    s = criar()
    assert s.env == "production"
    assert s.log_level == "WARNING"
    assert s.terminal_tz == "America/Fortaleza"
    assert s.database_url == "postgresql+psycopg://u:p@db:5432/x"


def test_cors_origins_aceita_lista_separada_por_virgula(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CORS_ORIGINS", " https://a.exemplo.com , https://b.exemplo.com ,")
    assert criar().cors_origins == ["https://a.exemplo.com", "https://b.exemplo.com"]


def test_fuso_do_terminal_e_resolvido():
    assert str(criar().fuso_terminal) == "America/Sao_Paulo"


def test_fuso_invalido_e_recusado():
    with pytest.raises(ValidationError):
        criar(terminal_tz="Marte/Olimpo")


def test_ambiente_invalido_e_recusado():
    with pytest.raises(ValidationError):
        criar(env="staging")


@pytest.mark.parametrize("url", ["sqlite:///x.db", "mysql://u:p@h/db", "qualquer coisa"])
def test_database_url_so_aceita_postgresql(url: str):
    with pytest.raises(ValidationError):
        criar(database_url=url)


def test_database_url_vazia_equivale_a_nao_configurada():
    assert criar(database_url="").database_url is None
