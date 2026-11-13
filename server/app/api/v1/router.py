"""Roteador da versão 1. Cada grupo de rotas entra aqui quando sua etapa chega."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import health

router = APIRouter()
router.include_router(health.router)
