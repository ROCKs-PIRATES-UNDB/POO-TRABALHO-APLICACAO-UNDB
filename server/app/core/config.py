"""Configuração por ambiente (variáveis de ambiente e, opcionalmente, um arquivo ``.env``)."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

ORIGENS_PADRAO = ["http://localhost:3000", "http://127.0.0.1:3000"]


class Settings(BaseSettings):
    """Configuração do serviço. Nenhum valor sensível tem padrão no código."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    terminal_tz: str = "America/Sao_Paulo"
    # NoDecode: o valor chega como texto ("a,b") e é separado pelo validador abaixo.
    cors_origins: Annotated[list[str], NoDecode] = list(ORIGENS_PADRAO)
    # Sem padrão de propósito: usuário e senha pertencem ao ambiente de quem executa.
    database_url: str | None = None

    @field_validator("log_level", mode="before")
    @classmethod
    def _log_level_maiusculo(cls, valor: object) -> object:
        return valor.upper() if isinstance(valor, str) else valor

    @field_validator("terminal_tz")
    @classmethod
    def _fuso_valido(cls, valor: str) -> str:
        try:
            ZoneInfo(valor)
        except (ZoneInfoNotFoundError, ValueError) as erro:
            raise ValueError(f"fuso horário desconhecido: {valor!r}") from erro
        return valor

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _separar_origens(cls, valor: object) -> object:
        if isinstance(valor, str):
            return [parte.strip() for parte in valor.split(",") if parte.strip()]
        return valor

    @field_validator("database_url", mode="before")
    @classmethod
    def _banco_postgres(cls, valor: object) -> object:
        if valor is None or valor == "":
            return None
        if not isinstance(valor, str) or not valor.startswith("postgresql"):
            raise ValueError("DATABASE_URL deve começar com 'postgresql' (PostgreSQL)")
        return valor

    @property
    def fuso_terminal(self) -> ZoneInfo:
        return ZoneInfo(self.terminal_tz)


@lru_cache
def obter_settings() -> Settings:
    """Settings do processo (lidas uma vez). Os testes constroem ``Settings`` diretamente."""
    return Settings()
