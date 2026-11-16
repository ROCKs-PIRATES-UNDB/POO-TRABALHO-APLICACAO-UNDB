"""Repositório de operações: ida e volta do agregado inteiro, gravação por diferença, versão.

O cenário vem do ``Terminal`` dos testes de domínio, que aplica as regras de verdade (chegada,
inspeção, entrada, início, interrupção...). Depois de gravar, a conferência é feita lendo de
novo (nova unidade de trabalho) e por SQL em conexão própria.
"""

from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

import pytest

from app.application.erros import (
    ErroDeUso,
    HistoricoImutavel,
    OperacaoAtivaJaExiste,
    ReferenciaInexistente,
    RegistroDuplicado,
)
from app.domain.erros import NaoEncontrado
from app.domain.invariantes import verificar_invariantes
from app.domain.registros import EventoHistorico, Inspecao, Ocorrencia
from app.domain.servico import ServicoDominioTerminal
from app.domain.tipos import CaracteristicaCarga as C
from app.domain.tipos import (
    DesfechoInterrupcao,
    EstadoCaminhao,
    EstadoOcorrencia,
    TipoEvento,
    TipoOcorrencia,
    TipoRecurso,
)
from tests.integration.apoio_b4 import T0, consultar, gravar_terminal, montar_terminal, visao

E = EstadoCaminhao


def _op_em(t, estado):
    """Operação do terminal de teste no estado pedido, pelo caminho normal."""
    if estado is E.AGUARDANDO_DOCUMENTACAO:
        return t.chegar(documentacao_regular=False)
    if estado is E.AGUARDANDO_INSPECAO:
        return t.chegar(exige_inspecao=True)
    if estado is E.AGUARDANDO_RECURSO:
        t.equip_geral.alterar_manutencao(True)
        t.equip_fragil.alterar_manutencao(True)
        op = t.levar_a(t.chegar(), E.NO_PATIO)
        t.servico.iniciar_operacao(op, t.operador, t.ctx(5))
        assert op.estado is E.AGUARDANDO_RECURSO
        return op
    return t.levar_a(t.chegar(), estado)


def _lida(fabrica, id_):
    with fabrica() as uow:
        return uow.operacoes.obter(id_)


