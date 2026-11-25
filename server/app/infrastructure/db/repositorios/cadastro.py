"""Repositórios de cadastro: transportadoras, motoristas, caminhões e funcionários."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import Select, func, select, text
from sqlalchemy.orm import selectinload

from app.application.autenticacao import Credencial
from app.domain.cadastro import (
    Caminhao,
    Funcionario,
    Motorista,
    Transportadora,
    chave_da_transportadora,
    normalizar_documento,
    normalizar_placa,
)
from app.domain.erros import NaoEncontrado
from app.domain.tipos import FuncaoFuncionario
from app.infrastructure.db.mapeadores import cadastro as mapa
from app.infrastructure.db.modelos import (
    CaminhaoModelo,
    CredencialModelo,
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

    def buscar_por_nome(self, nome: str) -> Transportadora | None:
        # A mesma expressão do índice único: a busca usa o índice e concorda com a unicidade.
        chave = func.lower(
            func.regexp_replace(func.btrim(TransportadoraModelo.nome), r"\s+", " ", "g")
        )
        modelo = self._contexto.sessao.scalars(
            select(TransportadoraModelo).where(chave == chave_da_transportadora(nome))
        ).one_or_none()
        return None if modelo is None else mapa.transportadora_para_dominio(modelo)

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

    def buscar_por_documento(self, documento: str) -> Motorista | None:
        modelo = self._contexto.sessao.scalars(
            select(MotoristaModelo).where(
                MotoristaModelo.documento == normalizar_documento(documento)
            )
        ).one_or_none()
        return None if modelo is None else mapa.motorista_para_dominio(modelo)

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

    def listar(self) -> list[Funcionario]:
        modelos = self._contexto.sessao.scalars(
            select(FuncionarioModelo).order_by(FuncionarioModelo.nome, FuncionarioModelo.id)
        )
        return [mapa.funcionario_para_dominio(m) for m in modelos]

    def salvar(self, funcionario: Funcionario) -> None:
        sessao = self._contexto.sessao
        modelo = sessao.get(FuncionarioModelo, funcionario.id)
        if modelo is None:
            raise NaoEncontrado("Funcionário não encontrado.")
        novo = mapa.funcionario_para_modelo(funcionario)
        with self._contexto.operando():
            modelo.nome = novo.nome
            modelo.funcao = novo.funcao
            modelo.habilitacoes = novo.habilitacoes
            modelo.ativo = novo.ativo
            sessao.flush()

    def contar_administradores_ativos(self, *, bloquear: bool = False) -> int:
        """Com ``bloquear=True`` trava as linhas dos administradores ativos até o fim da
        transação: duas pessoas que tentam, ao mesmo tempo, tirar o último administrador se
        enfileiram, e a segunda enxerga o resultado da primeira."""
        consulta = select(FuncionarioModelo.id).where(
            FuncionarioModelo.funcao == FuncaoFuncionario.ADMINISTRADOR,
            FuncionarioModelo.ativo.is_(True),
        )
        if bloquear:
            consulta = consulta.order_by(FuncionarioModelo.id).with_for_update()
        return len(self._contexto.sessao.scalars(consulta).all())


class RepositorioDeCredenciaisSql(_Base):
    def obter_por_login(self, login: str, *, bloquear: bool = False) -> Credencial | None:
        consulta = select(CredencialModelo).where(CredencialModelo.login == login)
        return self._um(consulta, bloquear)

    def obter_do_funcionario(
        self, funcionario_id: UUID, *, bloquear: bool = False
    ) -> Credencial | None:
        consulta = select(CredencialModelo).where(CredencialModelo.funcionario_id == funcionario_id)
        return self._um(consulta, bloquear)

    def _um(self, consulta: Select[tuple[CredencialModelo]], bloquear: bool) -> Credencial | None:
        if bloquear:
            consulta = consulta.with_for_update()
        modelo = self._contexto.sessao.scalars(consulta).one_or_none()
        return None if modelo is None else mapa.credencial_para_dominio(modelo)

    def adicionar(self, credencial: Credencial) -> None:
        sessao = self._contexto.sessao
        with self._contexto.operando():
            sessao.add(mapa.credencial_para_modelo(credencial))
            sessao.flush()

    def salvar(self, credencial: Credencial) -> None:
        sessao = self._contexto.sessao
        modelo = sessao.get(CredencialModelo, credencial.funcionario_id)
        if modelo is None:
            raise NaoEncontrado("Credencial não encontrada.")
        with self._contexto.operando():
            modelo.senha_hash = credencial.senha_hash
            modelo.senha_alterada_em = credencial.senha_alterada_em
            modelo.falhas_consecutivas = credencial.falhas_consecutivas
            modelo.bloqueada_ate = credencial.bloqueada_ate
            sessao.flush()

    def existe_administrador_ativo_com_acesso(self) -> bool:
        # Trava de transação: dois "criar administrador" simultâneos se enfileiram (o segundo
        # enxerga o primeiro já confirmado e é recusado), em vez de criar dois.
        self._contexto.sessao.execute(
            text("SELECT pg_advisory_xact_lock(hashtext('terminal.administrador_inicial'))")
        )
        return (
            self._contexto.sessao.scalar(
                select(func.count())
                .select_from(CredencialModelo)
                .join(FuncionarioModelo, FuncionarioModelo.id == CredencialModelo.funcionario_id)
                .where(
                    FuncionarioModelo.funcao == FuncaoFuncionario.ADMINISTRADOR,
                    FuncionarioModelo.ativo.is_(True),
                )
            )
            or 0
        ) > 0
