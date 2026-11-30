"""O documento do motorista (CPF/CNH) na query de ``GET /drivers/lookup`` nunca vai para o log."""

from __future__ import annotations

import logging

import pytest

from app.core.logging import OcultarDocumentoNoLog, configurar_logging, ocultar_documento


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("/api/v1/drivers/lookup?documento=12345678909", "/api/v1/drivers/lookup?documento=***"),
        ("/drivers/lookup?documento=123.456.789-09&x=1", "/drivers/lookup?documento=***&x=1"),
        ("/drivers/lookup?x=1&DOCUMENTO=ab12", "/drivers/lookup?x=1&DOCUMENTO=***"),
        ("/api/v1/operations/history?placa=ABC1D23", "/api/v1/operations/history?placa=ABC1D23"),
        ("/api/v1/health", "/api/v1/health"),
    ],
)
def test_mascara_somente_o_documento(entrada: str, esperado: str):
    assert ocultar_documento(entrada) == esperado


def _registro(args: tuple) -> logging.LogRecord:
    return logging.LogRecord(
        "uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d', args, None
    )


def test_filtro_mascara_os_argumentos_do_log_de_acesso():
    registro = _registro(
        ("127.0.0.1:1", "GET", "/api/v1/drivers/lookup?documento=12345678909", "1.1", 200)
    )
    assert OcultarDocumentoNoLog().filter(registro) is True
    texto = registro.getMessage()
    assert "12345678909" not in texto
    assert "documento=***" in texto
    assert "200" in texto  # o resto do registro permanece


def test_filtro_mascara_tambem_a_mensagem_pronta():
    registro = logging.LogRecord(
        "x", logging.INFO, __file__, 1, "GET /drivers/lookup?documento=999 200", None, None
    )
    OcultarDocumentoNoLog().filter(registro)
    assert "999" not in registro.getMessage()


def test_configurar_logging_instala_o_filtro_no_log_de_acesso_uma_unica_vez():
    acesso = logging.getLogger("uvicorn.access")
    antes = list(acesso.filters)
    try:
        configurar_logging()
        configurar_logging()
        instalados = [f for f in acesso.filters if isinstance(f, OcultarDocumentoNoLog)]
        assert len(instalados) == 1
    finally:
        acesso.filters[:] = antes
