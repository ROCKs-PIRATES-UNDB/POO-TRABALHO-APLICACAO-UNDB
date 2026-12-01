"""Demonstração completa do terminal (comando ``carregar-demonstracao-completa``).

Gera, pelos casos de uso reais e com um relógio simulado, um terminal "vivo": funcionários de
todas as funções, recursos variados, 28 dias de histórico e 15 operações ativas que cobrem os
cenários C1 a C17 (ver ``docs/demonstracao-completa.md``). Só roda por comando explícito, em banco
dedicado à demonstração, e é tudo ou nada.
"""

from app.application.demonstracao_completa.carregador import (
    CarregarDemonstracaoCompleta,
    DemonstracaoRecusada,
    ResultadoDaDemonstracaoCompleta,
)
from app.application.demonstracao_completa.linha_do_tempo import ErroDaDemonstracao

__all__ = [
    "CarregarDemonstracaoCompleta",
    "DemonstracaoRecusada",
    "ErroDaDemonstracao",
    "ResultadoDaDemonstracaoCompleta",
]