class TestIdaEVolta:
    @pytest.mark.parametrize("estado", list(E), ids=lambda e: e.name)
    def test_cada_estado_do_fluxo_volta_igual(self, fabrica, estado):
        t = montar_terminal()
        op = _op_em(t, estado)
        gravar_terminal(fabrica, t)
        with fabrica() as uow:
            lida = uow.operacoes.obter(op.id)
            recursos = uow.recursos.carregar()
        assert lida == op
        assert visao(recursos) == visao(t.recursos)
        assert verificar_invariantes([lida], recursos) == []

    def test_operacao_interrompida_com_ocorrencia_e_interrupcao_aberta(self, fabrica):
        t = montar_terminal()
        op = t.levar_a(t.chegar(), E.NO_PATIO)
        t.servico.iniciar_operacao(op, t.operador, t.ctx(10))
        t.servico.interromper(op, "Chuva forte", t.operador, t.ctx(25))
        gravar_terminal(fabrica, t)
        lida = _lida(fabrica, op.id)
        assert lida == op
        assert lida.interrupcao_atual is not None and lida.interrupcao_atual.aberta
        assert len(lida.ocorrencias) == 1 and lida.ocorrencias[0].recurso_tipo is None

    def test_equipamento_quebrado_guarda_o_recurso_afetado(self, fabrica):
        t = montar_terminal()
        op = t.levar_a(t.chegar(), E.NO_PATIO)
        t.servico.iniciar_operacao(op, t.operador, t.ctx(10))
        t.servico.interromper(op, "Quebrou", t.operador, t.ctx(20), equipamento_quebrado=True)
        gravar_terminal(fabrica, t)
        (ocorrencia,) = _lida(fabrica, op.id).ocorrencias
        assert ocorrencia.recurso_tipo is TipoRecurso.EQUIPAMENTO
        assert ocorrencia.recurso_id == t.equip_geral.id

    def test_retomada_preserva_a_interrupcao_encerrada(self, fabrica):
        t = montar_terminal()
        op = t.levar_a(t.chegar(), E.NO_PATIO)
        t.servico.iniciar_operacao(op, t.operador, t.ctx(10))
        t.servico.interromper(op, "Chuva", t.operador, t.ctx(25))
        t.servico.iniciar_operacao(op, t.operador, t.ctx(40))  # retoma
        gravar_terminal(fabrica, t)
        lida = _lida(fabrica, op.id)
        assert lida == op
        (interrupcao,) = lida.interrupcoes
        assert interrupcao.desfecho is DesfechoInterrupcao.RETOMADA and not interrupcao.aberta

    def test_varias_interrupcoes_no_mesmo_instante_mantem_a_ordem(self, fabrica):
        t = montar_terminal()
        op = t.levar_a(t.chegar(), E.NO_PATIO)
        t.servico.iniciar_operacao(op, t.operador, t.ctx(10))
        for i in range(3):  # parar e retomar sem o relógio andar
            t.servico.interromper(op, f"Parada {i}", t.operador, t.ctx(20))
            t.servico.iniciar_operacao(op, t.operador, t.ctx(20))
        gravar_terminal(fabrica, t)
        lida = _lida(fabrica, op.id)
        assert [o.descricao for o in lida.ocorrencias] == ["Parada 0", "Parada 1", "Parada 2"]
        assert [i.ocorrencia_id for i in lida.interrupcoes] == [o.id for o in lida.ocorrencias]
        assert lida == op

    def test_cancelamento_e_resolucao_de_ocorrencia(self, fabrica):
        t = montar_terminal()
        op = t.levar_a(t.chegar(), E.NO_PATIO)
        oc = t.servico.cancelar(op, "Documento falso", t.supervisor, t.ctx(30))
        t.servico.resolver_ocorrencia(op, oc.id, t.supervisor, t.ctx(45))
        gravar_terminal(fabrica, t)
        lida = _lida(fabrica, op.id)
        assert lida == op and lida.cancelada
        assert lida.ocorrencias[0].estado is EstadoOcorrencia.RESOLVIDA

    def test_carga_com_varias_caracteristicas(self, fabrica):
        t = montar_terminal()
        op = t.chegar(C.FRAGIL, C.PRIORITARIA, C.REFRIGERADA)
        gravar_terminal(fabrica, t)
        assert _lida(fabrica, op.id).carga.caracteristicas == frozenset(
            {C.FRAGIL, C.PRIORITARIA, C.REFRIGERADA}
        )

    def test_eventos_no_mesmo_instante_voltam_na_ordem_em_que_foram_registrados(self, fabrica):
        t = montar_terminal()
        op = t.chegar()
        ctx = t.ctx(5)
        for i in range(12):
            op.registrar_evento(TipoEvento.OCORRENCIA, f"evento {i}", ctx, t.recepcao.id)
        gravar_terminal(fabrica, t)
        lida = _lida(fabrica, op.id)
        assert [e.descricao for e in lida.historico[-12:]] == [f"evento {i}" for i in range(12)]
        assert lida.historico == op.historico


