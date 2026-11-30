"""Log em stdout (pronto para contêiner)."""

from __future__ import annotations

import logging
import re
import sys

FORMATO = "%(asctime)s %(levelname)s %(name)s: %(message)s"

# O documento do motorista (CPF/CNH) viaja na query string de ``GET /drivers/lookup``. O log de
# acesso do uvicorn imprime a linha da requisição inteira; sem máscara, o documento iria para o log.
_DOCUMENTO_NA_QUERY = re.compile(r"(?i)([?&]documento=)[^&\s\"]*")
MASCARA = r"\1***"


def ocultar_documento(texto: str) -> str:
    """Troca o valor do parâmetro ``documento`` da query por ``***``."""
    return _DOCUMENTO_NA_QUERY.sub(MASCARA, texto)


class OcultarDocumentoNoLog(logging.Filter):
    """Máscara o ``documento=`` da query em qualquer registro (mensagem e argumentos)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = ocultar_documento(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(
                ocultar_documento(a) if isinstance(a, str) else a for a in record.args
            )
        return True


def configurar_logging(nivel: str = "INFO") -> None:
    logging.basicConfig(
        level=nivel,
        format=FORMATO,
        stream=sys.stdout,
        force=True,
    )
    # No logger (não no handler): vale para os handlers próprios do uvicorn também. Idempotente.
    acesso = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, OcultarDocumentoNoLog) for f in acesso.filters):
        acesso.addFilter(OcultarDocumentoNoLog())
