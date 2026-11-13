"""Log em stdout (pronto para contêiner)."""

from __future__ import annotations

import logging
import sys

FORMATO = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def configurar_logging(nivel: str = "INFO") -> None:
    logging.basicConfig(
        level=nivel,
        format=FORMATO,
        stream=sys.stdout,
        force=True,
    )
