"""Triagem: chegada, documentação e inspeção. Não usa recursos do pátio.

Estas três ações acontecem antes de o caminhão entrar no pátio (``AGUARDANDO_DOCUMENTACAO``,
``AGUARDANDO_INSPECAO`` e ``AGUARDANDO_ENTRADA``): a operação ainda não ocupa vaga, doca nem
equipamento. Por isso ``ServicoDeTriagem`` não recebe nem importa ``Recursos``: quem faz a
triagem não precisa carregar o terminal inteiro (e, no banco, não precisa travá-lo).

Fica separado de ``ServicoDominioTerminal`` (que coordena operação e recursos) por um motivo só:
a dependência. Cada método continua apenas delegando à ``Operacao``/``FabricaOperacao``, que
guardam as regras; o serviço converte o ``Funcionario`` em responsável e é o ponto onde a
permissão de chegada e de inspeção entrará quando a D4 for decidida (hoje essas ações são livres).
"""

from __future__ import annotations

from app.domain.cadastro import Caminhao, Carga, Funcionario, Motorista, Transportadora
from app.domain.contexto import Contexto
from app.domain.operacao import FabricaOperacao, Operacao
from app.domain.registros import Inspecao, Ocorrencia
from app.domain.tipos import TipoOperacao


class ServicoDeTriagem:
    def criar_operacao(
        self,
        caminhao: Caminhao,
        motorista: Motorista,
        carga: Carga,
        tipo: TipoOperacao,
        responsavel: Funcionario,
        ctx: Contexto,
        *,
        documentacao_regular: bool,
        exige_inspecao: bool = False,
        transportadora: Transportadora | None = None,
    ) -> Operacao:
        return FabricaOperacao.criar(
            ctx,
            caminhao,
            motorista,
            carga,
            tipo,
            documentacao_regular=documentacao_regular,
            exige_inspecao=exige_inspecao,
            responsavel_id=responsavel.id,
            transportadora=transportadora,
        )

    def validar_documentacao(
        self,
        operacao: Operacao,
        regular: bool,
        responsavel: Funcionario,
        ctx: Contexto,
        observacao: str | None = None,
    ) -> Ocorrencia | None:
        return operacao.validar_documentacao(regular, ctx, responsavel.id, observacao)

    def registrar_inspecao(
        self,
        operacao: Operacao,
        resultado: str,
        aprovada: bool,
        responsavel: Funcionario,
        ctx: Contexto,
    ) -> Inspecao:
        return operacao.registrar_inspecao(resultado, aprovada, ctx, responsavel.id)
