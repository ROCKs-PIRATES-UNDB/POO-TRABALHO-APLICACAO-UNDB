"""Recursos (área, vaga, doca, equipamento) e a reconstrução da ocupação.

``OCUPADO`` e ``operacao_id`` não são colunas: vêm da alocação aberta do recurso (B3). Aqui está a
regra única de reconstrução, usada na leitura. Para a gravação, ``assinatura_*`` descreve os
atributos cadastrais, e o repositório os compara para recusar uma edição que a B4 não suporta.
"""

from __future__ import annotations

from collections.abc import Hashable
from uuid import UUID

from app.application.erros import DadosInconsistentes
from app.domain.erros import ErroDeValidacao
from app.domain.recursos import Area, Doca, Equipamento, Vaga
from app.domain.tipos import EstadoRecurso
from app.infrastructure.db.modelos import (
    AlocacaoModelo,
    AreaModelo,
    DocaModelo,
    EquipamentoModelo,
    VagaModelo,
)


def area_para_dominio(m: AreaModelo) -> Area:
    try:
        return Area.reconstituir(
            id=m.id,
            nome=m.nome,
            refrigerada=m.refrigerada,
            autorizada_carga_perigosa=m.autorizada_carga_perigosa,
            interditada=m.interditada,
            motivo_interdicao=m.motivo_interdicao,
        )
    except ErroDeValidacao as erro:
        raise DadosInconsistentes(
            f"A área {m.nome} gravada com dados incoerentes: {erro}"
        ) from erro


def area_para_modelo(a: Area) -> AreaModelo:
    return AreaModelo(
        id=a.id,
        nome=a.nome,
        refrigerada=a.refrigerada,
        autorizada_carga_perigosa=a.autorizada_carga_perigosa,
        interditada=a.interditada,
        motivo_interdicao=a.motivo_interdicao,
    )


def assinatura_area(a: Area) -> tuple[Hashable, ...]:
    return (
        a.nome,
        a.refrigerada,
        a.autorizada_carga_perigosa,
        a.interditada,
        a.motivo_interdicao,
    )


def estado_reconstruido(
    em_manutencao: bool, alocacao: AlocacaoModelo | None, livre: EstadoRecurso, nome: str
) -> tuple[EstadoRecurso, UUID | None]:
    """Estado e operação do recurso, a partir da manutenção e da alocação aberta.

    - alocação aberta → ``OCUPADO`` (da operação da alocação);
    - sem alocação e em manutenção → ``EM_MANUTENCAO``;
    - senão ``livre`` (``LIVRE`` ou ``DISPONIVEL``).

    Alocação aberta e manutenção juntas são recusadas pelo banco (gatilhos); se aparecerem, o dado
    foi gravado por fora e não há como representá-lo com segurança.
    """
    if alocacao is not None:
        if em_manutencao:
            raise DadosInconsistentes(f"{nome} consta como ocupado e em manutenção ao mesmo tempo.")
        return EstadoRecurso.OCUPADO, alocacao.operacao_id
    if em_manutencao:
        return EstadoRecurso.EM_MANUTENCAO, None
    return livre, None


def vaga_para_dominio(m: VagaModelo, area: Area, alocacao: AlocacaoModelo | None) -> Vaga:
    estado, operacao_id = estado_reconstruido(
        m.em_manutencao, alocacao, EstadoRecurso.LIVRE, f"A vaga {m.codigo}"
    )
    return Vaga.reconstituir(
        id=m.id, codigo=m.codigo, area=area, estado=estado, operacao_id=operacao_id
    )


def doca_para_dominio(m: DocaModelo, area: Area, alocacao: AlocacaoModelo | None) -> Doca:
    estado, operacao_id = estado_reconstruido(
        m.em_manutencao, alocacao, EstadoRecurso.LIVRE, f"A doca {m.codigo}"
    )
    return Doca.reconstituir(
        id=m.id, codigo=m.codigo, area=area, tipo=m.tipo, estado=estado, operacao_id=operacao_id
    )


def equipamento_para_dominio(m: EquipamentoModelo, alocacao: AlocacaoModelo | None) -> Equipamento:
    estado, operacao_id = estado_reconstruido(
        m.em_manutencao, alocacao, EstadoRecurso.DISPONIVEL, f"O equipamento {m.nome}"
    )
    return Equipamento.reconstituir(
        id=m.id,
        nome=m.nome,
        tipos_compativeis=frozenset(m.tipos_compativeis),
        aceita_carga_fragil=m.aceita_carga_fragil,
        categoria=m.categoria,
        estado=estado,
        operacao_id=operacao_id,
    )


def vaga_para_modelo(v: Vaga) -> VagaModelo:
    return VagaModelo(
        id=v.id,
        codigo=v.codigo,
        area_id=v.area.id,
        em_manutencao=v.estado is EstadoRecurso.EM_MANUTENCAO,
    )


def doca_para_modelo(d: Doca) -> DocaModelo:
    return DocaModelo(
        id=d.id,
        codigo=d.codigo,
        area_id=d.area.id,
        tipo=d.tipo,
        em_manutencao=d.estado is EstadoRecurso.EM_MANUTENCAO,
    )


def equipamento_para_modelo(e: Equipamento) -> EquipamentoModelo:
    return EquipamentoModelo(
        id=e.id,
        nome=e.nome,
        tipos_compativeis=sorted(e.tipos_compativeis, key=lambda t: t.name),
        aceita_carga_fragil=e.aceita_carga_fragil,
        categoria=e.categoria,
        em_manutencao=e.estado is EstadoRecurso.EM_MANUTENCAO,
    )


def assinatura_vaga(v: Vaga) -> tuple[Hashable, ...]:
    return (v.codigo, v.area.id)


def assinatura_doca(d: Doca) -> tuple[Hashable, ...]:
    return (d.codigo, d.area.id, d.tipo)


def assinatura_equipamento(e: Equipamento) -> tuple[Hashable, ...]:
    return (e.nome, e.tipos_compativeis, e.aceita_carga_fragil, e.categoria)
