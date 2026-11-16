"""Concorrência de verdade: duas (ou mais) unidades de trabalho, conexões e threads reais.

Cada cenário prova duas coisas: (1) a segunda unidade *ficou esperando* (o processo do PostgreSQL
aparece parado numa trava, não é "rodou depois por sorte") e (2) o estado confirmado no banco
depois da disputa. Nada aqui usa mock: a defesa testada é a do próprio PostgreSQL (``FOR UPDATE``,
índices únicos parciais, gatilhos, ``versao``).
"""

from __future__ import annotations

import threading
import time
from datetime import timedelta
from uuid import uuid4

import pytest

from app.application.erros import (
    ConflitoDeConcorrencia,
    ConflitoDeVersao,
    OperacaoAtivaJaExiste,
    PlacaJaCadastrada,
    RecursoEmManutencao,
    RecursoJaAlocado,
    RecursoOcupado,
)
from app.domain.cadastro import Caminhao, Carga, Motorista, Transportadora
from app.domain.contexto import Contexto
from app.domain.erros import ErroDeDominio
from app.domain.invariantes import verificar_invariantes
from app.domain.recursos import Vaga
from app.domain.servico import ServicoDominioTerminal
from app.domain.tipos import CaracteristicaCarga as C
from app.domain.tipos import EstadoCaminhao as E
from app.domain.tipos import TipoEvento, TipoOperacao, TipoRecurso
from app.infrastructure.db.uow import criar_fabrica_de_uow
from tests.integration.apoio_b4 import (
    T0,
    Paralela,
    consultar,
    gravar_terminal,
    montar_terminal,
)
from tests.unit.domain.fabrica import uid

INSTANTE = T0 + timedelta(hours=3)


def _ctx(minutos: float) -> Contexto:
    """Contexto com UUIDs aleatórios: várias threads geram ids sem colidir."""
    return Contexto(instante=T0 + timedelta(minutes=minutos))


def _disputa(fabrica, quantas: int = 2):
    """Terminal gravado com ``quantas`` operações COMUM no pátio, disputando 1 doca elegível.

    Pela regra de compatibilidade (D6 ainda aberta), carga comum serve a qualquer área que não
    esteja interditada; por isso D-02 e D-03 entram em manutenção e só D-01 fica elegível. Há uma
    vaga comum por operação (a disputa é pela doca, não pela vaga).
    """
    t = montar_terminal()
    t.doca_fria.alterar_manutencao(True)
    t.doca_perigosa.alterar_manutencao(True)
    for n in range(1, quantas):
        t.recursos.vagas.append(Vaga(uid(100 + n), f"V-1{n:02d}", t.area_comum))
    ops = [t.levar_a(t.chegar(C.COMUM), E.NO_PATIO) for _ in range(quantas)]
    gravar_terminal(fabrica, t)
    return t, ops


def _iniciar(uow, op_id, operador, *, minutos: float = 10, bloquear: bool = True):
    """O que um caso de uso de início faz: ler, decidir no domínio, gravar. Sem confirmar."""
    op = uow.operacoes.obter(op_id, bloquear=bloquear)
    recursos = uow.recursos.carregar(bloquear=bloquear)
    servico = ServicoDominioTerminal(recursos, uow.politica_fila.vigente())
    resultado = servico.iniciar_operacao(op, operador, _ctx(minutos))
    uow.operacoes.salvar(op)
    uow.recursos.salvar(recursos, INSTANTE)
    return resultado


def _estado_de(engine, op_id) -> tuple[str, int]:
    return consultar(engine, "SELECT estado::text, versao FROM operacao WHERE id = :i", i=op_id)[0]


def _abertas(engine, coluna: str) -> int:
    return consultar(
        engine, f"SELECT count(*) FROM alocacao WHERE liberada_em IS NULL AND {coluna} IS NOT NULL"
    )[0][0]


