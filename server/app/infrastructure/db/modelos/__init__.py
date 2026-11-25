"""Modelos ORM (SQLAlchemy 2, estilo tipado). Importar este pacote registra todas as tabelas."""

from app.infrastructure.db.modelos.cadastro import (
    CaminhaoModelo,
    CredencialModelo,
    FuncionarioModelo,
    MotoristaModelo,
    TransportadoraModelo,
)
from app.infrastructure.db.modelos.operacao import (
    AlocacaoModelo,
    EventoHistoricoModelo,
    InspecaoModelo,
    InterrupcaoModelo,
    OcorrenciaModelo,
    OperacaoModelo,
)
from app.infrastructure.db.modelos.politica import PoliticaFilaModelo, PoliticaFilaPesoModelo
from app.infrastructure.db.modelos.recursos import (
    AreaModelo,
    DocaModelo,
    EquipamentoModelo,
    VagaModelo,
)

__all__ = [
    "AlocacaoModelo",
    "AreaModelo",
    "CaminhaoModelo",
    "CredencialModelo",
    "DocaModelo",
    "EquipamentoModelo",
    "EventoHistoricoModelo",
    "FuncionarioModelo",
    "InspecaoModelo",
    "InterrupcaoModelo",
    "MotoristaModelo",
    "OcorrenciaModelo",
    "OperacaoModelo",
    "PoliticaFilaModelo",
    "PoliticaFilaPesoModelo",
    "TransportadoraModelo",
    "VagaModelo",
]
