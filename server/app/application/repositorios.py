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
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.application.autenticacao import Credencial
from app.domain.cadastro import Caminhao, Funcionario, Motorista, Transportadora
from app.domain.fila import PoliticaFila
from app.domain.operacao import Operacao
from app.domain.recursos import Recursos
from app.domain.tipos import EstadoCaminhao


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