def _duplicadas(engine) -> list:
    """Recursos com mais de uma alocação aberta: tem de ser sempre vazio."""
    return consultar(
        engine,
        "SELECT 'vaga', vaga_id FROM alocacao WHERE liberada_em IS NULL AND vaga_id IS NOT NULL"
        " GROUP BY vaga_id HAVING count(*) > 1"
        " UNION ALL SELECT 'doca', doca_id FROM alocacao WHERE liberada_em IS NULL"
        " AND doca_id IS NOT NULL GROUP BY doca_id HAVING count(*) > 1"
        " UNION ALL SELECT 'equipamento', equipamento_id FROM alocacao WHERE liberada_em IS NULL"
        " AND equipamento_id IS NOT NULL GROUP BY equipamento_id HAVING count(*) > 1",
    )


class TestDoisAlocandoOMesmoRecurso:
    def test_com_bloqueio_a_segunda_espera_e_enxerga_o_que_a_primeira_confirmou(
        self, fabrica, engine
    ):
        t, ops = _disputa(fabrica)

        def segunda(avisar):
            with fabrica() as ub:
                avisar(ub)
                _iniciar(ub, ops[1].id, t.operador, minutos=11)
                ub.commit()

        with fabrica() as a:
            _iniciar(a, ops[0].id, t.operador)
            paralela = Paralela(segunda)
            paralela.esperar_presa(engine)  # B está parada numa trava, esperando A
            # Nada de A foi confirmado ainda: o banco só tem as duas vagas do pátio.
            assert _abertas(engine, "doca_id") == 0
            assert _estado_de(engine, ops[0].id) == ("NO_PATIO", 1)
            a.commit()
        paralela.terminar()

        assert paralela.erro is None, paralela.erro
        assert _estado_de(engine, ops[0].id) == ("EM_OPERACAO", 2)
        # B esperou, releu o terminal já ocupado e foi para a fila, sem doca nem equipamento.
        assert _estado_de(engine, ops[1].id) == ("AGUARDANDO_RECURSO", 2)
        assert _abertas(engine, "doca_id") == 1
        assert _abertas(engine, "equipamento_id") == 1
        assert _duplicadas(engine) == []
        donos = consultar(
            engine,
            "SELECT operacao_id FROM alocacao WHERE liberada_em IS NULL"
            " AND (doca_id IS NOT NULL OR equipamento_id IS NOT NULL)",
        )
        assert {d[0] for d in donos} == {ops[0].id}
        with fabrica() as uow:
            assert (
                verificar_invariantes(
                    uow.operacoes.listar_por_estados(list(E)), uow.recursos.carregar()
                )
                == []
            )

    def test_sem_bloqueio_o_indice_unico_barra_a_segunda_e_nada_dela_fica(self, fabrica, engine):
        t, ops = _disputa(fabrica)

        def segunda(avisar):
            with fabrica() as ub:
                avisar(ub)
                _iniciar(ub, ops[1].id, t.operador, minutos=11, bloquear=False)
                ub.commit()

        with fabrica() as a:
            _iniciar(a, ops[0].id, t.operador, bloquear=False)
            paralela = Paralela(segunda)
            paralela.esperar_presa(engine)  # B leu "doca livre" e agora espera o índice único de A
            a.commit()
        paralela.terminar()

        assert isinstance(paralela.erro, RecursoJaAlocado), paralela.erro
        assert paralela.erro.restricao in {
            "uq_alocacao_doca_aberta",
            "uq_alocacao_equipamento_aberto",
        }
        assert "uq_" not in str(paralela.erro)
        # Atomicidade: a operação de B não mudou de estado nem de versão, e nada dela ficou gravado.
        assert _estado_de(engine, ops[0].id) == ("EM_OPERACAO", 2)
        assert _estado_de(engine, ops[1].id) == ("NO_PATIO", 1)
        assert _abertas(engine, "doca_id") == 1
        assert _duplicadas(engine) == []

    def test_perdedora_pode_tentar_de_novo_com_bloqueio(self, fabrica, engine):
        """O erro é recuperável: uma nova unidade relê o terminal e segue para a fila."""
        t, ops = _disputa(fabrica)
        with fabrica() as a:
            _iniciar(a, ops[0].id, t.operador, bloquear=False)
            a.commit()
        with fabrica() as b:
            _iniciar(b, ops[1].id, t.operador, minutos=12)
            b.commit()
        assert _estado_de(engine, ops[1].id) == ("AGUARDANDO_RECURSO", 2)


