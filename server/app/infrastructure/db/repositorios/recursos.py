"""Recursos do terminal: leitura com a ocupação reconstruída e gravação por diferença.

Como a ocupação é gravada
-------------------------
Vaga, doca e equipamento não têm coluna de estado. Quem ocupa é uma linha de ``alocacao`` aberta
(``liberada_em IS NULL``); a manutenção é uma coluna do próprio recurso. ``carregar`` monta o
``Recursos`` do domínio a partir disso e guarda uma fotografia do que leu. ``salvar`` compara o
``Recursos`` (já alterado pelo domínio) com a fotografia e grava só a diferença:

- ocupado → livre/manutenção: **encerra** a alocação aberta (``liberada_em = instante``);
- livre → ocupado: **abre** uma alocação (``alocada_em = instante``);
- entrada ou saída de manutenção: atualiza a coluna do recurso;
- interdição de área: atualiza a área;
- recurso ou área novos nas listas: são inseridos;
- recurso desativado pelo domínio (RF10): ``ativo = false``. Nada é apagado: o recurso deixa de
  ser lido (as listas do ``Recursos`` só têm os ativos), mas as alocações e ocorrências que o citam
  continuam válidas e o código dele continua reservado (``Recursos.retirados``).

O ``instante`` vem de quem chama (o ``Contexto`` da ação): o banco não decide quando algo aconteceu.

Concorrência
------------
``carregar(bloquear=True)`` trava (``SELECT … FOR UPDATE``) áreas, vagas, docas e equipamentos,
sempre nesta ordem e por ``id``, antes de ler as alocações. É o que um caso de uso deve usar quando
decide a partir do que viu (escolher a primeira vaga livre, por exemplo): a segunda transação
espera a primeira confirmar e então enxerga o resultado dela. Sem bloquear, a proteção é a
detecção: cada alteração é condicional ao que foi lido (``rowcount`` conferido) e os índices únicos
parciais da B3 recusam duas alocações abertas do mesmo recurso.

Custo assumido: o bloqueio é do terminal inteiro, não só dos recursos escolhidos, porque o domínio
escolhe entre todos. Para a escala deste projeto (dezenas de recursos) é aceitável e é simples de
raciocinar; se virar gargalo, o caminho é travar só os candidatos.

A ordem das listas é determinística: por código (vaga, doca) ou nome (área, equipamento) e por id.
A ordem de cadastro não é guardada; o alocador do domínio escolhe "o primeiro adequado", então
esta ordem decide qual recurso é escolhido (pendência registrada no relatório).
"""

from __future__ import annotations

from collections.abc import Hashable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, cast
from uuid import UUID, uuid4

from sqlalchemy import (
    CursorResult,
    and_,
    collate,
    extract,
    func,
    literal,
    or_,
    select,
    text,
    update,
)
from sqlalchemy.orm import Session

from app.application.erros import ConflitoDeConcorrencia, ErroDeUso
from app.application.repositorios import UsoDeEquipamento
from app.domain.contexto import instante_utc
from app.domain.recursos import Doca, Equipamento, Recursos, Vaga, normalizar_identificador
from app.domain.tipos import EstadoRecurso, TipoRecurso
from app.infrastructure.db.mapeadores import recursos as mapa
from app.infrastructure.db.modelos import (
    AlocacaoModelo,
    AreaModelo,
    DocaModelo,
    EquipamentoModelo,
    VagaModelo,
)
from app.infrastructure.db.repositorios._contexto import ContextoDeSessao

_Alocavel = Vaga | Doca | Equipamento
_Chave = tuple[TipoRecurso, UUID]

_COLUNA_DA_ALOCACAO = {
    TipoRecurso.VAGA: "vaga_id",
    TipoRecurso.DOCA: "doca_id",
    TipoRecurso.EQUIPAMENTO: "equipamento_id",
}
_MODELO: dict[TipoRecurso, type[VagaModelo] | type[DocaModelo] | type[EquipamentoModelo]] = {
    TipoRecurso.VAGA: VagaModelo,
    TipoRecurso.DOCA: DocaModelo,
    TipoRecurso.EQUIPAMENTO: EquipamentoModelo,
}