class TestConsultas:
    def test_obter_inexistente(self, fabrica):
        with fabrica() as uow, pytest.raises(NaoEncontrado):
            uow.operacoes.obter(uuid4())

    def test_ler_duas_vezes_devolve_o_mesmo_objeto(self, fabrica):
        t = montar_terminal()
        op = t.chegar()
        gravar_terminal(fabrica, t)
        with fabrica() as uow:
            assert uow.operacoes.obter(op.id) is uow.operacoes.obter(op.id)
            assert uow.operacoes.buscar_ativa_do_caminhao(op.caminhao.id) is uow.operacoes.obter(
                op.id
            )

    @pytest.mark.parametrize(
        "estado", [e for e in E if e is not E.FINALIZADO], ids=lambda e: e.name
    )
    def test_todo_estado_exceto_finalizado_e_ativo(self, fabrica, estado):
        """D7.3, inclusive AGUARDANDO_LIBERACAO."""
        t = montar_terminal()
        op = _op_em(t, estado)
        gravar_terminal(fabrica, t)
        with fabrica() as uow:
            achada = uow.operacoes.buscar_ativa_do_caminhao(op.caminhao.id)
        assert achada is not None and achada.id == op.id

    def test_finalizada_nao_e_ativa(self, fabrica):
        t = montar_terminal()
        op = t.levar_a(t.chegar(), E.FINALIZADO)
        gravar_terminal(fabrica, t)
        with fabrica() as uow:
            assert uow.operacoes.buscar_ativa_do_caminhao(op.caminhao.id) is None
            assert uow.operacoes.buscar_ativa_do_caminhao(uuid4()) is None

    def test_listar_por_estados_ordena_por_chegada_e_filtra(self, fabrica):
        t = montar_terminal()
        tarde = t.chegar(minutos=30)
        cedo = t.chegar(minutos=5)
        patio = t.levar_a(t.chegar(minutos=1), E.NO_PATIO)
        t.chegar(documentacao_regular=False, minutos=2)
        gravar_terminal(fabrica, t)
        with fabrica() as uow:
            fila = uow.operacoes.listar_por_estados({E.AGUARDANDO_ENTRADA, E.NO_PATIO})
            assert [o.id for o in fila] == [patio.id, cedo.id, tarde.id]
            assert uow.operacoes.listar_por_estados([]) == []
            assert uow.operacoes.listar_por_estados([E.FINALIZADO]) == []


class TestAdicionar:
    def test_segunda_operacao_ativa_do_mesmo_caminhao_e_recusada(self, fabrica, engine):
        t = montar_terminal()
        op = t.chegar()
        gravar_terminal(fabrica, t)
        outra = t.chegar(placa=op.caminhao.placa)  # mesma placa, outro objeto
        with fabrica() as uow, pytest.raises(OperacaoAtivaJaExiste) as info:
            uow.operacoes.adicionar(
                type(op).reconstituir(
                    **{
                        **{f: getattr(outra, f) for f in _CAMPOS},
                        "id": uuid4(),
                        "caminhao": op.caminhao,
                    }
                )
            )
        assert "uq_" not in str(info.value)
        assert consultar(engine, "SELECT count(*) FROM operacao") == [(1,)]

    def test_depois_de_finalizar_o_caminhao_pode_ter_outra_operacao(self, fabrica):
        t = montar_terminal()
        op = t.levar_a(t.chegar(), E.FINALIZADO)
        gravar_terminal(fabrica, t)
        nova = type(op).reconstituir(
            **{
                **{f: getattr(op, f) for f in _CAMPOS},
                "id": uuid4(),
                "estado": E.AGUARDANDO_ENTRADA,
                "finalizada_em": None,
                "iniciada_em": None,
                "tempo_operado": timedelta(0),
            },
        )
        with fabrica() as uow:
            uow.operacoes.adicionar(nova)
            uow.commit()
        with fabrica() as uow:
            assert uow.operacoes.buscar_ativa_do_caminhao(op.caminhao.id).id == nova.id

    def test_id_repetido(self, fabrica):
        t = montar_terminal()
        op = t.chegar()
        gravar_terminal(fabrica, t)
        with fabrica() as uow:
            lida = uow.operacoes.obter(op.id)
            with pytest.raises(ErroDeUso):
                uow.operacoes.adicionar(lida)

    def test_id_repetido_vindo_de_outra_unidade(self, fabrica):
        t = montar_terminal()
        op = t.chegar()
        gravar_terminal(fabrica, t)
        with fabrica() as uow, pytest.raises(RegistroDuplicado):
            uow.operacoes.adicionar(op)

    def test_motorista_inexistente(self, fabrica):
        t = montar_terminal()
        op = t.chegar()
        with fabrica() as uow:
            for f in (t.recepcao,):
                uow.funcionarios.adicionar(f)
            uow.transportadoras.adicionar(op.caminhao.transportadora)
            uow.caminhoes.adicionar(op.caminhao)
            with pytest.raises(ReferenciaInexistente) as info:
                uow.operacoes.adicionar(op)
        assert "motorista" in str(info.value)