class TestOMesmoPedidoDuasVezes:
    def test_segundo_inicio_da_mesma_operacao_espera_e_e_recusado_pelo_dominio(
        self, fabrica, engine
    ):
        t, ops = _disputa(fabrica, 1)

        def segundo(avisar):
            with fabrica() as ub:
                avisar(ub)
                _iniciar(ub, ops[0].id, t.operador, minutos=11)
                ub.commit()

        with fabrica() as a:
            _iniciar(a, ops[0].id, t.operador)
            paralela = Paralela(segundo)
            paralela.esperar_presa(engine)  # preso na linha da operação (FOR UPDATE)
            a.commit()
        paralela.terminar()

        assert isinstance(paralela.erro, ErroDeDominio), paralela.erro
        assert _estado_de(engine, ops[0].id) == ("EM_OPERACAO", 2)  # um início só
        assert _abertas(engine, "doca_id") == 1 and _abertas(engine, "equipamento_id") == 1
        assert _duplicadas(engine) == []


def _cadastrar(fabrica, t, *, motoristas: int = 2):
    transportadora = Transportadora(uuid4(), "Rota Sul")
    caminhao = Caminhao(uuid4(), "ABC1D23", transportadora)
    motoristas_ = [Motorista(uuid4(), f"Motorista {n}", f"DOC{n}") for n in range(motoristas)]
    gravar_terminal(fabrica, t, operacoes=[])
    with fabrica() as uow:
        uow.transportadoras.adicionar(transportadora)
        uow.caminhoes.adicionar(caminhao)
        for m in motoristas_:
            uow.motoristas.adicionar(m)
        uow.commit()
    return transportadora, caminhao, motoristas_


class TestDuasOperacoesAtivasNoMesmoCaminhao:
    @staticmethod
    def _nova_operacao(t, caminhao, motorista, minutos):
        return t.servico.criar_operacao(
            caminhao,
            motorista,
            Carga("Carga", frozenset({C.COMUM})),
            TipoOperacao.DESCARGA,
            t.recepcao,
            _ctx(minutos),
            documentacao_regular=True,
        )

    def test_a_segunda_chegada_espera_o_indice_unico_e_e_recusada(self, fabrica, engine):
        t = montar_terminal()
        _, caminhao, (mot_a, mot_b) = _cadastrar(fabrica, t)
        consultou_antes: list[object] = []

        def segunda(avisar):
            with fabrica() as ub:
                avisar(ub)
                # O caso de uso confere primeiro: neste instante A ainda não confirmou.
                consultou_antes.append(ub.operacoes.buscar_ativa_do_caminhao(caminhao.id))
                ub.operacoes.adicionar(self._nova_operacao(t, caminhao, mot_b, 1))
                ub.commit()

        with fabrica() as a:
            a.operacoes.adicionar(self._nova_operacao(t, caminhao, mot_a, 0))
            paralela = Paralela(segunda)
            paralela.esperar_presa(engine)
            a.commit()
        paralela.terminar()

        assert consultou_antes == [None]  # a conferência da aplicação não basta: a corrida existe
        assert isinstance(paralela.erro, OperacaoAtivaJaExiste), paralela.erro
        assert paralela.erro.restricao == "uq_operacao_ativa_por_caminhao"
        assert consultar(engine, "SELECT count(*) FROM operacao")[0][0] == 1
        with fabrica() as uow:
            ativa = uow.operacoes.buscar_ativa_do_caminhao(caminhao.id)
            assert ativa is not None and ativa.motorista.id == mot_a.id

    def test_se_a_primeira_desiste_a_segunda_segue(self, fabrica, engine):
        t = montar_terminal()
        _, caminhao, (mot_a, mot_b) = _cadastrar(fabrica, t)

        def segunda(avisar):
            with fabrica() as ub:
                avisar(ub)
                ub.operacoes.adicionar(self._nova_operacao(t, caminhao, mot_b, 1))
                ub.commit()

        with fabrica() as a:
            a.operacoes.adicionar(self._nova_operacao(t, caminhao, mot_a, 0))
            paralela = Paralela(segunda)
            paralela.esperar_presa(engine)
            a.rollback()  # A desiste: a trava cai e B passa
        paralela.terminar()
        assert paralela.erro is None, paralela.erro
        assert consultar(engine, "SELECT motorista_id FROM operacao") == [(mot_b.id,)]

    def test_mesma_placa_cadastrada_por_dois_ao_mesmo_tempo(self, fabrica, engine):
        t = montar_terminal()
        transportadora, _, _ = _cadastrar(fabrica, t, motoristas=0)

        def segunda(avisar):
            with fabrica() as ub:
                avisar(ub)
                # D7.2: a placa é normalizada pelo domínio, então " xyz9k88 " é a mesma "XYZ9K88".
                ub.caminhoes.adicionar(Caminhao(uuid4(), " xyz9k88 ", transportadora))
                ub.commit()

        with fabrica() as a:
            a.caminhoes.adicionar(Caminhao(uuid4(), "XYZ9K88", transportadora))
            paralela = Paralela(segunda)
            paralela.esperar_presa(engine)
            a.commit()
        paralela.terminar()
        assert isinstance(paralela.erro, PlacaJaCadastrada), paralela.erro
        assert consultar(engine, "SELECT count(*) FROM caminhao WHERE placa = 'XYZ9K88'") == [(1,)]