@dataclass
class _Gravado:
    """O que o banco tinha de um recurso alocável quando foi lido (ou gravado pela última vez)."""

    operacao_id: UUID | None
    alocacao_id: UUID | None
    em_manutencao: bool
    assinatura: tuple[Hashable, ...]


def _linhas(resultado: object) -> int:
    return cast("CursorResult[Any]", resultado).rowcount


def _chave_da_alocacao(a: AlocacaoModelo) -> _Chave:
    if a.vaga_id is not None:
        return TipoRecurso.VAGA, a.vaga_id
    if a.doca_id is not None:
        return TipoRecurso.DOCA, a.doca_id
    assert a.equipamento_id is not None  # CHECK exatamente_um_recurso
    return TipoRecurso.EQUIPAMENTO, a.equipamento_id


def _assinatura(recurso: _Alocavel) -> tuple[Hashable, ...]:
    if isinstance(recurso, Vaga):
        return mapa.assinatura_vaga(recurso)
    if isinstance(recurso, Doca):
        return mapa.assinatura_doca(recurso)
    return mapa.assinatura_equipamento(recurso)


def _tipo(recurso: _Alocavel) -> TipoRecurso:
    if isinstance(recurso, Vaga):
        return TipoRecurso.VAGA
    if isinstance(recurso, Doca):
        return TipoRecurso.DOCA
    return TipoRecurso.EQUIPAMENTO


def _ocupante(recurso: _Alocavel) -> UUID | None:
    """A operação que o domínio diz ocupar o recurso, conferindo a coerência do objeto."""
    if recurso.estado is EstadoRecurso.OCUPADO:
        if recurso.operacao_id is None:
            raise ErroDeUso("Recurso ocupado sem operação.")
        return recurso.operacao_id
    if recurso.operacao_id is not None:
        raise ErroDeUso("Recurso que não está ocupado aponta para uma operação.")
    return None