_CAMPOS = (
    "id",
    "caminhao",
    "motorista",
    "carga",
    "tipo",
    "chegada_em",
    "estado",
    "documentacao_regular",
    "exige_inspecao",
    "responsavel_id",
    "iniciada_em",
    "finalizada_em",
    "cancelada",
    "motivo_cancelamento",
    "tempo_operado",
    "trecho_iniciado_em",
)


class TestSalvar:
    @staticmethod
    def _preparar(fabrica, estado=E.NO_PATIO):
        t = montar_terminal()
        op = _op_em(t, estado)
        gravar_terminal(fabrica, t)
        return t, op

    def test_grava_estado_e_eventos_novos_e_sobe_a_versao(self, fabrica, engine):
        t, op = self._preparar(fabrica)
        with fabrica() as uow:
            lida = uow.operacoes.obter(op.id)
            lida.registrar_espera_por_recurso(t.ctx(50), t.operador.id)
            lida.registrar_evento(TipoEvento.OCORRENCIA, "Sem doca", t.ctx(50), t.operador.id)
            uow.operacoes.salvar(lida)
            uow.commit()
        assert consultar(engine, "SELECT estado::text, versao FROM operacao") == [
            ("AGUARDANDO_RECURSO", 2)
        ]
        relida = _lida(fabrica, op.id)
        assert relida.estado is E.AGUARDANDO_RECURSO
        assert [e.descricao for e in relida.historico][-1] == "Sem doca"
        # a espera por recurso registra o seu próprio evento; o outro é o registrado na mão.
        assert len(relida.historico) == len(op.historico) + 2
        assert relida.historico[-2].estado_novo is E.AGUARDANDO_RECURSO

    def test_sem_mudanca_nao_escreve_nem_sobe_a_versao(self, fabrica, engine):
        _, op = self._preparar(fabrica)
        antes = consultar(engine, "SELECT xmin::text, versao FROM operacao")
        with fabrica() as uow:
            uow.operacoes.salvar(uow.operacoes.obter(op.id))
            uow.commit()
        assert consultar(engine, "SELECT xmin::text, versao FROM operacao") == antes
        assert antes[0][1] == 1

    def test_so_um_evento_novo_tambem_sobe_a_versao(self, fabrica, engine):
        """Mudou só um filho: a versão da operação sobe mesmo assim (controle do agregado)."""
        t, op = self._preparar(fabrica)
        with fabrica() as uow:
            lida = uow.operacoes.obter(op.id)
            lida.registrar_evento(TipoEvento.OCORRENCIA, "Anotação", t.ctx(9), t.recepcao.id)
            uow.operacoes.salvar(lida)
            uow.commit()
        assert consultar(engine, "SELECT versao FROM operacao") == [(2,)]

    def test_dois_salvamentos_na_mesma_unidade_sobem_duas_versoes(self, fabrica, engine):
        t, op = self._preparar(fabrica)
        with fabrica() as uow:
            lida = uow.operacoes.obter(op.id)
            for n in range(2):
                lida.registrar_evento(TipoEvento.OCORRENCIA, f"n{n}", t.ctx(9), t.recepcao.id)
                uow.operacoes.salvar(lida)
            uow.commit()
        assert consultar(engine, "SELECT versao FROM operacao") == [(3,)]
        assert len(_lida(fabrica, op.id).historico) == len(op.historico) + 2

    def test_ocorrencia_nova_e_interrupcao_gravadas_juntas(self, fabrica, engine):
        t, op = self._preparar(fabrica, E.EM_OPERACAO)
        with fabrica() as uow:
            lida = uow.operacoes.obter(op.id, bloquear=True)
            recursos = uow.recursos.carregar(bloquear=True)
            servico = ServicoDominioTerminal(recursos)
            ctx = t.ctx(30)
            servico.interromper(lida, "Chuva", t.operador, ctx)
            uow.operacoes.salvar(lida)
            uow.recursos.salvar(recursos, ctx.instante)
            uow.commit()
        assert consultar(engine, "SELECT count(*) FROM ocorrencia") == [(1,)]
        assert consultar(engine, "SELECT count(*) FROM interrupcao WHERE encerrada_em IS NULL") == [
            (1,)
        ]
        assert consultar(engine, "SELECT count(*) FROM alocacao WHERE liberada_em IS NULL") == [
            (1,)
        ]
        assert consultar(engine, "SELECT count(*) FROM alocacao") == [
            (3,)
        ]  # doca e equip. viraram histórico

    def test_resolver_ocorrencia_e_encerrar_interrupcao(self, fabrica, engine):
        t = montar_terminal()
        op = t.levar_a(t.chegar(), E.NO_PATIO)
        t.servico.iniciar_operacao(op, t.operador, t.ctx(10))
        oc = t.servico.interromper(op, "Chuva", t.operador, t.ctx(20))
        gravar_terminal(fabrica, t)
        with fabrica() as uow:
            lida = uow.operacoes.obter(op.id)
            recursos = uow.recursos.carregar()
            servico = ServicoDominioTerminal(recursos)
            servico.iniciar_operacao(lida, t.operador, t.ctx(40))  # retoma: encerra a interrupção
            servico.resolver_ocorrencia(lida, oc.id, t.supervisor, t.ctx(41))
            uow.operacoes.salvar(lida)
            uow.recursos.salvar(recursos, t.ctx(40).instante)
            uow.commit()
        linhas = consultar(engine, "SELECT desfecho::text, encerrada_em FROM interrupcao")
        assert linhas == [("RETOMADA", t.ctx(40).instante)]
        assert consultar(engine, "SELECT estado::text, resolvida_por FROM ocorrencia") == [
            ("RESOLVIDA", t.supervisor.id)
        ]
        assert _lida(fabrica, op.id).estado is E.EM_OPERACAO

    def test_ocorrencia_sem_operacao_no_dominio_fica_com_a_operacao_que_a_contem(self, fabrica):
        t, op = self._preparar(fabrica)
        with fabrica() as uow:
            lida = uow.operacoes.obter(op.id)
            lida._ocorrencias.append(
                Ocorrencia(
                    id=uuid4(),
                    tipo=TipoOcorrencia.ATRASO,
                    descricao="Sem operação informada",
                    criada_em=T0,
                    operacao_id=None,
                )
            )
            uow.operacoes.salvar(lida)
            uow.commit()
        (ocorrencia,) = _lida(fabrica, op.id).ocorrencias
        assert ocorrencia.operacao_id == op.id

    def test_ocorrencia_de_outra_operacao_e_erro_de_uso(self, fabrica):
        t, op = self._preparar(fabrica)
        with fabrica() as uow:
            lida = uow.operacoes.obter(op.id)
            lida._ocorrencias.append(
                Ocorrencia(
                    id=uuid4(),
                    tipo=TipoOcorrencia.ATRASO,
                    descricao="x",
                    criada_em=T0,
                    operacao_id=uuid4(),
                )
            )
            with pytest.raises(ErroDeUso, match="outra operação"):
                uow.operacoes.salvar(lida)

    def test_recurso_afetado_inexistente_e_referencia_inexistente(self, fabrica):
        t, op = self._preparar(fabrica)
        with fabrica() as uow:
            lida = uow.operacoes.obter(op.id)
            lida._ocorrencias.append(
                Ocorrencia(
                    id=uuid4(),
                    tipo=TipoOcorrencia.ATRASO,
                    descricao="x",
                    criada_em=T0,
                    recurso_tipo=TipoRecurso.DOCA,
                    recurso_id=uuid4(),
                )
            )
            with pytest.raises(ReferenciaInexistente):
                uow.operacoes.salvar(lida)