class TestDuasAtualizandoAMesmaOperacao:
    @staticmethod
    def _gravada(fabrica):
        t = montar_terminal()
        op = t.chegar()
        gravar_terminal(fabrica, t)
        return t, op

    @staticmethod
    def _anotar(uow, op, texto, responsavel, minutos=9):
        op.registrar_evento(TipoEvento.OCORRENCIA, texto, _ctx(minutos), responsavel)
        uow.operacoes.salvar(op)

    @staticmethod
    def _anotacoes(engine, op_id) -> list[str]:
        return [
            d
            for (d,) in consultar(
                engine,
                "SELECT descricao FROM historico_evento WHERE operacao_id = :i"
                " AND descricao LIKE 'da %' ORDER BY ordem",
                i=op_id,
            )
        ]

    def test_otimista_a_segunda_a_gravar_perde_por_versao(self, fabrica, engine):
        t, op = self._gravada(fabrica)
        with fabrica() as a, fabrica() as b:
            da_a = a.operacoes.obter(op.id)
            da_b = b.operacoes.obter(op.id)  # as duas leram a versão 1
            self._anotar(a, da_a, "da A", t.recepcao.id)
            a.commit()
            with pytest.raises(ConflitoDeVersao) as info:
                self._anotar(b, da_b, "da B", t.recepcao.id)
                b.commit()
        assert isinstance(info.value, ConflitoDeConcorrencia)
        assert "uq_" not in str(info.value) and "operacao" not in str(info.value).lower()
        assert _estado_de(engine, op.id)[1] == 2
        assert self._anotacoes(engine, op.id) == ["da A"]  # a de B não ficou pela metade

    def test_depois_do_conflito_reler_e_tentar_de_novo_funciona(self, fabrica, engine):
        t, op = self._gravada(fabrica)
        with fabrica() as a, fabrica() as b:
            da_a, da_b = a.operacoes.obter(op.id), b.operacoes.obter(op.id)
            self._anotar(a, da_a, "da A", t.recepcao.id)
            a.commit()
            with pytest.raises(ConflitoDeVersao):
                self._anotar(b, da_b, "da B", t.recepcao.id)
                b.commit()
        with fabrica() as c:
            self._anotar(c, c.operacoes.obter(op.id), "da B", t.recepcao.id)
            c.commit()
        assert self._anotacoes(engine, op.id) == ["da A", "da B"]
        assert _estado_de(engine, op.id)[1] == 3

    def test_pessimista_a_segunda_espera_e_parte_do_que_a_primeira_gravou(self, fabrica, engine):
        t, op = self._gravada(fabrica)

        def segunda(avisar):
            with fabrica() as ub:
                avisar(ub)
                da_b = ub.operacoes.obter(op.id, bloquear=True)
                self._anotar(ub, da_b, "da B", t.recepcao.id, minutos=10)
                ub.commit()

        with fabrica() as a:
            self._anotar(a, a.operacoes.obter(op.id, bloquear=True), "da A", t.recepcao.id)
            paralela = Paralela(segunda)
            paralela.esperar_presa(engine)
            a.commit()
        paralela.terminar()
        assert paralela.erro is None, paralela.erro
        assert self._anotacoes(engine, op.id) == ["da A", "da B"]  # nenhuma atualização se perdeu
        assert _estado_de(engine, op.id)[1] == 3


