"""Repositórios de cadastro: transportadoras, motoristas, caminhões e funcionários."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.domain.cadastro import (
    Caminhao,
    Funcionario,
    Motorista,
    Transportadora,
    normalizar_placa,
)
from app.domain.erros import NaoEncontrado
from app.infrastructure.db.mapeadores import cadastro as mapa
from app.infrastructure.db.modelos import (
    CaminhaoModelo,
    FuncionarioModelo,
    MotoristaModelo,
    TransportadoraModelo,
)
from app.infrastructure.db.repositorios._contexto import ContextoDeSessao


class _Base:
    def __init__(self, contexto: ContextoDeSessao) -> None:
        self._contexto = contexto


class RepositorioDeTransportadorasSql(_Base):
    def obter(self, id_: UUID) -> Transportadora:
        modelo = self._contexto.sessao.get(TransportadoraModelo, id_)
        if modelo is None:
            raise NaoEncontrado("Transportadora não encontrada.")
        return mapa.transportadora_para_dominio(modelo)

    def adicionar(self, transportadora: Transportadora) -> None:
        sessao = self._contexto.sessao
        with self._contexto.operando():
            sessao.add(mapa.transportadora_para_modelo(transportadora))
            sessao.flush()


class RepositorioDeMotoristasSql(_Base):
    def obter(self, id_: UUID) -> Motorista:
        modelo = self._contexto.sessao.get(MotoristaModelo, id_)
        if modelo is None:
            raise NaoEncontrado("Motorista não encontrado.")
        return mapa.motorista_para_dominio(modelo)

    def adicionar(self, motorista: Motorista) -> None:
        sessao = self._contexto.sessao
        with self._contexto.operando():
            sessao.add(mapa.motorista_para_modelo(motorista))
            sessao.flush()


class RepositorioDeCaminhoesSql(_Base):
    def obter(self, id_: UUID) -> Caminhao:
        modelo = self._contexto.sessao.get(
            CaminhaoModelo, id_, options=[selectinload(CaminhaoModelo.transportadora)]
        )
        if modelo is None:
            raise NaoEncontrado("Caminhão não encontrado.")
        return mapa.caminhao_para_dominio(modelo)

    def buscar_por_placa(self, placa: str) -> Caminhao | None:
        # A mesma normalização da gravação, para a busca e a unicidade falarem da mesma placa.
        consulta = (
            select(CaminhaoModelo)
            .where(CaminhaoModelo.placa == normalizar_placa(placa))
            .options(selectinload(CaminhaoModelo.transportadora))
        )
        modelo = self._contexto.sessao.scalars(consulta).one_or_none()
        return None if modelo is None else mapa.caminhao_para_dominio(modelo)

    def adicionar(self, caminhao: Caminhao) -> None:
        sessao = self._contexto.sessao
        with self._contexto.operando():
            sessao.add(mapa.caminhao_para_modelo(caminhao))
            sessao.flush()


class RepositorioDeFuncionariosSql(_Base):
    def obter(self, id_: UUID) -> Funcionario:
        modelo = self._contexto.sessao.get(FuncionarioModelo, id_)
        if modelo is None:
            raise NaoEncontrado("Funcionário não encontrado.")
        return mapa.funcionario_para_dominio(modelo)

    def adicionar(self, funcionario: Funcionario) -> None:
        sessao = self._contexto.sessao
        with self._contexto.operando():
            sessao.add(mapa.funcionario_para_modelo(funcionario))
            sessao.flush()
