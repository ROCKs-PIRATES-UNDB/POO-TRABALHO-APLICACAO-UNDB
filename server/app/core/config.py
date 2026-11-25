"""Configuração por ambiente (variáveis de ambiente e, opcionalmente, um arquivo ``.env``)."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

ORIGENS_PADRAO = ["http://localhost:3000", "http://127.0.0.1:3000"]
MINIMO_DA_CHAVE = 32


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
    # Autenticação (D5-R). Sem padrão de propósito: a chave que assina os tokens é segredo do
    # ambiente (gere com ``python -c "import secrets; print(secrets.token_urlsafe(48))"``). Sem
    # ela, o login e as rotas protegidas respondem 503: a API nunca sobe "aberta" por falta de
    # configuração.
    auth_secret_key: SecretStr | None = None
    auth_token_ttl_minutes: int = Field(default=480, ge=5, le=1440)
    auth_max_failures: int = Field(default=5, ge=3, le=20)
    auth_lockout_minutes: int = Field(default=15, ge=1, le=1440)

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

    @field_validator("auth_secret_key", mode="before")
    @classmethod
    def _chave_forte(cls, valor: object) -> object:
        if valor is None or valor == "":
            return None
        texto = valor.get_secret_value() if isinstance(valor, SecretStr) else valor
        if not isinstance(texto, str) or len(texto.strip()) < MINIMO_DA_CHAVE:
            raise ValueError(
                f"AUTH_SECRET_KEY deve ter ao menos {MINIMO_DA_CHAVE} caracteres "
                "(use um valor aleatório longo)"
            )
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
