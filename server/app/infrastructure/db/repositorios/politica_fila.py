"""Política de fila: cada alteração é uma nova versão; a vigente é a última gravada."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.domain.contexto import instante_utc
from app.domain.fila import PoliticaFila
from app.infrastructure.db.mapeadores.politica import politica_para_dominio, politica_para_modelo
from app.infrastructure.db.modelos import PoliticaFilaModelo
from app.infrastructure.db.repositorios._contexto import ContextoDeSessao


class RepositorioDePoliticaFilaSql:
    def __init__(self, contexto: ContextoDeSessao) -> None:
        self._contexto = contexto

    def vigente(self) -> PoliticaFila | None:
        consulta = (
            select(PoliticaFilaModelo)
            .options(selectinload(PoliticaFilaModelo.pesos))
            .order_by(PoliticaFilaModelo.ordem.desc())
            .limit(1)
        )
        modelo = self._contexto.sessao.scalars(consulta).one_or_none()
        return None if modelo is None else politica_para_dominio(modelo)

    def definir(
        self, politica: PoliticaFila, definida_em: datetime, definida_por: UUID | None = None
    ) -> None:
        sessao = self._contexto.sessao
        modelo = politica_para_modelo(
            politica, instante_utc(definida_em, "definida_em"), definida_por
        )
        with self._contexto.operando():
            sessao.add(modelo)
            sessao.flush()