class RepositorioDeRecursosSql:
    def __init__(self, contexto: ContextoDeSessao) -> None:
        self._contexto = contexto
        self._recursos: Recursos | None = None
        self._bloqueado = False
        self._areas: dict[UUID, tuple[Hashable, ...]] = {}
        self._gravado: dict[_Chave, _Gravado] = {}

    # --- leitura ---------------------------------------------------------------------------
    def carregar(self, *, bloquear: bool = False) -> Recursos:
        if self._recursos is not None:
            if bloquear and not self._bloqueado:
                raise ErroDeUso(
                    "Os recursos já foram lidos sem bloqueio nesta unidade de trabalho; "
                    "peça o bloqueio na primeira leitura."
                )
            return self._recursos
        sessao = self._contexto.sessao
        with self._contexto.operando():
            if bloquear:
                self._travar(sessao)
                self._bloqueado = True
                self._contexto.recursos_bloqueados = True
            recursos = self._ler(sessao)
        self._recursos = recursos
        return recursos

    @staticmethod
    def _travar(sessao: Session) -> None:
        # Primeiro uma trava de transação para o conjunto dos recursos: as travas de linha abaixo
        # não protegem um terminal sem NENHUMA linha de área, vaga, doca ou equipamento (não há o
        # que travar), e ``equipamento.nome`` não tem índice único. Sem esta trava, dois pedidos
        # simultâneos de equipamento nesse terminal vazio criariam o mesmo nome. Com recursos já
        # cadastrados nada muda: as travas de linha já serializam estas transações.
        sessao.execute(text("SELECT pg_advisory_xact_lock(hashtext('terminal.recursos'))"))
        # Ordem fixa (tipo e depois id): duas transações nunca travam em ordens opostas.
        for modelo in (AreaModelo, VagaModelo, DocaModelo, EquipamentoModelo):
            sessao.execute(select(modelo.id).order_by(modelo.id).with_for_update()).all()

    def _ler(self, sessao: Session) -> Recursos:
        areas = [
            mapa.area_para_dominio(m)
            for m in sessao.scalars(
                select(AreaModelo).order_by(collate(AreaModelo.nome, "C"), AreaModelo.id)
            )
        ]
        por_id = {a.id: a for a in areas}
        abertas = {
            _chave_da_alocacao(a): a
            for a in sessao.scalars(
                select(AlocacaoModelo).where(AlocacaoModelo.liberada_em.is_(None))
            )
        }
        vagas = [
            mapa.vaga_para_dominio(m, por_id[m.area_id], abertas.get((TipoRecurso.VAGA, m.id)))
            for m in sessao.scalars(
                select(VagaModelo)
                .where(VagaModelo.ativo)
                .order_by(collate(VagaModelo.codigo, "C"), VagaModelo.id)
            )
        ]
        docas = [
            mapa.doca_para_dominio(m, por_id[m.area_id], abertas.get((TipoRecurso.DOCA, m.id)))
            for m in sessao.scalars(
                select(DocaModelo)
                .where(DocaModelo.ativo)
                .order_by(collate(DocaModelo.codigo, "C"), DocaModelo.id)
            )
        ]
        equipamentos = [
            mapa.equipamento_para_dominio(m, abertas.get((TipoRecurso.EQUIPAMENTO, m.id)))
            for m in sessao.scalars(
                select(EquipamentoModelo)
                .where(EquipamentoModelo.ativo)
                .order_by(collate(EquipamentoModelo.nome, "C"), EquipamentoModelo.id)
            )
        ]
        recursos = Recursos(
            areas=areas,
            vagas=vagas,
            docas=docas,
            equipamentos=equipamentos,
            retirados=self._retirados(sessao),
        )

        self._areas = {a.id: mapa.assinatura_area(a) for a in areas}
        self._gravado = {}
        lidos: list[_Alocavel] = [*vagas, *docas, *equipamentos]
        for recurso in lidos:
            chave = (_tipo(recurso), recurso.id)
            aberta = abertas.get(chave)
            self._gravado[chave] = _Gravado(
                operacao_id=_ocupante(recurso),
                alocacao_id=None if aberta is None else aberta.id,
                em_manutencao=recurso.estado is EstadoRecurso.EM_MANUTENCAO,
                assinatura=_assinatura(recurso),
            )
        return recursos

    @staticmethod
    def _retirados(sessao: Session) -> dict[TipoRecurso, frozenset[str]]:
        """Códigos e nomes dos recursos desativados: continuam reservados (o histórico os cita)."""
        retirados: dict[TipoRecurso, frozenset[str]] = {}
        for tipo, coluna, modelo in (
            (TipoRecurso.VAGA, VagaModelo.codigo, VagaModelo),
            (TipoRecurso.DOCA, DocaModelo.codigo, DocaModelo),
            (TipoRecurso.EQUIPAMENTO, EquipamentoModelo.nome, EquipamentoModelo),
        ):
            nomes = sessao.scalars(select(coluna).where(modelo.ativo.is_(False)))
            if achados := frozenset(normalizar_identificador(n) for n in nomes):
                retirados[tipo] = achados
        return retirados

    # --- gravação --------------------------------------------------------------------------
    def salvar(self, recursos: Recursos, instante: datetime) -> None:
        if recursos is not self._recursos:
            raise ErroDeUso("Estes recursos não foram lidos por este repositório.")
        instante = instante_utc(instante, "instante")
        sessao = self._contexto.sessao
        with self._contexto.operando():
            self._salvar_areas(sessao, recursos)
            atuais = self._conferir_e_inserir_novos(sessao, recursos)
            self._encerrar_alocacoes(sessao, atuais, instante)
            self._atualizar_manutencao(sessao, atuais)
            self._abrir_alocacoes(sessao, atuais, instante)
            self._gravar_desativacoes(sessao, recursos)
            sessao.flush()

    def _salvar_areas(self, sessao: Session, recursos: Recursos) -> None:
        atuais = {a.id: a for a in recursos.areas}
        if set(self._areas) - set(atuais):
            raise ErroDeUso("Área removida da lista: os recursos nunca são apagados.")
        for area in recursos.areas:
            antes = self._areas.get(area.id)
            if antes is None:
                sessao.add(mapa.area_para_modelo(area))
            elif antes != mapa.assinatura_area(area):
                resultado = sessao.execute(
                    update(AreaModelo)
                    .where(
                        AreaModelo.id == area.id,
                        AreaModelo.interditada == antes[3],
                        AreaModelo.motivo_interdicao.is_not_distinct_from(antes[4]),
                    )
                    .values(
                        nome=area.nome,
                        refrigerada=area.refrigerada,
                        autorizada_carga_perigosa=area.autorizada_carga_perigosa,
                        interditada=area.interditada,
                        motivo_interdicao=area.motivo_interdicao,
                    )
                    .execution_options(synchronize_session=False)
                )
                if _linhas(resultado) != 1:
                    raise ConflitoDeConcorrencia(
                        "A área foi alterada por outra operação depois de ser lida."
                    )
            self._areas[area.id] = mapa.assinatura_area(area)
        sessao.flush()

    def _conferir_e_inserir_novos(
        self, sessao: Session, recursos: Recursos
    ) -> dict[_Chave, _Alocavel]:
        todos: list[_Alocavel] = [*recursos.vagas, *recursos.docas, *recursos.equipamentos]
        atuais: dict[_Chave, _Alocavel] = {(_tipo(r), r.id): r for r in todos}
        desativados = {(_tipo(r), r.id) for r in recursos.desativados}
        if set(self._gravado) - set(atuais) - desativados:
            raise ErroDeUso("Recurso removido da lista: os recursos nunca são apagados.")
        for chave, recurso in atuais.items():
            gravado = self._gravado.get(chave)
            if gravado is None:
                _ocupante(recurso)  # confere a coerência antes de inserir
                self._inserir(sessao, recurso)
                self._gravado[chave] = _Gravado(
                    operacao_id=None,
                    alocacao_id=None,
                    em_manutencao=recurso.estado is EstadoRecurso.EM_MANUTENCAO,
                    assinatura=_assinatura(recurso),
                )
            elif gravado.assinatura != _assinatura(recurso):
                raise ErroDeUso(
                    "Alterar código, área, tipo ou compatibilidade de um recurso existente "
                    "não faz parte desta etapa."
                )
        sessao.flush()
        return atuais

    @staticmethod
    def _inserir(sessao: Session, recurso: _Alocavel) -> None:
        if isinstance(recurso, Vaga):
            sessao.add(mapa.vaga_para_modelo(recurso))
        elif isinstance(recurso, Doca):
            sessao.add(mapa.doca_para_modelo(recurso))
        else:
            sessao.add(mapa.equipamento_para_modelo(recurso))

    def _encerrar_alocacoes(
        self, sessao: Session, atuais: dict[_Chave, _Alocavel], instante: datetime
    ) -> None:
        for chave, recurso in atuais.items():
            gravado = self._gravado[chave]
            if gravado.alocacao_id is None or _ocupante(recurso) == gravado.operacao_id:
                continue
            resultado = sessao.execute(
                update(AlocacaoModelo)
                .where(
                    AlocacaoModelo.id == gravado.alocacao_id, AlocacaoModelo.liberada_em.is_(None)
                )
                .values(liberada_em=instante)
                .execution_options(synchronize_session=False)
            )
            if _linhas(resultado) != 1:
                raise ConflitoDeConcorrencia("O recurso já havia sido liberado por outra operação.")
            gravado.operacao_id = None
            gravado.alocacao_id = None
        sessao.flush()

    def _atualizar_manutencao(self, sessao: Session, atuais: dict[_Chave, _Alocavel]) -> None:
        for chave, recurso in atuais.items():
            gravado = self._gravado[chave]
            desejada = recurso.estado is EstadoRecurso.EM_MANUTENCAO
            if desejada == gravado.em_manutencao:
                continue
            modelo = _MODELO[chave[0]]
            resultado = sessao.execute(
                update(modelo)
                .where(modelo.id == recurso.id, modelo.em_manutencao == gravado.em_manutencao)
                .values(em_manutencao=desejada)
                .execution_options(synchronize_session=False)
            )
            if _linhas(resultado) != 1:
                raise ConflitoDeConcorrencia(
                    "A manutenção do recurso foi alterada por outra operação."
                )
            gravado.em_manutencao = desejada
        sessao.flush()

    def _abrir_alocacoes(
        self, sessao: Session, atuais: dict[_Chave, _Alocavel], instante: datetime
    ) -> None:
        for chave, recurso in atuais.items():
            gravado = self._gravado[chave]
            ocupante = _ocupante(recurso)
            if ocupante is None or ocupante == gravado.operacao_id:
                continue
            alocacao = AlocacaoModelo(
                id=uuid4(),
                operacao_id=ocupante,
                alocada_em=instante,
                **{_COLUNA_DA_ALOCACAO[chave[0]]: recurso.id},
            )
            sessao.add(alocacao)
            gravado.operacao_id = ocupante
            gravado.alocacao_id = alocacao.id
        sessao.flush()

    def _gravar_desativacoes(self, sessao: Session, recursos: Recursos) -> None:
        """``ativo = false`` para o que o domínio desativou; só se ainda livre e em serviço."""
        for recurso in recursos.desativados:
            chave = (_tipo(recurso), recurso.id)
            if chave not in self._gravado:
                continue  # criado e desativado na mesma unidade: nunca chegou a ser gravado
            modelo = _MODELO[chave[0]]
            resultado = sessao.execute(
                update(modelo)
                .where(modelo.id == recurso.id, modelo.ativo.is_(True))
                .values(ativo=False)
                .execution_options(synchronize_session=False)
            )
            if _linhas(resultado) != 1:
                raise ConflitoDeConcorrencia("O recurso já havia sido desativado.")
            del self._gravado[chave]
        sessao.flush()

    def uso_de_equipamentos(
        self, de: datetime, ate: datetime, agora: datetime
    ) -> list[UsoDeEquipamento]:
        """Soma, no banco, a parte de cada alocação de equipamento que cai em ``[de, ate)``.

        A alocação aberta (``liberada_em IS NULL``) vai até ``agora``. O mesmo equipamento nunca
        tem duas alocações abertas nem sobrepostas (índice único parcial e encerramento antes de
        reabrir), então somar os trechos não duplica tempo. ``LEFT JOIN`` mantém os equipamentos
        sem uso, com zero.
        """
        tipo = AlocacaoModelo.alocada_em.type
        de_, ate_, agora_ = (literal(x, tipo) for x in (de, ate, agora))
        fim = func.coalesce(AlocacaoModelo.liberada_em, agora_)
        inicio_no_periodo = func.greatest(AlocacaoModelo.alocada_em, de_)
        fim_no_periodo = func.least(fim, ate_)
        # Interseção positiva, ou um instante (início = fim) que cai dentro do período.
        no_periodo = or_(
            fim_no_periodo > inicio_no_periodo,
            and_(
                fim == AlocacaoModelo.alocada_em,
                AlocacaoModelo.alocada_em >= de_,
                AlocacaoModelo.alocada_em < ate_,
            ),
        )
        segundos = func.coalesce(
            func.sum(func.greatest(extract("epoch", fim_no_periodo - inicio_no_periodo), 0)).filter(
                AlocacaoModelo.id.is_not(None)
            ),  # sem alocação o LEFT JOIN traz NULLs
            0,
        )
        consulta = (
            select(
                EquipamentoModelo.id,
                EquipamentoModelo.nome,
                segundos.label("segundos"),
                func.count(func.distinct(AlocacaoModelo.operacao_id)).label("operacoes"),
            )
            .select_from(EquipamentoModelo)
            .outerjoin(
                AlocacaoModelo,
                and_(AlocacaoModelo.equipamento_id == EquipamentoModelo.id, no_periodo),
            )
            # Equipamento desativado só aparece se foi usado no período: o histórico não some.
            .where(or_(EquipamentoModelo.ativo, AlocacaoModelo.id.is_not(None)))
            .group_by(EquipamentoModelo.id, EquipamentoModelo.nome)
            .order_by(
                segundos.desc(),
                collate(EquipamentoModelo.nome, "C"),
                EquipamentoModelo.id,
            )
        )
        linhas = self._contexto.sessao.execute(consulta).all()
        return [
            UsoDeEquipamento(
                equipamento_id=id_,
                nome=nome,
                tempo_de_uso=timedelta(seconds=float(seg)),
                operacoes_atendidas=int(n),
            )
            for id_, nome, seg, n in linhas
        ]