class TestManutencaoContraAlocacao:
    """Gatilhos de B3 (FOR SHARE na alocação, recusa na manutenção) sob corrida real."""

    def test_manutencao_do_equipamento_que_acabou_de_ser_alocado_e_recusada(self, fabrica, engine):
        t, ops = _disputa(fabrica, 1)
        with fabrica() as a:
            _iniciar(a, ops[0].id, t.operador, bloquear=False)
            equipamento = a.recursos.carregar().equipamento_da(ops[0].id)
            assert equipamento is not None

            def manutencao(avisar):
                with fabrica() as ub:
                    avisar(ub)
                    recursos = ub.recursos.carregar()  # ainda enxerga o equipamento disponível
                    recursos.alterar_manutencao(TipoRecurso.EQUIPAMENTO, equipamento.id, True)
                    ub.recursos.salvar(recursos, INSTANTE)
                    ub.commit()

            paralela = Paralela(manutencao)
            paralela.esperar_presa(engine)
            a.commit()
        paralela.terminar()
        assert isinstance(paralela.erro, RecursoOcupado), paralela.erro
        assert consultar(
            engine, "SELECT em_manutencao FROM equipamento WHERE id = :i", i=equipamento.id
        ) == [(False,)]

    def test_alocar_equipamento_que_entrou_em_manutencao_e_recusado(self, fabrica, engine):
        t, ops = _disputa(fabrica, 1)
        # O alocador escolhe o primeiro equipamento compatível; é ele que vai para manutenção.
        alvo = t.equip_geral

        def alocar(avisar):
            with fabrica() as ub:
                avisar(ub)
                _iniciar(ub, ops[0].id, t.operador, bloquear=False)
                ub.commit()

        with fabrica() as a:
            recursos = a.recursos.carregar()
            recursos.alterar_manutencao(TipoRecurso.EQUIPAMENTO, alvo.id, True)
            a.recursos.salvar(recursos, INSTANTE)  # em manutenção, ainda sem confirmar
            paralela = Paralela(alocar)
            paralela.esperar_presa(engine)
            a.commit()
        paralela.terminar()
        assert isinstance(paralela.erro, RecursoEmManutencao), paralela.erro
        assert _estado_de(engine, ops[0].id) == ("NO_PATIO", 1)
        assert _abertas(engine, "equipamento_id") == 0


