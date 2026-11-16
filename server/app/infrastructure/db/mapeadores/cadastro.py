"""Transportadora, motorista, caminhão e funcionário."""

from __future__ import annotations

from app.domain.cadastro import Caminhao, Funcionario, Motorista, Transportadora
from app.infrastructure.db.modelos import (
    CaminhaoModelo,
    FuncionarioModelo,
    MotoristaModelo,
    TransportadoraModelo,
)


def transportadora_para_dominio(m: TransportadoraModelo) -> Transportadora:
    return Transportadora(id=m.id, nome=m.nome)


def transportadora_para_modelo(t: Transportadora) -> TransportadoraModelo:
    return TransportadoraModelo(id=t.id, nome=t.nome)


def motorista_para_dominio(m: MotoristaModelo) -> Motorista:
    return Motorista(id=m.id, nome=m.nome, documento=m.documento)


def motorista_para_modelo(d: Motorista) -> MotoristaModelo:
    return MotoristaModelo(id=d.id, nome=d.nome, documento=d.documento)


def caminhao_para_dominio(m: CaminhaoModelo) -> Caminhao:
    """Exige ``m.transportadora`` já carregada."""
    return Caminhao(
        id=m.id, placa=m.placa, transportadora=transportadora_para_dominio(m.transportadora)
    )


def caminhao_para_modelo(c: Caminhao) -> CaminhaoModelo:
    return CaminhaoModelo(id=c.id, placa=c.placa, transportadora_id=c.transportadora.id)


def funcionario_para_dominio(m: FuncionarioModelo) -> Funcionario:
    return Funcionario(
        id=m.id, nome=m.nome, funcao=m.funcao, habilitacoes=frozenset(m.habilitacoes)
    )


def funcionario_para_modelo(f: Funcionario) -> FuncionarioModelo:
    return FuncionarioModelo(
        id=f.id,
        nome=f.nome,
        funcao=f.funcao,
        # Conjunto -> lista em ordem fixa, para a gravação ser determinística.
        habilitacoes=sorted(f.habilitacoes, key=lambda tipo: tipo.name),
    )
