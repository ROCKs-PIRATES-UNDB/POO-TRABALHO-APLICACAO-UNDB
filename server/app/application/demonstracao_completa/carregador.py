"""``CarregarDemonstracaoCompleta``: o caso de uso do comando ``carregar-demonstracao-completa``.

Ordem (nada é gravado antes do passo 4):

1. confirmações explícitas (ambiente de demonstração; produção dedicada) e senha válida;
2. o plano (todos os passos, com instantes relativos a "agora");
3. o diagnóstico do banco (``InspetorDoBanco``): recusa, "já carregada" ou segue;
4. recursos adicionais, funcionários e os passos do plano, em ordem de instante, pelos casos de
   uso reais com um relógio simulado;
5. autoverificação: o diagnóstico precisa dar "completo" e o retrato final do terminal precisa ser
   o documentado. Qualquer divergência levanta erro e QUEM CHAMA desfaz a transação inteira
   (``infrastructure.db.transacao_unica``): a carga é tudo ou nada.

Este caso de uso não confirma a transação: quem o chama é que a confirma ou desfaz. Nunca grava a
senha em log, mensagem ou exceção.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from app.application.acesso import (
    ComandoAtualizarFuncionario,
    ComandoCriarFuncionario,
    GerenciarFuncionarios,
)
from app.application.autenticacao import ServicoDeSenha, validar_senha_nova
from app.application.casos_de_uso.consultas import FUSO_PADRAO_DO_TERMINAL
from app.application.demonstracao import (
    CarregarRecursosDeDemonstracao,
    categoria_pelo_nome,
    chaves_de_recursos,
)
from app.application.demonstracao_completa import catalogo as cat
from app.application.demonstracao_completa.linha_do_tempo import ErroDaDemonstracao, LinhaDoTempo
from app.application.demonstracao_completa.maquina import Maquina
from app.application.demonstracao_completa.plano import PlanoDaDemonstracao, construir_plano
from app.application.demonstracao_completa.verificacao import Diagnostico, InspetorDoBanco
from app.application.invariantes import confirmar_se_consistente
from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho
from app.core.tempo import Relogio
from app.domain.cadastro import Funcionario
from app.domain.contexto import Contexto
from app.domain.erros import ErroDeValidacao
from app.domain.recursos import Area, Doca, Equipamento, Vaga
from app.domain.tipos import EstadoCaminhao, EstadoRecurso, FuncaoFuncionario, TipoRecurso


class DemonstracaoRecusada(ErroDaDemonstracao):
    """O banco não está num estado em que a carga possa (ou deva) rodar. Nada foi gravado."""

    def __init__(self, motivo: str, diagnostico: Diagnostico | None = None) -> None:
        super().__init__(motivo)
        self.diagnostico = diagnostico


@dataclass(frozen=True)
class ResultadoDaDemonstracaoCompleta:
    ja_carregada: bool
    funcionarios: int
    areas: int
    vagas: int
    docas: int
    equipamentos: int
    transportadoras: int
    motoristas: int
    caminhoes: int
    operacoes_ativas: int
    operacoes_historicas: int
    ocorrencias: int
    ocorrencias_abertas: int
    interrupcoes: int


def _chave(texto: str) -> str:
    return " ".join(texto.split()).upper()


class CarregarRecursosAdicionais:
    """As áreas, vagas, docas e equipamentos que a demonstração completa acrescenta aos da B9.

    Mesmo contrato de ``CarregarRecursosDeDemonstracao``: identificados por nome ou código, só o
    que falta é criado, nada existente é alterado (a verificação já recusou atributos diferentes).
    """

    def __init__(self, fabrica: FabricaDeUnidadeDeTrabalho, relogio: Relogio) -> None:
        self._fabrica = fabrica
        self._relogio = relogio

    def executar(self) -> None:
        ctx = Contexto(instante=self._relogio.agora())
        with self._fabrica() as uow:
            recursos = uow.recursos.carregar(bloquear=True)
            areas = {_chave(a.nome): a for a in recursos.areas}
            for nome, refrigerada, perigosa in cat.AREAS_ADICIONAIS:
                if _chave(nome) not in areas:
                    nova = Area(ctx.novo_id(), nome, refrigerada, perigosa)
                    recursos.areas.append(nova)
                    areas[_chave(nome)] = nova
            vagas = chaves_de_recursos(
                (v.codigo for v in recursos.vagas), recursos, TipoRecurso.VAGA
            )
            for codigo, nome_da_area in cat.VAGAS_ADICIONAIS:
                if _chave(codigo) not in vagas:
                    recursos.vagas.append(Vaga(ctx.novo_id(), codigo, areas[_chave(nome_da_area)]))
            docas = chaves_de_recursos(
                (d.codigo for d in recursos.docas), recursos, TipoRecurso.DOCA
            )
            for codigo, nome_da_area, tipo in cat.DOCAS_ADICIONAIS:
                if _chave(codigo) not in docas:
                    recursos.docas.append(
                        Doca(ctx.novo_id(), codigo, areas[_chave(nome_da_area)], tipo=tipo)
                    )
            equipamentos = chaves_de_recursos(
                (e.nome for e in recursos.equipamentos), recursos, TipoRecurso.EQUIPAMENTO
            )
            for nome, tipos, fragil in cat.EQUIPAMENTOS_ADICIONAIS:
                if _chave(nome) not in equipamentos:
                    recursos.equipamentos.append(
                        Equipamento(
                            ctx.novo_id(),
                            nome,
                            tipos_compativeis=tipos,
                            aceita_carga_fragil=fragil,
                            categoria=categoria_pelo_nome(nome),
                        )
                    )
            uow.recursos.salvar(recursos, ctx.instante)
            confirmar_se_consistente(uow, [], recursos)


class CarregarDemonstracaoCompleta:
    def __init__(
        self,
        fabrica: FabricaDeUnidadeDeTrabalho,
        relogio: Relogio,
        senhas: ServicoDeSenha,
        *,
        ambiente: str,
        confirmou_demonstracao: bool,
        confirmou_producao: bool = False,
        fuso_do_terminal: str = FUSO_PADRAO_DO_TERMINAL,
    ) -> None:
        self._fabrica = fabrica
        self._relogio = relogio
        self._senhas = senhas
        self._ambiente = ambiente
        self._confirmou_demonstracao = confirmou_demonstracao
        self._confirmou_producao = confirmou_producao
        self._fuso = fuso_do_terminal

    # --- caso de uso ---------------------------------------------------------------------------
    def executar(self, senha: str) -> ResultadoDaDemonstracaoCompleta:
        self._exigir_confirmacoes()
        self._exigir_senha_valida(senha)
        plano = construir_plano(self._relogio.agora(), self._fuso)
        inspetor = InspetorDoBanco(self._fabrica, plano)
        diagnostico = inspetor.inspecionar()
        if diagnostico.ja_carregada:
            return self._resumo(ja_carregada=True)
        if not diagnostico.pode_carregar:
            raise DemonstracaoRecusada(
                "A carga NÃO foi iniciada: o banco não está num estado em que ela possa rodar "
                "com segurança. Nada foi gravado.",
                diagnostico,
            )

        linha = LinhaDoTempo(plano.roteiro.primeiro - timedelta(hours=2))
        maquina = Maquina(self._fabrica, linha, self._cadastros(linha, senha))
        for passo in plano.roteiro.ordenados():
            linha.ir_para(passo.quando)
            passo.acao(maquina)

        final = inspetor.inspecionar()
        if not final.ja_carregada:
            raise ErroDaDemonstracao(
                "Autoverificação: a carga terminou, mas o banco não confere com o plano.\n"
                + "\n".join(final.linhas())
            )
        self._autoverificar(plano)
        return self._resumo(ja_carregada=False)

    # --- confirmações e senha ------------------------------------------------------------------
    def _exigir_confirmacoes(self) -> None:
        if not self._confirmou_demonstracao:
            raise DemonstracaoRecusada(
                "Confirme que o banco é dedicado à demonstração com "
                "--confirmo-ambiente-de-demonstracao. Nada foi gravado."
            )
        if self._ambiente == "production" and not self._confirmou_producao:
            raise DemonstracaoRecusada(
                "ENV=production: confirme também com --confirmo-producao-dedicada que este "
                "banco de produção é exclusivo da demonstração. Nada foi gravado."
            )

    def _exigir_senha_valida(self, senha: str) -> None:
        for login in cat.LOGINS:
            try:
                validar_senha_nova(senha, login)
            except ErroDeValidacao as erro:
                raise DemonstracaoRecusada(f"Senha de demonstração inválida: {erro}") from None

    # --- cadastros (recursos e funcionários) ---------------------------------------------------
    def _cadastros(self, linha: LinhaDoTempo, senha: str) -> dict[str, UUID]:
        CarregarRecursosDeDemonstracao(self._fabrica, linha.relogio).executar()
        CarregarRecursosAdicionais(self._fabrica, linha.relogio).executar()
        with self._fabrica() as uow:
            administrador = next(
                f
                for f in uow.funcionarios.listar()
                if f.funcao is FuncaoFuncionario.ADMINISTRADOR
                and f.ativo
                and uow.credenciais.obter_do_funcionario(f.id) is not None
            )
        gestao = GerenciarFuncionarios(self._fabrica, linha.relogio, self._senhas)
        ids: dict[str, UUID] = {}
        for f in cat.FUNCIONARIOS:
            if f.login is None:
                ids[f.chave] = self._criar_sem_acesso(f, linha)
                continue
            criado = gestao.criar(
                administrador.id,
                ComandoCriarFuncionario(f.nome, f.funcao, f.habilitacoes, f.login, senha),
            )
            ids[f.chave] = criado.id
            if not f.ativo:
                gestao.atualizar(
                    administrador.id, ComandoAtualizarFuncionario(criado.id, ativo=False)
                )
        return ids

    def _criar_sem_acesso(self, f: cat.FuncionarioDeDemonstracao, linha: LinhaDoTempo) -> UUID:
        """Funcionário ativo SEM credencial (para a demonstração de "criar acesso")."""
        ctx = Contexto(instante=linha.relogio.agora())
        funcionario = Funcionario(ctx.novo_id(), f.nome, f.funcao, f.habilitacoes)
        with self._fabrica() as uow:
            uow.funcionarios.adicionar(funcionario)
            uow.commit()
        return funcionario.id

    # --- conferência e resumo ------------------------------------------------------------------
    def _autoverificar(self, plano: PlanoDaDemonstracao) -> None:
        """O retrato final do terminal é o de ``ativas.py``; senão, a carga é desfeita."""
        with self._fabrica() as uow:
            recursos = uow.recursos.carregar()
            operacoes = uow.operacoes.listar_por_estados(list(EstadoCaminhao))
        ocupadas = lambda itens, rotulo: {  # noqa: E731
            getattr(i, rotulo) for i in itens if i.estado is EstadoRecurso.OCUPADO
        }
        manutencao = lambda itens, rotulo: {  # noqa: E731
            getattr(i, rotulo) for i in itens if i.estado is EstadoRecurso.EM_MANUTENCAO
        }
        esperado = {
            "vagas ocupadas": (
                ocupadas(recursos.vagas, "codigo"),
                {"V-01", "V-02", "V-03", "V-04", "V-06", "V-08", "V-09"},
            ),
            "vagas em manutenção": (manutencao(recursos.vagas, "codigo"), {"V-11"}),
            "docas ocupadas": (ocupadas(recursos.docas, "codigo"), {"D-02", "D-03", "D-04"}),
            "docas em manutenção": (manutencao(recursos.docas, "codigo"), {"D-07"}),
            "equipamentos ocupados": (
                ocupadas(recursos.equipamentos, "nome"),
                {"Empilhadeira 2", "Empilhadeira 3", "Guindaste de descarga 1"},
            ),
            "equipamentos em manutenção": (
                manutencao(recursos.equipamentos, "nome"),
                {"Empilhadeira 1"},
            ),
            "áreas interditadas": (
                {a.nome for a in recursos.areas if a.interditada},
                {"Área de contingência"},
            ),
        }
        divergencias = [
            f"{rotulo}: esperado {sorted(certo)}, obtido {sorted(obtido)}"
            for rotulo, (obtido, certo) in esperado.items()
            if obtido != certo
        ]
        ativas = [o for o in operacoes if o.estado is not EstadoCaminhao.FINALIZADO]
        if len(ativas) != len(plano.ativas):
            divergencias.append(
                f"operações ativas: esperadas {len(plano.ativas)}, há {len(ativas)}"
            )
        ocorrencias = [oc for o in operacoes for oc in o.ocorrencias]
        if len(ocorrencias) < 52:
            divergencias.append(f"ocorrências: esperadas ao menos 52, há {len(ocorrencias)}")
        if sum(oc.aberta for oc in ocorrencias) < 12:
            divergencias.append("ocorrências abertas: esperadas ao menos 12")
        if divergencias:
            raise ErroDaDemonstracao(
                "Autoverificação: o retrato final do terminal difere do documentado:\n- "
                + "\n- ".join(divergencias)
            )

    def _resumo(self, *, ja_carregada: bool) -> ResultadoDaDemonstracaoCompleta:
        with self._fabrica() as uow:
            funcionarios = uow.funcionarios.listar()
            recursos = uow.recursos.carregar()
            operacoes = uow.operacoes.listar_por_estados(list(EstadoCaminhao))
        ocorrencias = [oc for o in operacoes for oc in o.ocorrencias]
        return ResultadoDaDemonstracaoCompleta(
            ja_carregada=ja_carregada,
            funcionarios=len(funcionarios),
            areas=len(recursos.areas),
            vagas=len(recursos.vagas),
            docas=len(recursos.docas),
            equipamentos=len(recursos.equipamentos),
            transportadoras=len({o.transportadora.nome for o in operacoes}),
            motoristas=len({o.motorista.documento for o in operacoes}),
            caminhoes=len({o.caminhao.placa for o in operacoes}),
            operacoes_ativas=sum(o.estado is not EstadoCaminhao.FINALIZADO for o in operacoes),
            operacoes_historicas=sum(o.estado is EstadoCaminhao.FINALIZADO for o in operacoes),
            ocorrencias=len(ocorrencias),
            ocorrencias_abertas=sum(oc.aberta for oc in ocorrencias),
            interrupcoes=sum(len(o.interrupcoes) for o in operacoes),
        )
