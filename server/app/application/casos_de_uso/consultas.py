"""Consultas (B8): lista de operações, recursos, fila, painel e relatório.

Só leitura: nenhum destes casos de uso grava, trava linha ou emite evento. A fila usa a política
vigente gravada no banco (ou a padrão) e o MESMO ordenador do domínio; o painel e o relatório só
contam e somam o que as operações e os recursos já dizem. Nenhuma meta, limite ou "nível de
serviço" é inventado aqui: sem requisito, o painel mostra números, não semáforos.

Limite conhecido: o relatório carrega as operações finalizadas e filtra o período em memória
(suficiente para o porte acadêmico); com volume real, a filtragem desce para uma consulta SQL.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from app.application.repositorios import (
    FiltroDeOcorrencias,
    PaginaDeOcorrencias,
    PaginaDeOperacoesAnteriores,
    TransportadoraDoMotorista,
)
from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho
from app.core.tempo import Relogio
from app.domain.cadastro import Motorista, normalizar_placa
from app.domain.erros import ErroDeValidacao
from app.domain.fila import FilaAtendimento, ItemFila
from app.domain.operacao import Operacao
from app.domain.permissoes import POLITICA_VIGENTE, REGISTRAR_CHEGADA, PoliticaDeFuncoes
from app.domain.recursos import Capacidade, Recursos
from app.domain.tipos import (
    CaracteristicaCarga,
    EstadoCaminhao,
    EstadoOcorrencia,
    TipoOperacao,
)

ESTADOS_ATIVOS: frozenset[EstadoCaminhao] = frozenset(
    e for e in EstadoCaminhao if e is not EstadoCaminhao.FINALIZADO
)


class ListarOperacoes:
    """Operações por estado (ativas por padrão), da chegada mais antiga para a mais nova."""

    def __init__(self, fabrica: FabricaDeUnidadeDeTrabalho) -> None:
        self._fabrica = fabrica

    def executar(self, estados: Collection[EstadoCaminhao] | None = None) -> list[Operacao]:
        with self._fabrica() as uow:
            return uow.operacoes.listar_por_estados(estados or ESTADOS_ATIVOS)


class ListarOcorrencias:
    """Ocorrências de todas as operações (ativas ou finalizadas), com a placa e o estado da
    operação. Só leitura: não resolve, não registra e não depende do estado da operação.

    A resolução continua sendo do ``ResolverOcorrencia`` (mesma regra, mesma matriz de funções).
    """

    LIMITE_PADRAO = 100
    LIMITE_MAXIMO = 500

    def __init__(self, fabrica: FabricaDeUnidadeDeTrabalho) -> None:
        self._fabrica = fabrica

    def executar(
        self,
        filtro: FiltroDeOcorrencias | None = None,
        *,
        limite: int = LIMITE_PADRAO,
        deslocamento: int = 0,
    ) -> PaginaDeOcorrencias:
        if not 1 <= limite <= self.LIMITE_MAXIMO:
            raise ErroDeValidacao(f"O limite deve estar entre 1 e {self.LIMITE_MAXIMO}.")
        if deslocamento < 0:
            raise ErroDeValidacao("O deslocamento não pode ser negativo.")
        with self._fabrica() as uow:  # sem commit: nada é gravado
            return uow.operacoes.listar_ocorrencias(
                filtro or FiltroDeOcorrencias(), limite=limite, deslocamento=deslocamento
            )


class ListarOperacoesAnteriores:
    """Operações já liberadas (concluídas ou canceladas) de UMA placa, da mais recente para a mais
    antiga. A placa é normalizada como no cadastro (``normalizar_placa``: placa inválida é erro de
    validação) e comparada por igualdade exata. Só leitura; as operações ativas ficam na fila."""

    LIMITE_PADRAO = 20
    LIMITE_MAXIMO = 100

    def __init__(self, fabrica: FabricaDeUnidadeDeTrabalho) -> None:
        self._fabrica = fabrica

    def executar(
        self, placa: str, *, limite: int = LIMITE_PADRAO, deslocamento: int = 0
    ) -> PaginaDeOperacoesAnteriores:
        if not 1 <= limite <= self.LIMITE_MAXIMO:
            raise ErroDeValidacao(f"O limite deve estar entre 1 e {self.LIMITE_MAXIMO}.")
        if deslocamento < 0:
            raise ErroDeValidacao("O deslocamento não pode ser negativo.")
        canonica = normalizar_placa(placa)
        with self._fabrica() as uow:  # sem commit: nada é gravado
            return uow.operacoes.listar_anteriores_da_placa(
                canonica, limite=limite, deslocamento=deslocamento
            )


class ConsultarMotoristaPorDocumento:
    """Motorista já cadastrado com este documento, ou ``None`` (ajuda no registro da chegada).

    Só leitura. A busca é por **igualdade exata** do documento normalizado (D4-M,
    ``normalizar_documento``): não existe busca por fragmento, então a consulta não permite
    "adivinhar" nomes a partir de pedaços de CPF/CNH. Quem consulta precisa poder registrar chegadas
    (``REGISTRAR_CHEGADA``), a mesma permissão de quem usa o resultado; a conferência vem antes de
    qualquer leitura do cadastro.

    A consulta NÃO muda a regra de cadastro: o registro da chegada continua decidindo sozinho, pelo
    documento, se reaproveita o motorista ou cria um (D4-M). O resultado é só um auxílio de tela.
    """

    def __init__(
        self,
        fabrica: FabricaDeUnidadeDeTrabalho,
        politica: PoliticaDeFuncoes = POLITICA_VIGENTE,
    ) -> None:
        self._fabrica = fabrica
        self._politica = politica

    def executar(self, documento: str, *, responsavel_id: UUID) -> Motorista | None:
        with self._fabrica() as uow:  # sem commit: nada é gravado
            responsavel = uow.funcionarios.obter(responsavel_id)
            self._politica.verificar(REGISTRAR_CHEGADA, responsavel)
            return uow.motoristas.buscar_por_documento(documento)


class ListarDescricoesDeCarga:
    """Até ``LIMITE`` descrições de carga já usadas, para sugerir no campo "Descrição da carga" do
    registro da chegada. Só leitura; ajuda de preenchimento, nunca restrição.

    Agrupa as descrições ignorando caixa e espaços (pontas e repetidos), da mais frequente para a
    menos, recência no empate, e devolve a grafia ORIGINAL mais recente de cada grupo. Operações
    canceladas não contam e descrições com mais de ``COMPRIMENTO_MAXIMO`` caracteres (o limite do
    campo no formulário) ficam de fora. A agregação e o limite são do banco. Quem consulta precisa
    poder registrar chegadas (``REGISTRAR_CHEGADA``); a conferência vem antes de qualquer leitura.
    """

    LIMITE = 50
    COMPRIMENTO_MAXIMO = 120

    def __init__(
        self,
        fabrica: FabricaDeUnidadeDeTrabalho,
        politica: PoliticaDeFuncoes = POLITICA_VIGENTE,
    ) -> None:
        self._fabrica = fabrica
        self._politica = politica

    def executar(self, *, responsavel_id: UUID) -> list[str]:
        with self._fabrica() as uow:  # sem commit: nada é gravado
            responsavel = uow.funcionarios.obter(responsavel_id)
            self._politica.verificar(REGISTRAR_CHEGADA, responsavel)
            return uow.operacoes.listar_descricoes_de_carga(
                limite=self.LIMITE, comprimento_maximo=self.COMPRIMENTO_MAXIMO
            )


class ListarTransportadorasDoMotorista:
    """Até ``LIMITE`` transportadoras que o motorista (pelo ``id``) já usou, para sugerir no campo
    Transportadora do registro da chegada. Só leitura; ajuda de preenchimento, nunca restrição.

    Conta só operações NÃO canceladas: uma operação cancelada não pesa na frequência nem na
    recência. A agregação e o limite são do banco. Motorista sem histórico, ou que não existe, volta
    lista vazia (não achar não é erro). Quem consulta precisa poder registrar chegadas
    (``REGISTRAR_CHEGADA``); a conferência vem antes de qualquer leitura do histórico.
    """

    LIMITE = 5

    def __init__(
        self,
        fabrica: FabricaDeUnidadeDeTrabalho,
        politica: PoliticaDeFuncoes = POLITICA_VIGENTE,
    ) -> None:
        self._fabrica = fabrica
        self._politica = politica

    def executar(
        self, motorista_id: UUID, *, responsavel_id: UUID
    ) -> list[TransportadoraDoMotorista]:
        with self._fabrica() as uow:  # sem commit: nada é gravado
            responsavel = uow.funcionarios.obter(responsavel_id)
            self._politica.verificar(REGISTRAR_CHEGADA, responsavel)
            return uow.operacoes.listar_transportadoras_do_motorista(
                motorista_id, limite=self.LIMITE
            )


class ListarRecursos:
    def __init__(self, fabrica: FabricaDeUnidadeDeTrabalho) -> None:
        self._fabrica = fabrica

    def executar(self) -> Recursos:
        with self._fabrica() as uow:
            return uow.recursos.carregar()


class ObterCapacidade:
    """A capacidade atual do terminal (RF10): recursos ATIVOS por grupo e situação."""

    def __init__(self, fabrica: FabricaDeUnidadeDeTrabalho) -> None:
        self._fabrica = fabrica

    def executar(self) -> Capacidade:
        with self._fabrica() as uow:
            return uow.recursos.carregar().capacidade()


class ObterFila:
    """A fila de atendimento ordenada pela política vigente, com a pontuação explicada."""

    def __init__(self, fabrica: FabricaDeUnidadeDeTrabalho, relogio: Relogio) -> None:
        self._fabrica = fabrica
        self._relogio = relogio

    def executar(self) -> list[ItemFila]:
        agora = self._relogio.agora()
        with self._fabrica() as uow:
            politica = uow.politica_fila.vigente()
            operacoes = uow.operacoes.listar_por_estados(ESTADOS_ATIVOS)
        return FilaAtendimento(politica).ordenar(operacoes, agora)


@dataclass(frozen=True)
class ResumoDeRecursos:
    total: int
    por_estado: dict[str, int]


@dataclass(frozen=True)
class Painel:
    gerado_em: datetime
    operacoes_ativas: int
    operacoes_por_estado: dict[str, int]
    fila_tamanho: int
    maior_espera_na_fila_minutos: float
    vagas: ResumoDeRecursos
    docas: ResumoDeRecursos
    equipamentos: ResumoDeRecursos
    areas_interditadas: int
    ocorrencias_abertas: int
    ocorrencias_abertas_por_tipo: dict[str, int]


def _resumo(recursos: Collection[object]) -> ResumoDeRecursos:
    contagem = Counter(r.estado.value for r in recursos)  # type: ignore[attr-defined]
    return ResumoDeRecursos(total=len(recursos), por_estado=dict(sorted(contagem.items())))


class ObterPainel:
    def __init__(self, fabrica: FabricaDeUnidadeDeTrabalho, relogio: Relogio) -> None:
        self._fabrica = fabrica
        self._relogio = relogio

    def executar(self) -> Painel:
        agora = self._relogio.agora()
        with self._fabrica() as uow:
            politica = uow.politica_fila.vigente()
            operacoes = uow.operacoes.listar_por_estados(ESTADOS_ATIVOS)
            recursos = uow.recursos.carregar()
        fila = FilaAtendimento(politica).ordenar(operacoes, agora)
        abertas = [
            o for op in operacoes for o in op.ocorrencias if o.estado is EstadoOcorrencia.ABERTA
        ]
        por_estado = Counter(op.estado.value for op in operacoes)
        return Painel(
            gerado_em=agora,
            operacoes_ativas=len(operacoes),
            operacoes_por_estado={e.value: por_estado.get(e.value, 0) for e in ESTADOS_ATIVOS},
            fila_tamanho=len(fila),
            maior_espera_na_fila_minutos=max((i.espera_minutos for i in fila), default=0.0),
            vagas=_resumo(recursos.vagas),
            docas=_resumo(recursos.docas),
            equipamentos=_resumo(recursos.equipamentos),
            areas_interditadas=sum(1 for a in recursos.areas if a.interditada),
            ocorrencias_abertas=len(abertas),
            ocorrencias_abertas_por_tipo=dict(
                sorted(Counter(o.tipo.value for o in abertas).items())
            ),
        )


@dataclass(frozen=True)
class EsperaDaOperacao:
    """Uma linha do ranking de espera: UMA operação (a mesma placa pode se repetir)."""

    operacao_id: UUID
    placa: str
    transportadora: str
    chegada_em: datetime
    espera_minutos: float


@dataclass(frozen=True)
class UsoDoEquipamento:
    """Uso de um equipamento no período, já em minutos (uma casa decimal, como as demais médias)."""

    equipamento_id: UUID
    nome: str
    tempo_de_uso_minutos: float
    operacoes_atendidas: int


# Mesmo padrão de ``Settings.terminal_tz``; a API passa o valor configurado.
FUSO_PADRAO_DO_TERMINAL = "America/Sao_Paulo"


@dataclass(frozen=True)
class CaminhaoQueMaisEsperou:
    """Uma linha do ranking por caminhão: UMA placa (canônica), com as esperas somadas."""

    placa: str
    espera_total_minutos: float
    operacoes: int
    maior_espera_minutos: float


@dataclass(frozen=True)
class ChegadasPorHora:
    """Chegadas na hora do dia ``hora`` (0-23), no fuso do terminal, somadas em todo o período."""

    hora: int
    chegadas: int


@dataclass(frozen=True)
class CargaPorCaracteristica:
    """Operações do período cuja carga tem a característica (uma operação pode ter várias)."""

    caracteristica: CaracteristicaCarga
    operacoes: int


@dataclass(frozen=True)
class ProdutividadePorTipo:
    """Produtividade de um tipo de operação: operações por hora de tempo EFETIVAMENTE operado.

    ``operacoes`` e ``tempo_operado_minutos`` vêm da MESMA população (ver ``ObterRelatorio``).
    Sem arredondamento aqui: quem apresenta formata. Sem operações elegíveis: zero, zero e
    ``operacoes_por_hora=None`` (nunca divisão por zero nem taxa inventada).
    """

    tipo: TipoOperacao
    operacoes: int
    tempo_operado_minutos: float
    operacoes_por_hora: float | None


@dataclass(frozen=True)
class Relatorio:
    de: datetime
    ate: datetime
    finalizadas: int
    concluidas: int
    canceladas: int
    caminhoes_atendidos: int
    tempo_medio_operado_minutos: float | None
    espera_media_ate_inicio_minutos: float | None
    ocorrencias_por_tipo: dict[str, int]
    interrupcoes: int
    maiores_esperas: tuple[EsperaDaOperacao, ...] = ()
    uso_de_equipamentos: tuple[UsoDoEquipamento, ...] = ()
    cargas_por_caracteristica: tuple[CargaPorCaracteristica, ...] = ()
    chegadas_por_hora: tuple[ChegadasPorHora, ...] = ()
    horas_de_pico: tuple[int, ...] = ()
    fuso_horario: str = ""
    caminhoes_que_mais_esperaram: tuple[CaminhaoQueMaisEsperou, ...] = ()
    operacoes_sem_espera_medida: int = 0
    operacoes_sem_placa_valida: int = 0
    produtividade_por_tipo: tuple[ProdutividadePorTipo, ...] = ()


def placa_canonica(operacao: Operacao) -> str | None:
    """Placa do caminhão da operação na forma canônica, ou ``None`` se não houver uma utilizável.

    O cadastro já grava a placa normalizada (e o banco a exige única e canônica), então na prática
    sempre existe; se um dado inesperado vier vazio ou inválido, a operação simplesmente não gera
    contagem (nunca erro nem "caminhão" fantasma).
    """
    try:
        return normalizar_placa(operacao.caminhao.placa)
    except ErroDeValidacao:
        return None


def instante_do_cancelamento(operacao: Operacao) -> datetime | None:
    """O instante em que a operação foi cancelada, se o histórico o registra.

    O cancelamento leva a operação a ``AGUARDANDO_LIBERACAO``; o último evento para esse estado é o
    cancelamento (a liberação posterior vai a ``FINALIZADO`` e não conta). ``None`` quando não há
    esse evento: nunca se inventa o instante (nem se usa "agora" no lugar).
    """
    for evento in reversed(operacao.historico):
        if evento.estado_novo is EstadoCaminhao.AGUARDANDO_LIBERACAO:
            return evento.ocorrido_em
    return None


def espera_ate_o_primeiro_inicio(operacao: Operacao, agora: datetime) -> timedelta | None:
    """Quanto a operação esperou, da chegada ao PRIMEIRO início; ``None`` se não dá para medir.

    - já iniciou (concluída, em andamento ou cancelada depois): ``primeiro início - chegada``;
      interrupções e reinícios posteriores não somam nada;
    - cancelada antes de iniciar: ``cancelamento - chegada`` (``None`` sem o evento dele);
    - ainda sem iniciar e sem cancelar: ``agora - chegada`` (continua esperando);
    - liberada sem nunca ter iniciado nem ter sido cancelada: dado incoerente, ``None``.
    """
    if operacao.iniciada_em is not None:
        fim: datetime | None = operacao.iniciada_em
    elif operacao.cancelada:
        fim = instante_do_cancelamento(operacao)
    elif operacao.estado is not EstadoCaminhao.FINALIZADO:
        fim = agora
    else:
        fim = None
    return None if fim is None else max(timedelta(0), fim - operacao.chegada_em)


def _media(valores: list[float]) -> float | None:
    return round(sum(valores) / len(valores), 1) if valores else None


def liberada_em(operacao: Operacao) -> datetime | None:
    """O instante da liberação efetiva (o evento que levou a ``FINALIZADO``), se já ocorreu.

    ``finalizada_em`` da operação marca o fim da EXECUÇÃO (e só existe para quem executou); a
    liberação vale para todas, inclusive as canceladas, por isso o período do relatório usa esta.
    """
    return next(
        (
            e.ocorrido_em
            for e in reversed(operacao.historico)
            if e.estado_novo is EstadoCaminhao.FINALIZADO
        ),
        None,
    )


class ObterRelatorio:
    """Operações liberadas (``FINALIZADO``) cuja liberação está em ``[de, ate)``.

    Média do tempo operado: só as que de fato operaram. Espera até o início: chegada -> primeiro
    início, só das que iniciaram. Canceladas entram na contagem de finalizadas, mas não nas médias.

    ``caminhoes_atendidos`` conta placas distintas (forma canônica) com ao menos uma operação
    concluída normalmente liberada no período; canceladas, inclusive após o início, não contam e
    ``finalizadas`` continua sendo o total de operações liberadas. Parte das mesmas operações já
    carregadas para o relatório, sem consulta nem critério de período duplicados.

    ``maiores_esperas`` usa a MESMA população e a MESMA definição de espera da média (operações
    liberadas no período que chegaram a iniciar; ``iniciada_em - chegada_em``, só o primeiro
    início): as 10 maiores, UMA linha por operação. Uma operação que iniciou e foi cancelada depois
    (interrompida antes) tem início e entra; a cancelada que nunca iniciou não tem espera medida e
    fica de fora. Não inclui esperas posteriores a uma interrupção.

    ``ocorrencias_por_tipo`` também NÃO segue a liberação: conta as ocorrências CRIADAS em
    ``[de, ate)`` (``criada_em``), de qualquer operação (ativa, finalizada ou cancelada) e em
    qualquer estado da ocorrência (aberta ou resolvida), agregadas no banco. Uma ocorrência criada
    no período conta mesmo que a operação seja liberada depois (ou antes) dele.
    ``interrupcoes`` continua sendo das operações liberadas no período.

    ``uso_de_equipamentos`` NÃO segue a liberação: soma, por equipamento, o tempo de alocação que
    se sobrepõe ao período, tenha a operação sido liberada antes, durante ou depois dele (a
    alocação aberta conta até agora, sem passar de ``ate``). Os dois critérios diferem de propósito.

    ``cargas_por_caracteristica`` usa a MESMA população de ``finalizadas`` (todas as operações
    liberadas no período, concluídas ou canceladas, iniciadas ou não). Conta, por característica, as
    operações cuja carga a tem; como as características podem se combinar (só ``comum`` é
    exclusiva), uma operação pode entrar em mais de uma e a soma pode passar de ``finalizadas``,
    que é o total de operações e NÃO é a soma das categorias. As cinco características aparecem
    sempre, inclusive com zero; ordem: mais operações primeiro, empate pela ordem do enum.

    ``chegadas_por_hora`` mede DEMANDA: uma chegada por operação (``chegada_em`` em ``[de, ate)``),
    de qualquer operação e estado, agrupada pela hora do dia no fuso do terminal e somada entre os
    dias do período. Sempre as 24 horas (00 a 23, em ordem), com zero onde não houve chegada;
    início, término e liberação não influenciam. ``horas_de_pico`` traz TODAS as horas empatadas no
    maior valor (vazio quando não houve chegada). O fuso é aplicado uma única vez, no banco.

    ``caminhoes_que_mais_esperaram`` consolida por PLACA (canônica) a espera de TODAS as operações
    que CHEGARAM em ``[de, ate)``, em qualquer estado (``espera_ate_o_primeiro_inicio``). É distinto
    de ``maiores_esperas`` (uma linha por operação, só liberadas no período e que iniciaram), que
    segue como está. Ordem: maior espera total primeiro, empate pela placa; as 10 primeiras.
    Duas contagens, mutuamente exclusivas, dizem o que ficou de fora e por quê (nada é inventado):
    ``operacoes_sem_espera_medida`` são as que chegaram no período mas cuja ESPERA não pôde ser
    medida (cancelamento sem evento no histórico; dado incoerente); ``operacoes_sem_placa_valida``
    são as de espera mensurável cuja PLACA está ausente ou inválida, então não dá para atribuí-las a
    um caminhão.

    ``produtividade_por_tipo`` usa as operações liberadas em ``[de, ate)`` que NÃO foram canceladas
    (nem mesmo após iniciar), iniciaram e têm ``tempo_operado`` maior que zero. O número de
    operações (numerador) e a soma do tempo operado (denominador, já sem as paradas) saem da MESMA
    lista, por tipo: ``operações ÷ horas operadas``. Sempre dois itens (carga, descarga). É
    independente de ``tempo_medio_operado_minutos``, que mantém sua população própria.
    """

    LIMITE_DO_PERIODO = timedelta(days=366)
    LIMITE_DAS_MAIORES_ESPERAS = 10
    LIMITE_DOS_CAMINHOES_QUE_MAIS_ESPERARAM = 10

    def __init__(
        self,
        fabrica: FabricaDeUnidadeDeTrabalho,
        relogio: Relogio,
        fuso: str = FUSO_PADRAO_DO_TERMINAL,
    ) -> None:
        self._fabrica = fabrica
        self._relogio = relogio
        self._fuso = fuso

    def executar(self, de: datetime, ate: datetime) -> Relatorio:
        if de.tzinfo is None or ate.tzinfo is None:
            raise ErroDeValidacao("Informe o período com fuso horário.")
        if ate <= de:
            raise ErroDeValidacao("O fim do período deve ser depois do início.")
        if ate - de > self.LIMITE_DO_PERIODO:
            raise ErroDeValidacao("O período do relatório pode ter no máximo 366 dias.")
        agora = self._relogio.agora()
        with self._fabrica() as uow:
            todas = uow.operacoes.listar_por_estados([EstadoCaminhao.FINALIZADO])
            usos = uow.recursos.uso_de_equipamentos(de, ate, agora)
            ocorrencias = uow.operacoes.contar_ocorrencias_por_tipo(de, ate)
            chegadas = uow.operacoes.contar_chegadas_por_hora(de, ate, self._fuso)
            chegaram = uow.operacoes.listar_por_chegada(de, ate)
        no_periodo = [o for o in todas if (t := liberada_em(o)) is not None and de <= t < ate]
        concluidas = [o for o in no_periodo if not o.cancelada]
        operadas = [o for o in no_periodo if o.iniciada_em is not None]
        # Caminhões atendidos: placas DISTINTAS com ao menos uma operação concluída normalmente
        # (liberada no período, não cancelada). Reaproveita ``concluidas`` para ter UM só critério
        # de período; uma placa que também teve cancelamentos conta só por suas concluídas.
        atendidas = {p for o in concluidas if (p := placa_canonica(o)) is not None}
        por_caracteristica = Counter(c for o in no_periodo for c in o.carga.caracteristicas)
        por_hora = tuple(ChegadasPorHora(hora=h, chegadas=chegadas.get(h, 0)) for h in range(24))
        maior = max(c.chegadas for c in por_hora)
        caminhoes, sem_medida, sem_placa = self._caminhoes_que_mais_esperaram(chegaram, agora)
        return Relatorio(
            de=de,
            ate=ate,
            finalizadas=len(no_periodo),
            concluidas=len(concluidas),
            canceladas=len(no_periodo) - len(concluidas),
            caminhoes_atendidos=len(atendidas),
            tempo_medio_operado_minutos=_media(
                [o.tempo_operado.total_seconds() / 60 for o in operadas]
            ),
            espera_media_ate_inicio_minutos=_media(
                [(o.iniciada_em - o.chegada_em).total_seconds() / 60 for o in operadas]  # type: ignore[operator]
            ),
            ocorrencias_por_tipo={
                t.value: n for t, n in sorted(ocorrencias.items(), key=lambda x: x[0].value)
            },
            interrupcoes=sum(len(o.interrupcoes) for o in no_periodo),
            maiores_esperas=self._maiores_esperas(operadas),
            uso_de_equipamentos=tuple(
                UsoDoEquipamento(
                    equipamento_id=u.equipamento_id,
                    nome=u.nome,
                    tempo_de_uso_minutos=round(u.tempo_de_uso.total_seconds() / 60, 1),
                    operacoes_atendidas=u.operacoes_atendidas,
                )
                for u in usos
            ),
            cargas_por_caracteristica=tuple(
                CargaPorCaracteristica(caracteristica=c, operacoes=por_caracteristica[c])
                for c in sorted(CaracteristicaCarga, key=lambda c: -por_caracteristica[c])
            ),
            chegadas_por_hora=por_hora,
            horas_de_pico=tuple(c.hora for c in por_hora if maior > 0 and c.chegadas == maior),
            fuso_horario=self._fuso,
            caminhoes_que_mais_esperaram=caminhoes,
            operacoes_sem_espera_medida=sem_medida,
            operacoes_sem_placa_valida=sem_placa,
            produtividade_por_tipo=self._produtividade_por_tipo(no_periodo),
        )

    @staticmethod
    def _produtividade_por_tipo(no_periodo: list[Operacao]) -> tuple[ProdutividadePorTipo, ...]:
        elegiveis = [
            o
            for o in no_periodo
            if not o.cancelada and o.iniciada_em is not None and o.tempo_operado > timedelta(0)
        ]
        linhas = []
        for tipo in TipoOperacao:
            do_tipo = [o for o in elegiveis if o.tipo is tipo]
            total = sum((o.tempo_operado for o in do_tipo), timedelta(0))
            horas = total.total_seconds() / 3600
            linhas.append(
                ProdutividadePorTipo(
                    tipo=tipo,
                    operacoes=len(do_tipo),
                    tempo_operado_minutos=total.total_seconds() / 60,
                    operacoes_por_hora=len(do_tipo) / horas if do_tipo and horas > 0 else None,
                )
            )
        return tuple(linhas)

    @classmethod
    def _caminhoes_que_mais_esperaram(
        cls, operacoes: Collection[Operacao], agora: datetime
    ) -> tuple[tuple[CaminhaoQueMaisEsperou, ...], int, int]:
        por_placa: dict[str, list[timedelta]] = {}
        sem_medida = sem_placa = 0
        for o in operacoes:
            espera = espera_ate_o_primeiro_inicio(o, agora)
            if espera is None:
                sem_medida += 1  # a duração não é mensurável (a placa não importa)
                continue
            placa = placa_canonica(o)
            if placa is None:
                sem_placa += 1  # tem espera, mas não há a que caminhão atribuí-la
                continue
            por_placa.setdefault(placa, []).append(espera)
        # Maior espera total primeiro; empate pela placa (determinístico, sem favorecer ninguém).
        ordenadas = sorted(por_placa.items(), key=lambda par: (-sum(par[1], timedelta(0)), par[0]))
        return (
            tuple(
                CaminhaoQueMaisEsperou(
                    placa=placa,
                    espera_total_minutos=round(sum(e, timedelta(0)).total_seconds() / 60, 1),
                    operacoes=len(e),
                    maior_espera_minutos=round(max(e).total_seconds() / 60, 1),
                )
                for placa, e in ordenadas[: cls.LIMITE_DOS_CAMINHOES_QUE_MAIS_ESPERARAM]
            ),
            sem_medida,
            sem_placa,
        )

    @classmethod
    def _maiores_esperas(cls, operadas: list[Operacao]) -> tuple[EsperaDaOperacao, ...]:
        com_espera = [
            (o.iniciada_em - o.chegada_em, o) for o in operadas if o.iniciada_em is not None
        ]
        # Maior espera primeiro; empate: chegada mais antiga (e id, para ser determinístico).
        com_espera.sort(key=lambda par: (-par[0], par[1].chegada_em, str(par[1].id)))
        return tuple(
            EsperaDaOperacao(
                operacao_id=o.id,
                placa=o.caminhao.placa,
                transportadora=o.transportadora.nome,
                chegada_em=o.chegada_em,
                espera_minutos=round(espera.total_seconds() / 60, 1),
            )
            for espera, o in com_espera[: cls.LIMITE_DAS_MAIORES_ESPERAS]
        )


@dataclass(frozen=True)
class FinalizadasNoPeriodo:
    de: datetime
    ate: datetime
    finalizadas: int


class ObterFinalizadasNoPeriodo:
    """Quantas operações foram liberadas (``FINALIZADO``) com a liberação em ``[de, ate)``.

    É o MESMO número de ``Relatorio.finalizadas`` para o mesmo período (inclui as canceladas, que
    também são liberadas), mas por uma única contagem no banco: não carrega operações nem calcula
    os demais indicadores. Serve a quem só precisa desse total (o Terminal), sem pagar o relatório.

    O período é validado como no relatório (fuso obrigatório, fim depois do início e no máximo
    ``ObterRelatorio.LIMITE_DO_PERIODO``), com as mesmas mensagens.
    """

    def __init__(self, fabrica: FabricaDeUnidadeDeTrabalho) -> None:
        self._fabrica = fabrica

    def executar(self, de: datetime, ate: datetime) -> FinalizadasNoPeriodo:
        if de.tzinfo is None or ate.tzinfo is None:
            raise ErroDeValidacao("Informe o período com fuso horário.")
        if ate <= de:
            raise ErroDeValidacao("O fim do período deve ser depois do início.")
        if ate - de > ObterRelatorio.LIMITE_DO_PERIODO:
            raise ErroDeValidacao("O período do relatório pode ter no máximo 366 dias.")
        with self._fabrica() as uow:
            total = uow.operacoes.contar_liberadas(de, ate)
        return FinalizadasNoPeriodo(de=de, ate=ate, finalizadas=total)


__all__ = [
    "ESTADOS_ATIVOS",
    "CaminhaoQueMaisEsperou",
    "CargaPorCaracteristica",
    "ChegadasPorHora",
    "EsperaDaOperacao",
    "FinalizadasNoPeriodo",
    "ListarOcorrencias",
    "ListarOperacoes",
    "ListarOperacoesAnteriores",
    "ListarRecursos",
    "ObterFila",
    "ObterFinalizadasNoPeriodo",
    "ObterPainel",
    "ObterRelatorio",
    "Painel",
    "Relatorio",
    "ResumoDeRecursos",
    "UsoDoEquipamento",
]
