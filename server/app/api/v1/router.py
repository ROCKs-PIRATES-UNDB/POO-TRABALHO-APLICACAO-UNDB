"""Roteador da versão 1. Cada grupo de rotas entra aqui quando sua etapa chega."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import auth, funcionarios, gestao, health, motoristas, operacoes

router = APIRouter()
router.include_router(health.router)
router.include_router(auth.router)
router.include_router(funcionarios.router)
router.include_router(operacoes.router)
router.include_router(motoristas.router)
router.include_router(gestao.router)
