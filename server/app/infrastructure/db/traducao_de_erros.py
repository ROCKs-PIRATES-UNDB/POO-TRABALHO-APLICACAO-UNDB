"""Traduz as recusas do PostgreSQL em erros que a aplicação entende (ver ``application.erros``).

Princípios:

1. **Pelo nome da restrição** (``diag.constraint_name``), nunca pelo texto da mensagem: o nome é
   estável (convenção da B3) e os gatilhos também o informam (``CONSTRAINT = TG_NAME``).
2. **Só o que é conhecido é traduzido.** Restrições com regra de negócio têm erro próprio. Para as
   demais, a classe do erro (SQLSTATE) diz o que aconteceu: chave estrangeira, CHECK ou chave
   primária duplicada. Violação de NOT NULL, unicidade desconhecida, conexão caída e qualquer
   outra coisa **não são traduzidas aqui**: sobem como vieram, porque indicam defeito e não regra.
   A conexão caída (``banco_indisponivel``) é tratada num único ponto, o tratador da API, que a
   responde com 503.
3. **A mensagem é do usuário.** Nenhuma contém SQL, nome de tabela, coluna, índice ou restrição.
   O nome da restrição fica em ``erro.restricao`` (para log) e a exceção original em ``__cause__``.
4. **Concorrência** (``40001`` falha de serialização, ``40P01`` deadlock, ``55P03`` tempo de espera
   por trava esgotado) vira ``ConflitoDeConcorrencia``; ``StaleDataError`` (versão da operação)
   vira ``ConflitoDeVersao``.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm.exc import StaleDataError

from app.application.erros import (
    CodigoDeRecursoJaCadastrado,
    ConflitoDeConcorrencia,
    ConflitoDeVersao,
    ErroDePersistencia,
    HistoricoImutavel,
    InterrupcaoJaAberta,
    LoginJaCadastrado,
    MotoristaJaCadastrado,
    OcorrenciaAbertaDuplicada,
    OperacaoAtivaJaExiste,
    OperacaoJaPossuiRecurso,
    PlacaJaCadastrada,
    RecursoEmManutencao,
    RecursoJaAlocado,
    RecursoOcupado,
    ReferenciaInexistente,
    RegistroDuplicado,
    TransportadoraJaCadastrada,
    ViolacaoDeIntegridade,
)

# SQLSTATE
_UNICIDADE = "23505"
_CHAVE_ESTRANGEIRA = "23503"
_CHECK = "23514"
_SERIALIZACAO = "40001"
_DEADLOCK = "40P01"
_TRAVA_INDISPONIVEL = "55P03"
_CONCORRENCIA = {_SERIALIZACAO, _DEADLOCK, _TRAVA_INDISPONIVEL}
# Servidor que não atende: desligando (57P01 e 57P02), ainda subindo (57P03) ou sem conexões livres
# (53300). A classe "08" (exceção de conexão) é tratada à parte, por prefixo.
_SERVIDOR_NAO_ATENDE = {"57P01", "57P02", "57P03", "53300"}

# Restrições com regra de negócio: nome -> (erro, mensagem para o usuário).
ESPECIFICAS: dict[str, tuple[type[ErroDePersistencia], str]] = {
    # unicidade (índices únicos da B3)
    "uq_caminhao_placa": (PlacaJaCadastrada, "Já existe um caminhão cadastrado com esta placa."),
    "uq_transportadora_nome_normalizado": (
        TransportadoraJaCadastrada,
        "Já existe uma transportadora cadastrada com este nome.",
    ),
    "uq_motorista_documento": (
        MotoristaJaCadastrado,
        "Já existe um motorista cadastrado com este documento.",
    ),
    "uq_vaga_codigo_normalizado": (
        CodigoDeRecursoJaCadastrado,
        "Já existe uma vaga com este código.",
    ),
    "uq_doca_codigo_normalizado": (
        CodigoDeRecursoJaCadastrado,
        "Já existe uma doca com este código.",
    ),
    "uq_credencial_login": (LoginJaCadastrado, "Este login já está em uso."),
    "uq_ocorrencia_documentacao_aberta": (
        OcorrenciaAbertaDuplicada,
        "Já existe uma ocorrência de documentação irregular aberta para esta operação.",
    ),
    "uq_operacao_ativa_por_caminhao": (
        OperacaoAtivaJaExiste,
        "Este caminhão já tem uma operação em andamento.",
    ),
    "uq_interrupcao_aberta_por_operacao": (
        InterrupcaoJaAberta,
        "Esta operação já está interrompida.",
    ),
    "uq_alocacao_vaga_aberta": (RecursoJaAlocado, "A vaga já está ocupada por uma operação."),
    "uq_alocacao_doca_aberta": (RecursoJaAlocado, "A doca já está ocupada por uma operação."),
    "uq_alocacao_equipamento_aberto": (
        RecursoJaAlocado,
        "O equipamento já está em uso por uma operação.",
    ),
    "uq_alocacao_operacao_vaga_aberta": (
        OperacaoJaPossuiRecurso,
        "A operação já ocupa uma vaga.",
    ),
    "uq_alocacao_operacao_doca_aberta": (
        OperacaoJaPossuiRecurso,
        "A operação já ocupa uma doca.",
    ),
    "uq_alocacao_operacao_equipamento_aberto": (
        OperacaoJaPossuiRecurso,
        "A operação já usa um equipamento.",
    ),
    # gatilhos
    "trg_alocacao_recurso_em_servico": (
        RecursoEmManutencao,
        "O recurso está em manutenção ou desativado e não pode ser alocado.",
    ),
    "trg_vaga_manutencao": (
        RecursoOcupado,
        "A vaga está ocupada e não pode entrar em manutenção.",
    ),
    "trg_doca_manutencao": (
        RecursoOcupado,
        "A doca está ocupada e não pode entrar em manutenção.",
    ),
    "trg_equipamento_manutencao": (
        RecursoOcupado,
        "O equipamento está em uso e não pode entrar em manutenção.",
    ),
    "trg_vaga_desativar": (
        RecursoOcupado,
        "A vaga está ocupada ou em manutenção e não pode ser desativada.",
    ),
    "trg_doca_desativar": (
        RecursoOcupado,
        "A doca está ocupada ou em manutenção e não pode ser desativada.",
    ),
    "trg_equipamento_desativar": (
        RecursoOcupado,
        "O equipamento está em uso ou em manutenção e não pode ser desativado.",
    ),
    "trg_historico_evento_imutavel": (
        HistoricoImutavel,
        "O histórico da operação não pode ser alterado nem apagado.",
    ),
    "trg_inspecao_imutavel": (
        HistoricoImutavel,
        "Uma inspeção registrada não pode ser alterada nem apagada.",
    ),
    "trg_politica_fila_imutavel": (
        HistoricoImutavel,
        "Uma versão da política de fila não pode ser alterada nem apagada.",
    ),
    "trg_politica_fila_peso_imutavel": (
        HistoricoImutavel,
        "Uma versão da política de fila não pode ser alterada nem apagada.",
    ),
    "trg_alocacao_historico": (
        HistoricoImutavel,
        "O histórico de alocações só pode ser encerrado, uma vez, nunca alterado ou apagado.",
    ),
    "trg_interrupcao_historico": (
        HistoricoImutavel,
        "O histórico de interrupções só pode ser encerrado, uma vez, nunca alterado ou apagado.",
    ),
}

# Rótulo, para a mensagem, de cada tabela que uma chave estrangeira pode apontar.
_ROTULOS = {
    "transportadora": "transportadora",
    "motorista": "motorista",
    "caminhao": "caminhão",
    "funcionario": "funcionário",
    "area": "área",
    "vaga": "vaga",
    "doca": "doca",
    "equipamento": "equipamento",
    "operacao": "operação",
    "ocorrencia": "ocorrência",
    "politica_fila": "política de fila",
}


def _rotulo_da_chave_estrangeira(nome: str) -> str | None:
    """``fk_<tabela>_<colunas>_<tabela referenciada>``: o rótulo vem do sufixo."""
    for tabela in sorted(_ROTULOS, key=len, reverse=True):
        if nome.endswith("_" + tabela):
            return _ROTULOS[tabela]
    return None


def _sqlstate(erro: DBAPIError) -> str | None:
    return getattr(erro.orig, "sqlstate", None)


def nome_da_restricao(erro: DBAPIError) -> str | None:
    diag = getattr(erro.orig, "diag", None)
    return getattr(diag, "constraint_name", None)


def banco_indisponivel(erro: DBAPIError) -> bool:
    """O erro significa que o banco não pôde ser alcançado ou não está atendendo agora.

    Verdadeiro só para falha de conexão (sem SQLSTATE: recusada, sem rota, tempo esgotado, caída no
    meio), conexão invalidada pelo driver, classe ``08`` e servidor desligando/subindo/lotado.
    Qualquer erro de SQL, de dados ou de concorrência tem SQLSTATE próprio e continua sendo
    defeito ou regra: nunca é tratado como indisponibilidade.
    """
    if erro.connection_invalidated:
        return True
    estado = _sqlstate(erro)
    if estado is None:
        return isinstance(erro, OperationalError)
    return estado.startswith("08") or estado in _SERVIDOR_NAO_ATENDE


def traduzir(erro: DBAPIError) -> ErroDePersistencia | None:
    """O erro de persistência correspondente, ou ``None`` se não for um caso conhecido."""
    estado = _sqlstate(erro)
    nome = nome_da_restricao(erro)

    if estado in _CONCORRENCIA:
        return ConflitoDeConcorrencia(
            "Outra operação estava usando estes dados ao mesmo tempo. Tente novamente.",
            restricao=nome,
        )
    if nome is None:
        return None
    if nome in ESPECIFICAS:
        classe, mensagem = ESPECIFICAS[nome]
        return classe(mensagem, restricao=nome)
    if estado == _CHAVE_ESTRANGEIRA and nome.startswith("fk_"):
        rotulo = _rotulo_da_chave_estrangeira(nome)
        mensagem = (
            f"O registro de {rotulo} informado não existe."
            if rotulo
            else "Um dos registros informados não existe."
        )
        return ReferenciaInexistente(mensagem, restricao=nome)
    if estado == _CHECK and nome.startswith("ck_"):
        return ViolacaoDeIntegridade(
            "Os dados informados violam uma regra de integridade.", restricao=nome
        )
    if estado == _UNICIDADE and nome.startswith("pk_"):
        return RegistroDuplicado("Este registro já existe.", restricao=nome)
    return None


@contextmanager
def traduzindo_erros() -> Iterator[None]:
    """Converte, dentro do bloco, as recusas conhecidas do banco; o resto passa intacto."""
    try:
        yield
    except StaleDataError as erro:
        raise ConflitoDeVersao(
            "A operação foi alterada por outra pessoa depois de ser lida. Recarregue e tente "
            "novamente."
        ) from erro
    except DBAPIError as erro:
        traduzido = traduzir(erro)
        if traduzido is None:
            raise
        raise traduzido from erro