class TestTempoMaximoDeEspera:
    def test_espera_por_trava_acaba_em_conflito_de_concorrencia_e_a_primeira_segue(
        self, fabrica, engine
    ):
        t, ops = _disputa(fabrica)
        impaciente = criar_fabrica_de_uow(engine, tempo_maximo_de_espera_por_trava_ms=300)
        with fabrica() as a:
            _iniciar(a, ops[0].id, t.operador)
            inicio = time.monotonic()
            with impaciente() as b:
                with pytest.raises(ConflitoDeConcorrencia) as info:
                    _iniciar(b, ops[1].id, t.operador, minutos=11)
                esperou = time.monotonic() - inicio
                with pytest.raises(Exception):  # noqa: B017 - a unidade ficou inutilizada
                    b.commit()
            assert 0.25 <= esperou < 3.0, esperou  # desistiu no prazo, sem esperar para sempre
            assert type(info.value) is ConflitoDeConcorrencia and info.value.restricao is None
            a.commit()
        assert _estado_de(engine, ops[0].id) == ("EM_OPERACAO", 2)
        assert _estado_de(engine, ops[1].id) == ("NO_PATIO", 1)  # B não deixou rastro
        # A trava caiu: agora B consegue, com o mesmo tempo máximo.
        with impaciente() as b:
            _iniciar(b, ops[1].id, t.operador, minutos=12)
            b.commit()
        assert _estado_de(engine, ops[1].id) == ("AGUARDANDO_RECURSO", 2)

    def test_quem_falha_solta_as_travas(self, fabrica, engine):
        """Erro no meio: o rollback do ``with`` libera tudo e a próxima unidade não fica presa."""
        t, ops = _disputa(fabrica)
        with pytest.raises(RuntimeError):
            with fabrica() as a:
                _iniciar(a, ops[0].id, t.operador)
                raise RuntimeError("falha qualquer depois de travar")
        impaciente = criar_fabrica_de_uow(engine, tempo_maximo_de_espera_por_trava_ms=300)
        with impaciente() as b:
            _iniciar(b, ops[1].id, t.operador, minutos=11)
            b.commit()
        assert _estado_de(engine, ops[0].id) == ("NO_PATIO", 1)
        assert _estado_de(engine, ops[1].id) == ("EM_OPERACAO", 2)


class TestVariasAoMesmoTempo:
    def test_seis_inicios_simultaneos_nunca_alocam_o_mesmo_recurso_duas_vezes(
        self, fabrica, engine
    ):
        quantas = 6
        t, ops = _disputa(fabrica, quantas)
        largada = threading.Barrier(quantas, timeout=10)
        erros: list[BaseException] = []

        def iniciar(indice: int) -> None:
            try:
                largada.wait()
                with fabrica() as uow:
                    _iniciar(uow, ops[indice].id, t.operador, minutos=10 + indice)
                    uow.commit()
            except BaseException as erro:  # noqa: BLE001
                erros.append(erro)

        threads = [threading.Thread(target=iniciar, args=(i,), daemon=True) for i in range(quantas)]
        for th in threads:
            th.start()
        for th in threads:
            th.join(30)
        assert not any(th.is_alive() for th in threads), "alguma thread travou (deadlock?)"
        assert erros == [], erros  # todas serializadas pelo bloqueio, sem erro para ninguém

        estados = sorted(e for (e,) in consultar(engine, "SELECT estado::text FROM operacao"))
        assert estados == ["AGUARDANDO_RECURSO"] * (quantas - 1) + ["EM_OPERACAO"]
        assert _abertas(engine, "doca_id") == 1
        assert _abertas(engine, "equipamento_id") == 1
        assert _abertas(engine, "vaga_id") == quantas
        assert _duplicadas(engine) == []
        assert {v for (v,) in consultar(engine, "SELECT versao FROM operacao")} == {2}
        with fabrica() as uow:
            assert (
                verificar_invariantes(
                    uow.operacoes.listar_por_estados(list(E)), uow.recursos.carregar()
                )
                == []
            )

    def test_leitores_nao_bloqueiam_nem_enxergam_o_nao_confirmado(self, fabrica, engine):
        t, ops = _disputa(fabrica)
        with fabrica() as a:
            _iniciar(a, ops[0].id, t.operador)
            with fabrica() as leitor:  # sem bloqueio: lê na hora, sem esperar a escritora
                recursos = leitor.recursos.carregar()
                assert all(d.operacao_id is None for d in recursos.docas)
                assert leitor.operacoes.obter(ops[0].id).estado is E.NO_PATIO
            a.commit()
