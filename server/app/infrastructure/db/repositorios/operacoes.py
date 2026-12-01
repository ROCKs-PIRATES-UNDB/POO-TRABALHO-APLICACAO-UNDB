"""Operações: leitura completa do agregado e gravação por diferença, com controle de versão.

O que é uma operação aqui
-------------------------
A linha ``operacao`` mais o que fica preso a ela: histórico, inspeções, ocorrências e
interrupções. ``obter`` lê tudo e guarda uma fotografia; ``salvar`` compara o objeto de domínio
(já alterado) com a fotografia e grava só a diferença:

- eventos e inspeções novos são **inseridos**; os já gravados nunca mudam nem somem
  (``HistoricoImutavel`` se o objeto vier sem um deles ou com um deles alterado);
- ocorrência nova é inserida; ocorrência existente só pode mudar a **resolução**;
- interrupção nova é inserida; interrupção aberta pode ser **encerrada** (uma vez).

A alocação de recursos não passa por aqui: é do ``RepositorioDeRecursos`` (a operação não guarda
quem a ocupa). Em um caso de uso que grava os dois, grave a operação primeiro.

Controle de concorrência
------------------------
- **Otimista (``versao``).** A versão lida fica guardada e o ``UPDATE`` é feito
  ``WHERE versao = <lida>``. Se outra transação confirmou uma alteração nesse intervalo,
  levanta-se ``ConflitoDeVersao`` e nada é gravado. A versão é da operação inteira: ela sobe em
  qualquer ``salvar`` que mude algo, inclusive quando só filhos mudam (ex.: ocorrência nova), o
  que faz duas pessoas registrando coisas diferentes na mesma operação conflitarem em vez de
  trabalharem sobre uma leitura velha.
- **Pessimista (``obter(..., bloquear=True)``).** ``SELECT … FOR UPDATE`` na linha da operação:
  quem decide a partir do que leu e não quer repetir a tentativa usa este. A segunda transação
  espera e lê o resultado da primeira. Convenção de ordem: **operação antes de recursos**; pedir o
  bloqueio de uma operação depois de bloquear os recursos é ``ErroDeUso``.

Dentro da unidade de trabalho, ``obter`` do mesmo id devolve o mesmo objeto.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import aggregate_order_by, array_agg
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.attributes import flag_modified

from app.application.erros import ErroDeUso, HistoricoImutavel
from app.application.repositorios import (
    FiltroDeOcorrencias,
    OcorrenciaComOperacao,
    OperacaoAnterior,
    PaginaDeOcorrencias,
    PaginaDeOperacoesAnteriores,
    TransportadoraDoMotorista,
)
from app.domain.erros import NaoEncontrado
from app.domain.fluxo import ESTADOS_TERMINAIS
from app.domain.operacao import Operacao
from app.domain.registros import EventoHistorico, Inspecao, Interrupcao, Ocorrencia
from app.domain.tipos import EstadoCaminhao, EstadoOcorrencia, TipoOcorrencia
from app.infrastructure.db.mapeadores import operacao as mapa
from app.infrastructure.db.modelos import (
    CaminhaoModelo,
    EventoHistoricoModelo,
    InspecaoModelo,
    InterrupcaoModelo,
    OcorrenciaModelo,
    OperacaoModelo,
    TransportadoraModelo,
)
from app.infrastructure.db.repositorios._contexto import ContextoDeSessao

_CARREGAR = (
    selectinload(OperacaoModelo.caminhao),
    selectinload(OperacaoModelo.motorista),
    selectinload(OperacaoModelo.transportadora),
    selectinload(OperacaoModelo.eventos),
    selectinload(OperacaoModelo.inspecoes),
    selectinload(OperacaoModelo.ocorrencias),
    selectinload(OperacaoModelo.interrupcoes),
)


def _liberada_em_sql():
    """Subconsulta escalar: o instante da liberação da operação (a linha de ``operacao`` da consulta
    externa), isto é, o último evento do histórico que levou a ``FINALIZADO``.

    É a versão SQL de ``liberada_em()`` (``casos_de_uso/consultas.py``), que percorre o histórico
    do fim para o começo. As duas coincidem porque ``FINALIZADO`` é terminal (``fluxo.py`` não dá
    transição de saída): há no máximo UM evento com ``estado_novo = FINALIZADO`` por operação, então
    "o último por ``ordem``" (Python) e "o de maior ``ocorrido_em``" (SQL) são o mesmo evento.
    Compartilhada por ``listar_anteriores_da_placa`` e ``contar_liberadas`` para a regra existir
    uma só vez no SQL."""
    return (
        select(func.max(EventoHistoricoModelo.ocorrido_em))
        .where(
            EventoHistoricoModelo.operacao_id == OperacaoModelo.id,
            EventoHistoricoModelo.estado_novo == EstadoCaminhao.FINALIZADO,
        )
        .correlate(OperacaoModelo)
        .scalar_subquery()
    )


@dataclass
class _Rastro:
    """A operação de domínio, a linha que a originou e o que estava gravado quando foi lida."""

    dominio: Operacao
    modelo: OperacaoModelo
    eventos: dict[UUID, EventoHistorico]
    inspecoes: dict[UUID, Inspecao]
    ocorrencias: dict[UUID, Ocorrencia]
    interrupcoes: dict[UUID, Interrupcao]
    ocorrencias_modelo: dict[UUID, OcorrenciaModelo]
    interrupcoes_modelo: dict[UUID, InterrupcaoModelo]


def _copia(o: Ocorrencia) -> Ocorrencia:
    from dataclasses import replace

    return replace(o)


def _sem_resolucao(o: Ocorrencia) -> tuple[object, ...]:
    """Os campos de uma ocorrência que, depois de gravada, não podem mais mudar."""
    return (
        o.tipo,
        o.descricao,
        o.criada_em,
        o.responsavel_id,
        o.severidade,
        o.impacto,
        o.recurso_tipo,
        o.recurso_id,
        o.operacao_id,
    )


@dataclass
class _Filhos:
    """Linhas filhas já montadas (função pura), prontas para gravar na ordem certa."""

    eventos: list[EventoHistoricoModelo]
    inspecoes: list[InspecaoModelo]
    ocorrencias: list[OcorrenciaModelo]
    interrupcoes: list[InterrupcaoModelo]

    @classmethod
    def de(
        cls,
        operacao: Operacao,
        *,
        eventos: Collection[EventoHistorico],
        inspecoes: Collection[Inspecao],
        ocorrencias: Collection[Ocorrencia],
        interrupcoes: Collection[Interrupcao],
    ) -> _Filhos:
        return cls(
            eventos=[mapa.evento_para_modelo(e, operacao.id) for e in eventos],
            inspecoes=[mapa.inspecao_para_modelo(i, operacao.id) for i in inspecoes],
            ocorrencias=[mapa.ocorrencia_para_modelo(o, operacao.id) for o in ocorrencias],
            interrupcoes=[mapa.interrupcao_para_modelo(i, operacao.id) for i in interrupcoes],
        )

    def gravar(self, sessao: Session) -> None:
        # Adicionados na ordem do domínio: o banco numera ``ordem`` na ordem de inserção.
        sessao.add_all(self.eventos)
        sessao.add_all(self.inspecoes)
        sessao.add_all(self.ocorrencias)
        sessao.flush()  # a interrupção aponta para a ocorrência (chave composta)
        sessao.add_all(self.interrupcoes)
        sessao.flush()


class RepositorioDeOperacoesSql:
    def __init__(self, contexto: ContextoDeSessao) -> None:
        self._contexto = contexto
        self._rastros: dict[UUID, _Rastro] = {}
        self._bloqueadas: set[UUID] = set()

    # --- leitura ---------------------------------------------------------------------------
    def obter(self, id_: UUID, *, bloquear: bool = False) -> Operacao:
        sessao = self._contexto.sessao
        if bloquear and self._contexto.recursos_bloqueados:
            raise ErroDeUso("Bloqueie a operação antes dos recursos (ordem fixa, evita deadlock).")
        rastro = self._rastros.get(id_)
        if rastro is not None:
            if bloquear and id_ not in self._bloqueadas:
                raise ErroDeUso(
                    "A operação já foi lida sem bloqueio nesta unidade de trabalho; "
                    "peça o bloqueio na primeira leitura."
                )
            return rastro.dominio
        consulta = select(OperacaoModelo).where(OperacaoModelo.id == id_).options(*_CARREGAR)
        if bloquear:
            consulta = consulta.with_for_update(of=OperacaoModelo)
        with self._contexto.operando():
            modelo = sessao.scalars(consulta).one_or_none()
        if modelo is None:
            raise NaoEncontrado("Operação não encontrada.")
        if bloquear:
            self._bloqueadas.add(id_)
        return self._rastrear(modelo).dominio

    def buscar_ativa_do_caminhao(self, caminhao_id: UUID) -> Operacao | None:
        consulta = (
            select(OperacaoModelo)
            .where(
                OperacaoModelo.caminhao_id == caminhao_id,
                OperacaoModelo.estado.not_in(ESTADOS_TERMINAIS),
            )
            .options(*_CARREGAR)
        )
        modelo = self._contexto.sessao.scalars(consulta).one_or_none()
        return None if modelo is None else self._rastrear(modelo).dominio

    def listar_por_estados(self, estados: Collection[EstadoCaminhao]) -> list[Operacao]:
        if not estados:
            return []
        consulta = (
            select(OperacaoModelo)
            .where(OperacaoModelo.estado.in_(list(estados)))
            .order_by(OperacaoModelo.chegada_em, OperacaoModelo.id)
            .options(*_CARREGAR)
        )
        modelos = self._contexto.sessao.scalars(consulta).all()
        return [self._rastrear(m).dominio for m in modelos]

    def listar_por_chegada(self, de: datetime, ate: datetime) -> list[Operacao]:
        consulta = (
            select(OperacaoModelo)
            .where(OperacaoModelo.chegada_em >= de, OperacaoModelo.chegada_em < ate)
            .order_by(OperacaoModelo.chegada_em, OperacaoModelo.id)
            .options(*_CARREGAR)
        )
        modelos = self._contexto.sessao.scalars(consulta).all()
        return [self._rastrear(m).dominio for m in modelos]

    def listar_ocorrencias(
        self, filtro: FiltroDeOcorrencias, *, limite: int, deslocamento: int = 0
    ) -> PaginaDeOcorrencias:
        """Uma consulta com junção (ocorrência -> operação -> caminhão -> transportadora): lê só
        as colunas necessárias, sem carregar as operações e sem N+1. Não rastreia nem põe a
        operação na sessão: o resultado não serve para ``salvar``."""
        if limite < 0 or deslocamento < 0:
            raise ErroDeUso("Limite e deslocamento não podem ser negativos.")
        sessao = self._contexto.sessao
        sem_estado = [
            OcorrenciaModelo.tipo == filtro.tipo if filtro.tipo is not None else None,
            OcorrenciaModelo.severidade == filtro.severidade
            if filtro.severidade is not None
            else None,
            OcorrenciaModelo.operacao_id == filtro.operacao_id
            if filtro.operacao_id is not None
            else None,
            CaminhaoModelo.placa == filtro.placa if filtro.placa is not None else None,
        ]
        condicoes = [c for c in sem_estado if c is not None]
        juncao = (
            OcorrenciaModelo.operacao_id == OperacaoModelo.id,
            OperacaoModelo.caminhao_id == CaminhaoModelo.id,
        )
        contagem = {
            estado: quantidade
            for estado, quantidade in sessao.execute(
                select(OcorrenciaModelo.estado, func.count())
                .join(OperacaoModelo, juncao[0])
                .join(CaminhaoModelo, juncao[1])
                .where(*condicoes)
                .group_by(OcorrenciaModelo.estado)
            ).tuples()
        }
        abertas = contagem.get(EstadoOcorrencia.ABERTA, 0)
        resolvidas = contagem.get(EstadoOcorrencia.RESOLVIDA, 0)
        if filtro.estado is None:
            total = abertas + resolvidas
        else:
            total = contagem.get(filtro.estado, 0)
        consulta = (
            select(
                OcorrenciaModelo,
                OperacaoModelo.tipo,
                OperacaoModelo.estado,
                OperacaoModelo.cancelada,
                CaminhaoModelo.placa,
                TransportadoraModelo.nome,
            )
            .join(OperacaoModelo, juncao[0])
            .join(CaminhaoModelo, juncao[1])
            .join(TransportadoraModelo, OperacaoModelo.transportadora_id == TransportadoraModelo.id)
            .where(*condicoes)
            .order_by(
                case((OcorrenciaModelo.estado == EstadoOcorrencia.ABERTA, 0), else_=1),
                OcorrenciaModelo.criada_em.desc(),
                OcorrenciaModelo.id,
            )
            .limit(limite)
            .offset(deslocamento)
        )
        if filtro.estado is not None:
            consulta = consulta.where(OcorrenciaModelo.estado == filtro.estado)
        linhas = sessao.execute(consulta).tuples().all()
        itens = [
            OcorrenciaComOperacao(
                ocorrencia=mapa.ocorrencia_para_dominio(oc),
                operacao_id=oc.operacao_id,
                placa=placa,
                transportadora=transportadora,
                tipo_operacao=tipo_operacao,
                estado_operacao=estado_operacao,
                operacao_cancelada=cancelada,
            )
            for oc, tipo_operacao, estado_operacao, cancelada, placa, transportadora in linhas
        ]
        return PaginaDeOcorrencias(itens=itens, total=total, abertas=abertas, resolvidas=resolvidas)

    def contar_chegadas_por_hora(self, de: datetime, ate: datetime, fuso: str) -> dict[int, int]:
        """Uma agregação sobre ``operacao.chegada_em`` (``timestamptz``, instante absoluto).

        ``timezone(fuso, chegada_em)`` devolve a hora de parede no fuso do terminal (o banco aplica
        as regras do fuso, inclusive mudanças de horário) e ``extract(hour ...)`` a hora do dia. O
        intervalo ``[de, ate)`` é comparado em instantes, sem converter; cada linha é uma operação.
        """
        hora = func.extract("hour", func.timezone(fuso, OperacaoModelo.chegada_em))
        linhas = self._contexto.sessao.execute(
            select(hora, func.count())
            .where(OperacaoModelo.chegada_em >= de, OperacaoModelo.chegada_em < ate)
            .group_by(hora)
        ).tuples()
        return {int(h): quantidade for h, quantidade in linhas}

    def contar_liberadas(self, de: datetime, ate: datetime) -> int:
        """Um ``SELECT count(*)`` sobre ``operacao``: as ``FINALIZADO`` cuja liberação (subconsulta
        ``_liberada_em_sql``) está em ``[de, ate)``. Não carrega o agregado nem relacionamento
        algum: o banco devolve só o número. Liberação nula (sem evento de finalização) nunca
        casa."""
        liberada_em = _liberada_em_sql()
        total = self._contexto.sessao.scalar(
            select(func.count())
            .select_from(OperacaoModelo)
            .where(
                OperacaoModelo.estado == EstadoCaminhao.FINALIZADO,
                liberada_em >= de,
                liberada_em < ate,
            )
        )
        return total or 0

    def contar_ocorrencias_por_tipo(self, de: datetime, ate: datetime) -> dict[TipoOcorrencia, int]:
        """Uma agregação (``GROUP BY tipo``) sobre ``ocorrencia.criada_em`` em ``[de, ate)``, sem
        junção com a operação: o estado dela não entra, nem o da ocorrência. Cada linha da tabela
        é uma ocorrência, então nenhuma é contada duas vezes."""
        linhas = self._contexto.sessao.execute(
            select(OcorrenciaModelo.tipo, func.count())
            .where(OcorrenciaModelo.criada_em >= de, OcorrenciaModelo.criada_em < ate)
            .group_by(OcorrenciaModelo.tipo)
        ).tuples()
        return {tipo: quantidade for tipo, quantidade in linhas}

    def listar_anteriores_da_placa(
        self, placa: str, *, limite: int, deslocamento: int = 0
    ) -> PaginaDeOperacoesAnteriores:
        """Duas consultas (contagem e página), ambas filtradas por ``placa = :placa`` (igualdade
        exata, índice único da placa) e ``estado = FINALIZADO``. A liberação vem de uma subconsulta
        correlacionada sobre ``historico_evento`` (índice ``operacao_id, ordem``); a ordem e a
        página são resolvidas no banco, sem carregar o agregado e sem N+1."""
        if limite < 0 or deslocamento < 0:
            raise ErroDeUso("Limite e deslocamento não podem ser negativos.")
        sessao = self._contexto.sessao
        condicoes = (
            CaminhaoModelo.placa == placa,
            OperacaoModelo.estado == EstadoCaminhao.FINALIZADO,
        )
        total = sessao.scalar(
            select(func.count())
            .select_from(OperacaoModelo)
            .join(CaminhaoModelo, OperacaoModelo.caminhao_id == CaminhaoModelo.id)
            .where(*condicoes)
        )
        liberada_em = _liberada_em_sql()
        linhas = (
            sessao.execute(
                select(
                    OperacaoModelo.id,
                    CaminhaoModelo.placa,
                    TransportadoraModelo.nome,
                    OperacaoModelo.tipo,
                    OperacaoModelo.chegada_em,
                    OperacaoModelo.iniciada_em,
                    liberada_em.label("liberada_em"),
                    OperacaoModelo.cancelada,
                    OperacaoModelo.motivo_cancelamento,
                )
                .join(CaminhaoModelo, OperacaoModelo.caminhao_id == CaminhaoModelo.id)
                .join(
                    TransportadoraModelo,
                    OperacaoModelo.transportadora_id == TransportadoraModelo.id,
                )
                .where(*condicoes)
                .order_by(
                    liberada_em.desc().nulls_last(),
                    OperacaoModelo.chegada_em.desc(),
                    OperacaoModelo.id,
                )
                .limit(limite)
                .offset(deslocamento)
            )
            .tuples()
            .all()
        )
        return PaginaDeOperacoesAnteriores(
            itens=[OperacaoAnterior(*linha) for linha in linhas], total=total or 0
        )

    def listar_descricoes_de_carga(self, *, limite: int, comprimento_maximo: int) -> list[str]:
        """Uma agregação só, sem carregar operações: ``WHERE NOT cancelada`` e descrição de até
        ``comprimento_maximo`` caracteres, ``GROUP BY`` a descrição normalizada (``lower`` +
        espaços repetidos reduzidos + ``btrim``, a mesma forma da transportadora, D3-T; acentos
        ficam como estão) e ``count(*)``. De cada grupo sai a variante ORIGINAL da operação mais
        recente (``array_agg ... ORDER BY chegada_em DESC``), nunca uma string reconstruída.
        ``ORDER BY`` e ``LIMIT`` no banco. Ordem determinística: frequência, uso mais recente e a
        descrição normalizada. Sem filtro por texto: nada digitado chega ao SQL."""
        if limite < 1 or comprimento_maximo < 1:
            raise ErroDeUso("O limite e o comprimento máximo devem ser positivos.")
        descricao = OperacaoModelo.descricao_carga
        chave = func.lower(func.regexp_replace(func.btrim(descricao), r"\s+", " ", "g"))
        ocorrencias = func.count()
        ultimo_uso = func.max(OperacaoModelo.chegada_em)
        variante_recente = array_agg(
            aggregate_order_by(
                descricao, OperacaoModelo.chegada_em.desc(), OperacaoModelo.id.desc()
            )
        )[1]
        linhas = self._contexto.sessao.scalars(
            select(variante_recente)
            .where(
                OperacaoModelo.cancelada.is_(False),
                func.char_length(func.btrim(descricao)) <= comprimento_maximo,
            )
            .group_by(chave)
            .order_by(ocorrencias.desc(), ultimo_uso.desc(), chave)
            .limit(limite)
        ).all()
        return list(linhas)

    def listar_transportadoras_do_motorista(
        self, motorista_id: UUID, *, limite: int
    ) -> list[TransportadoraDoMotorista]:
        """Uma agregação só, sem carregar operações: ``WHERE motorista_id = :id AND NOT cancelada``
        (índice ``ix_operacao_motorista_id``), ``GROUP BY`` a transportadora pelo ``id`` (que o
        banco já unifica por nome sem caixa nem espaços repetidos, D3-T), ``count(*)`` e a chegada
        mais recente de cada uma só para o desempate (não sai na resposta). ``ORDER BY`` e
        ``LIMIT`` no banco. Ordem determinística: frequência, recência, nome (sem caixa) e id."""
        if limite < 1:
            raise ErroDeUso("O limite deve ser positivo.")
        ocorrencias = func.count().label("ocorrencias")
        ultima_chegada = func.max(OperacaoModelo.chegada_em)
        linhas = (
            self._contexto.sessao.execute(
                select(TransportadoraModelo.id, TransportadoraModelo.nome, ocorrencias)
                .select_from(OperacaoModelo)
                .join(
                    TransportadoraModelo,
                    OperacaoModelo.transportadora_id == TransportadoraModelo.id,
                )
                .where(
                    OperacaoModelo.motorista_id == motorista_id, OperacaoModelo.cancelada.is_(False)
                )
                .group_by(TransportadoraModelo.id, TransportadoraModelo.nome)
                .order_by(
                    ocorrencias.desc(),
                    ultima_chegada.desc(),
                    func.lower(TransportadoraModelo.nome),
                    TransportadoraModelo.id,
                )
                .limit(limite)
            )
            .tuples()
            .all()
        )
        return [TransportadoraDoMotorista(id_, nome, total) for id_, nome, total in linhas]

    def _rastrear(self, modelo: OperacaoModelo) -> _Rastro:
        existente = self._rastros.get(modelo.id)
        if existente is not None:
            return existente
        dominio = mapa.operacao_para_dominio(modelo)
        rastro = _Rastro(
            dominio=dominio,
            modelo=modelo,
            eventos={e.id: e for e in dominio.historico},
            inspecoes={i.id: i for i in dominio.inspecoes},
            ocorrencias={o.id: _copia(o) for o in dominio.ocorrencias},
            interrupcoes={i.ocorrencia_id: i for i in dominio.interrupcoes},
            ocorrencias_modelo={o.id: o for o in modelo.ocorrencias},
            interrupcoes_modelo={i.ocorrencia_id: i for i in modelo.interrupcoes},
        )
        self._rastros[modelo.id] = rastro
        return rastro

    # --- gravação --------------------------------------------------------------------------
    def adicionar(self, operacao: Operacao) -> None:
        if operacao.id in self._rastros:
            raise ErroDeUso("Esta operação já pertence a esta unidade de trabalho.")
        sessao = self._contexto.sessao
        modelo = OperacaoModelo(id=operacao.id, **mapa.campos_da_operacao(operacao))
        filhos = _Filhos.de(
            operacao,
            eventos=operacao.historico,
            inspecoes=operacao.inspecoes,
            ocorrencias=operacao.ocorrencias,
            interrupcoes=operacao.interrupcoes,
        )
        with self._contexto.operando():
            sessao.add(modelo)
            sessao.flush()
            filhos.gravar(sessao)
        # A fotografia é feita sobre o que ficou gravado, para o primeiro ``salvar`` comparar certo.
        self._rastros[operacao.id] = _Rastro(
            dominio=operacao,
            modelo=modelo,
            eventos={e.id: e for e in operacao.historico},
            inspecoes={i.id: i for i in operacao.inspecoes},
            ocorrencias={o.id: _copia(o) for o in operacao.ocorrencias},
            interrupcoes={i.ocorrencia_id: i for i in operacao.interrupcoes},
            ocorrencias_modelo={m.id: m for m in filhos.ocorrencias},
            interrupcoes_modelo={m.ocorrencia_id: m for m in filhos.interrupcoes},
        )

    def salvar(self, operacao: Operacao) -> None:
        rastro = self._rastros.get(operacao.id)
        if rastro is None or rastro.dominio is not operacao:
            raise ErroDeUso("Esta operação não foi lida nem adicionada por este repositório.")
        sessao = self._contexto.sessao

        # Tudo o que pode recusar por regra (e não por banco) acontece antes de escrever: uma
        # recusa aqui não deixa nada gravado pela metade nem inutiliza a unidade de trabalho.
        novos_eventos = self._novos_eventos(rastro, operacao)
        novas_inspecoes = self._novas_inspecoes(rastro, operacao)
        novas_ocorrencias = [o for o in operacao.ocorrencias if o.id not in rastro.ocorrencias]
        resolvidas = self._resolvidas(rastro, operacao)
        novas_interrupcoes = [
            i for i in operacao.interrupcoes if i.ocorrencia_id not in rastro.interrupcoes
        ]
        encerradas = self._encerradas(rastro, operacao)
        filhos = _Filhos.de(
            operacao,
            eventos=novos_eventos,
            inspecoes=novas_inspecoes,
            ocorrencias=novas_ocorrencias,
            interrupcoes=novas_interrupcoes,
        )
        campos = mapa.campos_da_operacao(operacao)
        filhos_mudaram = bool(
            novos_eventos
            or novas_inspecoes
            or novas_ocorrencias
            or resolvidas
            or novas_interrupcoes
            or encerradas
        )

        with self._contexto.operando():
            modelo = rastro.modelo
            for coluna, valor in campos.items():
                setattr(modelo, coluna, valor)
            if filhos_mudaram and not sessao.is_modified(modelo):
                # Só filhos mudaram: força o UPDATE da linha para a versão subir.
                flag_modified(modelo, "estado")
            if sessao.is_modified(modelo):
                sessao.flush()  # a conferência de versão acontece aqui, antes dos filhos
            filhos.gravar(sessao)
            for ocorrencia in resolvidas:
                gravada = rastro.ocorrencias_modelo[ocorrencia.id]
                gravada.estado = ocorrencia.estado
                gravada.resolvida_em = ocorrencia.resolvida_em
                gravada.resolvida_por = ocorrencia.resolvida_por
            for interrupcao in encerradas:
                gravada_i = rastro.interrupcoes_modelo[interrupcao.ocorrencia_id]
                gravada_i.encerrada_em = interrupcao.encerrada_em
                gravada_i.desfecho = interrupcao.desfecho
            sessao.flush()

        # Nova fotografia: o próximo ``salvar`` compara com o que acabou de ser gravado.
        rastro.eventos = {e.id: e for e in operacao.historico}
        rastro.inspecoes = {i.id: i for i in operacao.inspecoes}
        rastro.ocorrencias = {o.id: _copia(o) for o in operacao.ocorrencias}
        rastro.interrupcoes = {i.ocorrencia_id: i for i in operacao.interrupcoes}
        rastro.ocorrencias_modelo.update({m.id: m for m in filhos.ocorrencias})
        rastro.interrupcoes_modelo.update({m.ocorrencia_id: m for m in filhos.interrupcoes})

    # --- diferenças ------------------------------------------------------------------------
    @staticmethod
    def _novos_eventos(rastro: _Rastro, operacao: Operacao) -> list[EventoHistorico]:
        atuais = {e.id: e for e in operacao.historico}
        for id_, gravado in rastro.eventos.items():
            if atuais.get(id_) != gravado:
                raise HistoricoImutavel(
                    "O histórico da operação não pode ser alterado nem apagado."
                )
        return [e for e in operacao.historico if e.id not in rastro.eventos]

    @staticmethod
    def _novas_inspecoes(rastro: _Rastro, operacao: Operacao) -> list[Inspecao]:
        atuais = {i.id: i for i in operacao.inspecoes}
        for id_, gravada in rastro.inspecoes.items():
            if atuais.get(id_) != gravada:
                raise HistoricoImutavel(
                    "Uma inspeção registrada não pode ser alterada nem apagada."
                )
        return [i for i in operacao.inspecoes if i.id not in rastro.inspecoes]

    @staticmethod
    def _resolvidas(rastro: _Rastro, operacao: Operacao) -> list[Ocorrencia]:
        atuais = {o.id: o for o in operacao.ocorrencias}
        resolvidas: list[Ocorrencia] = []
        for id_, gravada in rastro.ocorrencias.items():
            atual = atuais.get(id_)
            if atual is None or _sem_resolucao(atual) != _sem_resolucao(gravada):
                raise HistoricoImutavel("Uma ocorrência registrada só pode ser resolvida.")
            if (atual.estado, atual.resolvida_em, atual.resolvida_por) != (
                gravada.estado,
                gravada.resolvida_em,
                gravada.resolvida_por,
            ):
                resolvidas.append(atual)
        return resolvidas

    @staticmethod
    def _encerradas(rastro: _Rastro, operacao: Operacao) -> list[Interrupcao]:
        atuais = {i.ocorrencia_id: i for i in operacao.interrupcoes}
        encerradas: list[Interrupcao] = []
        for id_, gravada in rastro.interrupcoes.items():
            atual = atuais.get(id_)
            if atual is None:
                raise HistoricoImutavel("O histórico de interrupções não pode ser apagado.")
            if atual == gravada:
                continue
            if not gravada.aberta or atual.aberta:
                raise HistoricoImutavel("Uma interrupção só pode ser encerrada, uma vez.")
            mesmos_dados = (atual.interrompida_em, atual.minutos_operados, atual.doca_id) == (
                gravada.interrompida_em,
                gravada.minutos_operados,
                gravada.doca_id,
            )
            if not mesmos_dados:
                raise HistoricoImutavel("Uma interrupção só pode ser encerrada, uma vez.")
            encerradas.append(atual)
        return encerradas
