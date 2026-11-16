"""Política de fila: versões imutáveis no banco, valor único no domínio."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from app.domain.fila import PoliticaFila
from app.infrastructure.db.modelos import PoliticaFilaModelo, PoliticaFilaPesoModelo


def politica_para_dominio(m: PoliticaFilaModelo) -> PoliticaFila:
    """Característica sem linha de peso continua ausente (o domínio a trata como 0)."""
    return PoliticaFila(
        pesos={p.caracteristica: p.peso for p in m.pesos}, bonus_por_minuto=m.bonus_por_minuto
    )


def politica_para_modelo(
    politica: PoliticaFila, definida_em: datetime, definida_por: UUID | None
) -> PoliticaFilaModelo:
    return PoliticaFilaModelo(
        bonus_por_minuto=politica.bonus_por_minuto,
        definida_em=definida_em,
        definida_por=definida_por,
        pesos=[
            PoliticaFilaPesoModelo(caracteristica=c, peso=peso)
            for c, peso in sorted(politica.pesos.items(), key=lambda item: item[0].name)
        ],
    )
