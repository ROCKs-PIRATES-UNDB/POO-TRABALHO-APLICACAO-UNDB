"""Contratos dos repositórios (padrão Repository). Só tipos do domínio: nada de SQLAlchemy.

Decisões (B4):

- **Agregados, não tabelas.** ``Operacao`` leva consigo histórico, inspeções, ocorrências e
  interrupções (o domínio só os acrescenta ou fecha), e ``Recursos`` leva áreas, vagas, docas,
  equipamentos e quem os ocupa. Por isso não há repositório separado para cada uma dessas
  tabelas: criar um seria expor um acesso que contorna as regras do domínio.
- **Cada entidade é lida e salva pelo repositório que a leu.** O repositório lembra o que leu para
  descobrir, no ``salvar``, o que mudou (novos eventos, alocações abertas ou fechadas, versão).
  Salvar algo que ele não conhece é erro de uso.
- **Dentro da mesma unidade de trabalho, ler duas vezes devolve o mesmo objeto.**
- **Bloqueio (``bloquear=True``)** serializa quem decide com base no que leu. Deve ser pedido na
  *primeira* leitura da entidade. Ordem global: operação primeiro, recursos depois.
- Nenhum método confirma a transação: quem confirma é a unidade de trabalho.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID

from app.application.autenticacao import Credencial
from app.domain.cadastro import Caminhao, Funcionario, Motorista, Transportadora
from app.domain.fila import PoliticaFila
from app.domain.operacao import Operacao
from app.domain.recursos import Recursos
from app.domain.registros import Ocorrencia
from app.domain.tipos import (
    EstadoCaminhao,
    EstadoOcorrencia,
    SeveridadeOcorrencia,
    TipoOcorrencia,
    TipoOperacao,
)


class RepositorioDeTransportadoras(Protocol):
    def obter(self, id_: UUID) -> Transportadora:
        """Levanta ``NaoEncontrado`` se não existir."""
        ...

    def buscar_por_nome(self, nome: str) -> Transportadora | None:
        """Pela chave de identidade (``chave_da_transportadora``): ignora maiúsculas e espaços
        repetidos (D3-T). Reaproveitar ou criar é decisão do caso de uso."""
        ...

    def adicionar(self, transportadora: Transportadora) -> None:
        """Levanta ``TransportadoraJaCadastrada`` se o nome (normalizado) já existir."""
        ...


class RepositorioDeMotoristas(Protocol):
    def obter(self, id_: UUID) -> Motorista:
        """Levanta ``NaoEncontrado`` se não existir."""
        ...

    def buscar_por_documento(self, documento: str) -> Motorista | None:
        """Pelo documento normalizado (D4-M). O nome nunca identifica o motorista."""
        ...

    def adicionar(self, motorista: Motorista) -> None:
        """Levanta ``MotoristaJaCadastrado`` se o documento já existir."""
        ...


class RepositorioDeCaminhoes(Protocol):
    def obter(self, id_: UUID) -> Caminhao:
        """Levanta ``NaoEncontrado`` se não existir."""
        ...

    def buscar_por_placa(self, placa: str) -> Caminhao | None:
        """Busca pela placa já normalizada (D7.2). Decidir "reaproveitar ou criar" é do caso de
        uso; aqui só se consulta."""
        ...

    def adicionar(self, caminhao: Caminhao) -> None:
        """Levanta ``PlacaJaCadastrada`` se a placa já existir."""
        ...


class RepositorioDeFuncionarios(Protocol):
    def obter(self, id_: UUID) -> Funcionario:
        """Levanta ``NaoEncontrado`` se não existir."""
        ...

    def adicionar(self, funcionario: Funcionario) -> None: ...

    def listar(self) -> list[Funcionario]:
        """Todos, por nome e, em empate, por id."""
        ...

    def salvar(self, funcionario: Funcionario) -> None:
        """Grava nome, função, habilitações e ``ativo`` de um funcionário já gravado."""
        ...

    def contar_administradores_ativos(self, *, bloquear: bool = False) -> int: ...


class RepositorioDeCredenciais(Protocol):
    def obter_por_login(self, login: str, *, bloquear: bool = False) -> Credencial | None:
        """``login`` já normalizado. Com ``bloquear=True`` a linha fica travada até o fim da
        transação (serializa a contagem de tentativas erradas)."""
        ...

    def obter_do_funcionario(
        self, funcionario_id: UUID, *, bloquear: bool = False
    ) -> Credencial | None: ...

    def adicionar(self, credencial: Credencial) -> None:
        """Levanta ``LoginJaCadastrado`` se o login já existir."""
        ...

    def salvar(self, credencial: Credencial) -> None:
        """Grava hash, momento da troca, falhas e bloqueio de uma credencial já gravada."""
        ...

    def existe_administrador_ativo_com_acesso(self) -> bool:
        """Há um administrador ativo que consegue entrar? (guarda do bootstrap)."""
        ...


@dataclass(frozen=True)
class UsoDeEquipamento:
    """Uso de UM equipamento dentro de um período (agregado das alocações; só leitura).

    ``tempo_de_uso`` soma a parte de cada alocação que cai no período; ``operacoes_atendidas``
    conta operações distintas (uma operação interrompida e retomada vale uma só).
    """

    equipamento_id: UUID
    nome: str
    tempo_de_uso: timedelta
    operacoes_atendidas: int


class RepositorioDeRecursos(Protocol):
    def carregar(self, *, bloquear: bool = False) -> Recursos:
        """Todos os recursos do terminal, com a ocupação reconstruída das alocações abertas.

        ``OCUPADO`` e ``operacao_id`` vêm de alocação aberta; ``EM_MANUTENCAO`` da própria linha
        do recurso; o resto é ``LIVRE`` (vaga e doca) ou ``DISPONIVEL`` (equipamento). Com
        ``bloquear=True``, as linhas ficam travadas até o fim da transação, em ordem fixa.
        """
        ...

    def salvar(self, recursos: Recursos, instante: datetime) -> None:
        """Grava o que mudou desde a leitura: recursos novos, alocações abertas e encerradas
        (com ``instante``), manutenção e interdição. Nada é apagado."""
        ...

    def uso_de_equipamentos(
        self, de: datetime, ate: datetime, agora: datetime
    ) -> list[UsoDeEquipamento]:
        """Uso de TODOS os equipamentos (inclusive os sem uso) no período ``[de, ate)``.

        Cada alocação conta pela interseção com o período; a que ainda está aberta vai até
        ``agora`` (e nunca além de ``ate``). Alocação cujo início e fim coincidem conta como uma
        operação atendida, com tempo zero, se esse instante cai no período. Ordem: mais tempo de
        uso primeiro (empate por nome e id). Só leitura: não rastreia nem trava nada."""
        ...


@dataclass(frozen=True)
class FiltroDeOcorrencias:
    """Critérios da consulta global de ocorrências (E6.2). Todos opcionais e combinados com E."""

    estado: EstadoOcorrencia | None = None
    tipo: TipoOcorrencia | None = None
    severidade: SeveridadeOcorrencia | None = None
    operacao_id: UUID | None = None
    placa: str | None = None  # já normalizada (``normalizar_placa``); igualdade exata


@dataclass(frozen=True)
class OcorrenciaComOperacao:
    """Uma ocorrência com o que a identifica fora da operação: leitura, nunca para gravar.

    Só carrega dados que já existem no banco (nada é preenchido por inferência).
    """

    ocorrencia: Ocorrencia
    operacao_id: UUID
    placa: str
    transportadora: str
    tipo_operacao: TipoOperacao
    estado_operacao: EstadoCaminhao
    operacao_cancelada: bool


@dataclass(frozen=True)
class PaginaDeOcorrencias:
    """``itens`` é a página pedida; as contagens valem para o conjunto inteiro.

    ``total`` respeita todos os filtros; ``abertas`` e ``resolvidas`` respeitam todos menos o
    ``estado`` (servem de contadores das abas), então ``abertas + resolvidas`` é o total do
    conjunto sem o filtro de estado.
    """

    itens: list[OcorrenciaComOperacao]
    total: int
    abertas: int
    resolvidas: int


@dataclass(frozen=True)
class OperacaoAnterior:
    """Uma operação já liberada (``FINALIZADO``) de uma placa, só com o que a lista precisa.

    ``liberada_em`` é o instante do evento que levou a ``FINALIZADO`` (o mesmo critério do
    relatório). ``iniciada_em`` é o PRIMEIRO início: ``None`` se a operação nunca iniciou
    (cancelada antes de começar).
    """

    operacao_id: UUID
    placa: str
    transportadora: str
    tipo: TipoOperacao
    chegada_em: datetime
    iniciada_em: datetime | None
    liberada_em: datetime | None
    cancelada: bool
    motivo_cancelamento: str | None


@dataclass(frozen=True)
class PaginaDeOperacoesAnteriores:
    """``itens`` é a página pedida; ``total`` vale para todas as operações anteriores da placa."""

    itens: list[OperacaoAnterior]
    total: int


@dataclass(frozen=True)
class TransportadoraDoMotorista:
    """Uma transportadora do histórico de um motorista: quantas operações VÁLIDAS (não canceladas)
    ele já teve com ela. Só o que a sugestão do registro de chegada precisa."""

    id: UUID
    nome: str
    ocorrencias: int


class RepositorioDeOperacoes(Protocol):
    def obter(self, id_: UUID, *, bloquear: bool = False) -> Operacao:
        """Levanta ``NaoEncontrado`` se não existir."""
        ...

    def buscar_ativa_do_caminhao(self, caminhao_id: UUID) -> Operacao | None:
        """A operação em qualquer estado diferente de ``FINALIZADO`` (D7.3), se houver."""
        ...

    def listar_por_estados(self, estados: Collection[EstadoCaminhao]) -> list[Operacao]:
        """Por chegada mais antiga e, em empate, por id."""
        ...

    def listar_por_chegada(self, de: datetime, ate: datetime) -> list[Operacao]:
        """Operações que chegaram em ``[de, ate)`` (``chegada_em``), em QUALQUER estado.

        Por chegada mais antiga e, em empate, por id; cada agregado vem com seu histórico, em
        poucas consultas (sem N+1)."""
        ...

    def listar_ocorrencias(
        self, filtro: FiltroDeOcorrencias, *, limite: int, deslocamento: int = 0
    ) -> PaginaDeOcorrencias:
        """Ocorrências de TODAS as operações, qualquer que seja o estado delas (inclusive
        ``FINALIZADO``). Abertas primeiro; dentro de cada grupo, as mais recentes primeiro
        (empate por id). Só leitura: não rastreia nem trava nada."""
        ...

    def contar_liberadas(self, de: datetime, ate: datetime) -> int:
        """Operações ``FINALIZADO`` (concluídas ou canceladas) cuja liberação, o último evento do
        histórico que levou a ``FINALIZADO`` (a mesma de ``liberada_em()``), está em ``[de, ate)``:
        limite inicial inclusivo, final exclusivo. Só o número, em uma agregação no banco; sem
        carregar agregados. Só leitura: não rastreia nem trava nada."""
        ...

    def contar_ocorrencias_por_tipo(self, de: datetime, ate: datetime) -> dict[TipoOcorrencia, int]:
        """Ocorrências CRIADAS em ``[de, ate)`` (``criada_em``), por tipo, de TODAS as operações,
        qualquer que seja o estado delas (ativas, finalizadas ou canceladas) e da própria
        ocorrência (abertas ou resolvidas). Só os tipos com ocorrência aparecem. Agregação no
        banco; só leitura: não rastreia nem trava nada."""
        ...

    def contar_chegadas_por_hora(self, de: datetime, ate: datetime, fuso: str) -> dict[int, int]:
        """Chegadas (``chegada_em`` em ``[de, ate)``) por hora do dia (0-23) no fuso IANA ``fuso``.

        Conta uma por operação, de TODAS as operações (qualquer estado, inclusive canceladas), e só
        pela chegada: início, término e liberação não entram. A conversão para o fuso acontece UMA
        vez, no banco (``chegada_em`` é ``timestamptz``); só as horas com chegada aparecem. Só
        leitura: não rastreia nem trava nada."""
        ...

    def listar_anteriores_da_placa(
        self, placa: str, *, limite: int, deslocamento: int = 0
    ) -> PaginaDeOperacoesAnteriores:
        """Operações ``FINALIZADO`` (concluídas ou canceladas) da placa, igualdade EXATA (``placa``
        já normalizada). Mais recentemente liberadas primeiro (empate por id). Filtra, ordena e
        pagina no banco, sem carregar o agregado. Só leitura: não rastreia nem trava nada."""
        ...

    def listar_transportadoras_do_motorista(
        self, motorista_id: UUID, *, limite: int
    ) -> list[TransportadoraDoMotorista]:
        """As transportadoras das operações NÃO canceladas do motorista (pelo ``id``, nunca pelo
        nome), da mais frequente para a menos; empate: operação mais recente primeiro; depois nome
        e id, para a ordem não oscilar. Agrega e limita no banco, em uma consulta. Só leitura.
        Motorista sem histórico (ou inexistente) devolve lista vazia."""
        ...

    def listar_descricoes_de_carga(self, *, limite: int, comprimento_maximo: int) -> list[str]:
        """Descrições de carga já usadas em operações NÃO canceladas, de até ``comprimento_maximo``
        caracteres, da mais frequente para a menos. Descrições equivalentes (sem diferenciar caixa
        nem espaços nas pontas ou repetidos; acentos NÃO são unificados) contam como uma só e saem
        com a variante ORIGINAL mais recente. Empate: uso mais recente primeiro; depois o texto
        normalizado, para a ordem não oscilar. Agrega e limita no banco, em uma consulta, sem
        receber texto do usuário. Só leitura. Sem histórico devolve lista vazia."""
        ...

    def adicionar(self, operacao: Operacao) -> None:
        """Grava uma operação nova com tudo o que ela já tem (histórico incluído)."""
        ...

    def salvar(self, operacao: Operacao) -> None:
        """Grava o que mudou desde a leitura. Levanta ``ConflitoDeVersao`` se outra transação
        alterou a operação depois da leitura."""
        ...


class RepositorioDePoliticaFila(Protocol):
    def vigente(self) -> PoliticaFila | None:
        """A última versão gravada, ou ``None`` se nunca houve (o domínio usa o padrão)."""
        ...

    def definir(
        self, politica: PoliticaFila, definida_em: datetime, definida_por: UUID | None = None
    ) -> None:
        """Acrescenta uma nova versão. As anteriores permanecem."""
        ...