class TestHistoricoNaoSeReescreve:
    @staticmethod
    def _op_com_historico(fabrica):
        t = montar_terminal()
        op = t.levar_a(t.chegar(), E.EM_OPERACAO)
        oc = t.servico.interromper(op, "Chuva", t.operador, t.ctx(30))
        op._inspecoes.append(Inspecao(uuid4(), "Aprovada", True, T0, t.inspetor.id))
        gravar_terminal(fabrica, t)
        return t, op, oc

    def test_evento_removido(self, fabrica):
        _, op, _ = self._op_com_historico(fabrica)
        with fabrica() as uow:
            lida = uow.operacoes.obter(op.id)
            lida._historico.pop()
            with pytest.raises(HistoricoImutavel):
                uow.operacoes.salvar(lida)

    def test_evento_alterado(self, fabrica):
        _, op, _ = self._op_com_historico(fabrica)
        with fabrica() as uow:
            lida = uow.operacoes.obter(op.id)
            e = lida._historico[0]
            lida._historico[0] = EventoHistorico(e.id, e.tipo, "adulterado", e.ocorrido_em)
            with pytest.raises(HistoricoImutavel):
                uow.operacoes.salvar(lida)

    def test_inspecao_removida_ou_alterada(self, fabrica):
        _, op, _ = self._op_com_historico(fabrica)
        with fabrica() as uow:
            lida = uow.operacoes.obter(op.id)
            i = lida._inspecoes[0]
            lida._inspecoes[0] = Inspecao(i.id, "outra coisa", i.aprovado, i.realizada_em)
            with pytest.raises(HistoricoImutavel):
                uow.operacoes.salvar(lida)
            lida._inspecoes.clear()
            with pytest.raises(HistoricoImutavel):
                uow.operacoes.salvar(lida)

    def test_ocorrencia_so_pode_ser_resolvida(self, fabrica):
        _, op, _ = self._op_com_historico(fabrica)
        with fabrica() as uow:
            lida = uow.operacoes.obter(op.id)
            lida._ocorrencias[0].descricao = "reescrita"
            with pytest.raises(HistoricoImutavel):
                uow.operacoes.salvar(lida)

    def test_ocorrencia_removida(self, fabrica):
        _, op, _ = self._op_com_historico(fabrica)
        with fabrica() as uow:
            lida = uow.operacoes.obter(op.id)
            lida._ocorrencias.clear()
            with pytest.raises(HistoricoImutavel):
                uow.operacoes.salvar(lida)

    def test_interrupcao_removida_ou_reaberta_ou_com_dados_trocados(self, fabrica):
        t, op, oc = self._op_com_historico(fabrica)
        with fabrica() as uow:
            lida = uow.operacoes.obter(op.id)
            original = lida._interrupcoes[0]
            lida._interrupcoes.clear()
            with pytest.raises(HistoricoImutavel):
                uow.operacoes.salvar(lida)
            from dataclasses import replace

            lida._interrupcoes.append(
                replace(original, minutos_operados=original.minutos_operados + 1)
            )
            with pytest.raises(HistoricoImutavel):
                uow.operacoes.salvar(lida)

    def test_nada_foi_gravado_pelas_tentativas_recusadas(self, fabrica, engine):
        _, op, _ = self._op_com_historico(fabrica)
        antes = consultar(engine, "SELECT count(*) FROM historico_evento")
        with fabrica() as uow:
            lida = uow.operacoes.obter(op.id)
            lida._historico.pop()
            with pytest.raises(HistoricoImutavel):
                uow.operacoes.salvar(lida)
        assert consultar(engine, "SELECT count(*) FROM historico_evento") == antes

    def test_salvar_operacao_que_nao_veio_do_repositorio(self, fabrica):
        t = montar_terminal()
        op = t.chegar()
        with fabrica() as uow, pytest.raises(ErroDeUso):
            uow.operacoes.salvar(op)


class TestPassoAPassoComoCasosDeUso:
    """O ciclo inteiro, cada passo em uma transação própria, como os casos de uso da B5/B6 farão.
    Depois de cada passo, o estado relido do banco precisa respeitar as invariantes do domínio."""

    def _passo(self, fabrica, t, op_id, acao, minutos):
        ctx = t.ctx(minutos)
        with fabrica() as uow:
            op = uow.operacoes.obter(op_id, bloquear=True)
            recursos = uow.recursos.carregar(bloquear=True)
            servico = ServicoDominioTerminal(recursos, uow.politica_fila.vigente())
            acao(servico, op, ctx)
            uow.operacoes.salvar(op)
            uow.recursos.salvar(recursos, ctx.instante)
            uow.commit()
        with fabrica() as uow:
            op = uow.operacoes.obter(op_id)
            recursos = uow.recursos.carregar()
            assert verificar_invariantes(uow.operacoes.listar_por_estados(list(E)), recursos) == []
        return op

    def test_ciclo_completo_com_interrupcao_e_retomada(self, fabrica, engine):
        t = montar_terminal()
        op = t.chegar()
        gravar_terminal(fabrica, t)
        p = lambda acao, minutos: self._passo(fabrica, t, op.id, acao, minutos)  # noqa: E731

        lida = p(
            lambda s, o, c: s.autorizar_entrada(o, s.previa_alocacao(o).vaga.id, t.recepcao, c), 5
        )
        assert lida.estado is E.NO_PATIO
        lida = p(lambda s, o, c: s.iniciar_operacao(o, t.operador, c), 10)
        assert lida.estado is E.EM_OPERACAO
        assert consultar(engine, "SELECT count(*) FROM alocacao WHERE liberada_em IS NULL") == [
            (3,)
        ]
        lida = p(lambda s, o, c: s.interromper(o, "Chuva", t.operador, c), 20)
        assert lida.estado is E.AGUARDANDO_RECURSO
        assert consultar(engine, "SELECT count(*) FROM alocacao WHERE liberada_em IS NULL") == [
            (1,)
        ]
        lida = p(lambda s, o, c: s.iniciar_operacao(o, t.operador, c), 30)
        assert (
            lida.estado is E.EM_OPERACAO
            and lida.interrupcoes[0].desfecho is DesfechoInterrupcao.RETOMADA
        )
        lida = p(lambda s, o, c: s.finalizar_operacao(o, t.operador, c), 50)
        assert lida.estado is E.AGUARDANDO_LIBERACAO
        lida = p(lambda s, o, c: s.liberar_caminhao(o, t.recepcao, c), 55)
        assert lida.estado is E.FINALIZADO

        assert consultar(engine, "SELECT count(*) FROM alocacao WHERE liberada_em IS NULL") == [
            (0,)
        ]
        # a vaga ficou o tempo todo (1 alocação); doca e equipamento foram usados duas vezes
        assert consultar(engine, "SELECT count(*) FROM alocacao") == [(5,)]
        assert consultar(engine, "SELECT versao FROM operacao") == [(7,)]
        eventos = consultar(engine, "SELECT tipo::text FROM historico_evento ORDER BY ordem")
        assert [e[0] for e in eventos] == [e.tipo.value for e in lida.historico]
        assert lida.historico[-1].estado_novo is E.FINALIZADO

    def test_politica_de_fila_gravada_e_usada_na_ordenacao(self, fabrica):
        from app.domain.fila import PoliticaFila

        t = montar_terminal()
        comum = t.chegar(C.COMUM, minutos=0)
        t.chegar(C.FRAGIL, minutos=0)
        gravar_terminal(fabrica, t)
        with fabrica() as uow:
            uow.politica_fila.definir(
                PoliticaFila(pesos={C.COMUM: 500, C.FRAGIL: 1}, bonus_por_minuto=1.0),
                T0,
            )
            uow.commit()
        with fabrica() as uow:
            recursos = uow.recursos.carregar()
            servico = ServicoDominioTerminal(recursos, uow.politica_fila.vigente())
            fila = servico.ordenar_fila(
                uow.operacoes.listar_por_estados([E.AGUARDANDO_ENTRADA]), T0
            )
        assert [i.operacao.id for i in fila][0] == comum.id  # com a política padrão seria frágil
