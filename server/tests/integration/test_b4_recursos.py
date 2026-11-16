"""Repositório de recursos: reconstrução da ocupação a partir das alocações e gravação por
diferença. As linhas de partida são criadas direto no banco (``Cenario``), para a leitura não
depender da gravação que também está sendo testada."""

from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.application.erros import (
    DadosInconsistentes,
    ErroDeUso,
    RecursoEmManutencao,
    ReferenciaInexistente,
)
from app.domain.erros import ErroDeValidacao
from app.domain.recursos import Area, Doca, Equipamento, Recursos, Vaga
from app.domain.tipos import EstadoRecurso as R
from app.domain.tipos import TipoOperacao
from tests.integration.apoio_b4 import T0, consultar
from tests.unit.domain.fabrica import corromper

INSTANTE = T0 + timedelta(hours=2)
_XMIN_DAS_LINHAS = (
    "SELECT 'a', xmin::text FROM alocacao UNION ALL SELECT 'v', xmin::text FROM vaga"
    " UNION ALL SELECT 'd', xmin::text FROM doca UNION ALL SELECT 'r', xmin::text FROM area"
)


class TestReconstrucao:
    def test_banco_vazio_gera_recursos_vazios(self, fabrica):
        with fabrica() as uow:
            assert uow.recursos.carregar() == Recursos()

    def test_livre_e_disponivel_sao_os_estados_de_quem_nao_esta_em_uso(self, fabrica, c, sessao):
        c.vaga()
        c.doca()
        c.equipamento()
        sessao.commit()
        with fabrica() as uow:
            r = uow.recursos.carregar()
        assert r.vagas[0].estado is R.LIVRE and r.vagas[0].operacao_id is None
        assert r.docas[0].estado is R.LIVRE
        assert r.equipamentos[0].estado is R.DISPONIVEL  # equipamento nunca é "LIVRE"

    def test_alocacao_aberta_ocupa_com_a_operacao_da_alocacao(self, fabrica, c, sessao):
        op = c.operacao()
        v, d, e = c.vaga(), c.doca(), c.equipamento()
        c.alocar(op, vaga_id=v.id)
        c.alocar(op, doca_id=d.id)
        c.alocar(op, equipamento_id=e.id)
        sessao.commit()
        with fabrica() as uow:
            r = uow.recursos.carregar()
        for recurso in (r.vagas[0], r.docas[0], r.equipamentos[0]):
            assert recurso.estado is R.OCUPADO and recurso.operacao_id == op.id
        assert r.vaga_da(op.id).id == v.id
        assert r.doca_da(op.id).id == d.id
        assert r.equipamento_da(op.id).id == e.id

    def test_alocacao_encerrada_nao_ocupa_mas_continua_no_banco(self, fabrica, c, sessao):
        op = c.operacao()
        d = c.doca()
        aloc = c.alocar(op, doca_id=d.id)
        aloc.liberada_em = T0 + timedelta(hours=1)
        sessao.commit()
        with fabrica() as uow:
            r = uow.recursos.carregar()
        assert r.docas[0].estado is R.LIVRE and r.docas[0].operacao_id is None
        assert r.doca_da(op.id) is None
        assert consultar(sessao.get_bind(), "SELECT count(*) FROM alocacao") == [(1,)]

    def test_recurso_reocupado_depois_de_liberado_enxerga_so_a_alocacao_aberta(
        self, fabrica, c, sessao
    ):
        antiga, atual = c.operacao(), c.operacao()
        d = c.doca()
        a1 = c.alocar(antiga, doca_id=d.id)
        a1.liberada_em = T0 + timedelta(hours=1)
        sessao.flush()
        c.alocar(atual, doca_id=d.id)
        sessao.commit()
        with fabrica() as uow:
            r = uow.recursos.carregar()
        assert r.docas[0].operacao_id == atual.id

    def test_manutencao_vira_em_manutencao_em_qualquer_tipo(self, fabrica, c, sessao):
        c.vaga(em_manutencao=True)
        c.doca(em_manutencao=True)
        c.equipamento(em_manutencao=True)
        sessao.commit()
        with fabrica() as uow:
            r = uow.recursos.carregar()
        assert r.vagas[0].estado is R.EM_MANUTENCAO
        assert r.docas[0].estado is R.EM_MANUTENCAO
        assert r.equipamentos[0].estado is R.EM_MANUTENCAO
        assert all(x.operacao_id is None for x in (r.vagas[0], r.docas[0], r.equipamentos[0]))

    def test_operacao_aguardando_recurso_so_tem_a_vaga(self, fabrica, c, sessao):
        """Interrompida/aguardando: mantém a vaga e não tem doca nem equipamento."""
        op = c.operacao()
        v, d, e = c.vaga(), c.doca(), c.equipamento()
        c.alocar(op, vaga_id=v.id)
        sessao.commit()
        with fabrica() as uow:
            r = uow.recursos.carregar()
        assert r.vaga_da(op.id) is not None
        assert r.doca_da(op.id) is None and r.equipamento_da(op.id) is None
        assert r.obter_doca(d.id).estado is R.LIVRE
        assert r.obter_equipamento(e.id).estado is R.DISPONIVEL

    def test_atributos_de_cadastro(self, fabrica, c, sessao):
        a = c.area(
            nome="Câmara fria",
            refrigerada=True,
            autorizada_carga_perigosa=True,
            interditada=True,
            motivo_interdicao="Vazamento",
        )
        c.doca(area_id=a.id, tipo=TipoOperacao.CARGA)
        c.doca(area_id=a.id)  # sem tipo: aceita carga e descarga
        c.equipamento(tipos_compativeis=[TipoOperacao.DESCARGA], aceita_carga_fragil=True)
        sessao.commit()
        with fabrica() as uow:
            r = uow.recursos.carregar()
        area = next(x for x in r.areas if x.nome == "Câmara fria")
        assert area == Area.reconstituir(
            id=area.id,
            nome="Câmara fria",
            refrigerada=True,
            autorizada_carga_perigosa=True,
            interditada=True,
            motivo_interdicao="Vazamento",
        )
        assert sorted(d.tipo is None for d in r.docas) == [False, True]
        (equip,) = r.equipamentos
        assert equip.tipos_compativeis == frozenset({TipoOperacao.DESCARGA})
        assert equip.aceita_carga_fragil is True

    def test_vaga_e_doca_apontam_para_a_mesma_area_do_conjunto(self, fabrica, c, sessao):
        a = c.area(nome="Pátio X")
        c.vaga(area_id=a.id)
        c.doca(area_id=a.id)
        sessao.commit()
        with fabrica() as uow:
            r = uow.recursos.carregar()
        area = next(x for x in r.areas if x.id == a.id)
        assert r.vagas[0].area is area and r.docas[0].area is area

    def test_ordem_e_deterministica_e_independe_do_idioma_do_banco(self, fabrica, c, sessao):
        for codigo in ("B-2", "A-10", "A-1", "a-0"):
            c.vaga(codigo=codigo)
        sessao.commit()
        with fabrica() as uow:
            r = uow.recursos.carregar()
        assert [v.codigo for v in r.vagas] == ["A-1", "A-10", "B-2", "a-0"]

    def test_ocupado_e_em_manutencao_ao_mesmo_tempo_e_dado_inconsistente(self, fabrica, c, sessao):
        d = c.doca()
        c.alocar(c.operacao(), doca_id=d.id)
        sessao.commit()
        # Só com os gatilhos desligados (papel de réplica) alguém consegue gravar isto.
        sessao.execute(text("SET LOCAL session_replication_role = replica"))
        sessao.execute(text("UPDATE doca SET em_manutencao = true"))
        sessao.commit()
        with fabrica() as uow, pytest.raises(DadosInconsistentes):
            uow.recursos.carregar()


class TestGravacao:
    @staticmethod
    def _preparar(c, sessao):
        op = c.operacao()
        v, d, e = c.vaga(), c.doca(), c.equipamento()
        sessao.commit()
        return op, v, d, e

    def test_ocupar_abre_alocacao_com_o_instante_informado(self, fabrica, c, sessao, engine):
        op, v, d, e = self._preparar(c, sessao)
        with fabrica() as uow:
            r = uow.recursos.carregar()
            r.obter_vaga(v.id).ocupar(op.id)
            r.obter_equipamento(e.id).ocupar(op.id)
            uow.recursos.salvar(r, INSTANTE)
            uow.commit()
        linhas = consultar(
            engine,
            "SELECT operacao_id, vaga_id, doca_id, equipamento_id, alocada_em, liberada_em"
            " FROM alocacao ORDER BY vaga_id NULLS LAST",
        )
        assert len(linhas) == 2
        assert {(x[0], x[1], x[2], x[3]) for x in linhas} == {
            (op.id, v.id, None, None),
            (op.id, None, None, e.id),
        }
        assert all(x[4] == INSTANTE and x[5] is None for x in linhas)
        with fabrica() as uow:
            r = uow.recursos.carregar()
        assert r.obter_vaga(v.id).estado is R.OCUPADO
        assert r.obter_doca(d.id).estado is R.LIVRE

    def test_liberar_encerra_a_alocacao_e_a_mantem_como_historico(self, fabrica, c, sessao, engine):
        op = c.operacao()
        d = c.doca()
        c.alocar(op, doca_id=d.id)
        sessao.commit()
        with fabrica() as uow:
            r = uow.recursos.carregar()
            r.obter_doca(d.id).liberar()
            uow.recursos.salvar(r, INSTANTE)
            uow.commit()
        assert consultar(engine, "SELECT doca_id, alocada_em, liberada_em FROM alocacao") == [
            (d.id, T0 + timedelta(minutes=10), INSTANTE)
        ]
        with fabrica() as uow:
            assert uow.recursos.carregar().docas[0].estado is R.LIVRE

    def test_ocupar_e_liberar_na_mesma_unidade_deixa_uma_alocacao_encerrada(
        self, fabrica, c, sessao, engine
    ):
        op, v, _, _ = self._preparar(c, sessao)
        with fabrica() as uow:
            r = uow.recursos.carregar()
            vaga = r.obter_vaga(v.id)
            vaga.ocupar(op.id)
            uow.recursos.salvar(r, INSTANTE)
            vaga.liberar()
            uow.recursos.salvar(r, INSTANTE + timedelta(minutes=5))
            uow.commit()
        assert consultar(engine, "SELECT alocada_em, liberada_em FROM alocacao") == [
            (INSTANTE, INSTANTE + timedelta(minutes=5))
        ]

    def test_equipamento_quebrado_encerra_a_alocacao_e_entra_em_manutencao(
        self, fabrica, c, sessao, engine
    ):
        op = c.operacao()
        e = c.equipamento()
        c.alocar(op, equipamento_id=e.id)
        sessao.commit()
        with fabrica() as uow:
            r = uow.recursos.carregar()
            r.liberar_da_operacao(op.id, equipamento_em_manutencao=True)
            uow.recursos.salvar(r, INSTANTE)
            uow.commit()
        assert consultar(engine, "SELECT liberada_em FROM alocacao") == [(INSTANTE,)]
        assert consultar(engine, "SELECT em_manutencao FROM equipamento") == [(True,)]
        with fabrica() as uow:
            assert uow.recursos.carregar().equipamentos[0].estado is R.EM_MANUTENCAO

    def test_trocar_de_operacao_fecha_a_antiga_e_abre_a_nova(self, fabrica, c, sessao, engine):
        antiga, nova = c.operacao(), c.operacao()
        d = c.doca()
        c.alocar(antiga, doca_id=d.id)
        sessao.commit()
        with fabrica() as uow:
            r = uow.recursos.carregar()
            doca = r.obter_doca(d.id)
            doca.liberar()
            doca.ocupar(nova.id)  # continua OCUPADO, mas por outra operação
            uow.recursos.salvar(r, INSTANTE)
            uow.commit()
        linhas = consultar(
            engine, "SELECT operacao_id, liberada_em FROM alocacao ORDER BY alocada_em"
        )
        assert linhas == [(antiga.id, INSTANTE), (nova.id, None)]

    def test_entrar_e_sair_de_manutencao(self, fabrica, c, sessao, engine):
        _, v, d, e = self._preparar(c, sessao)
        with fabrica() as uow:
            r = uow.recursos.carregar()
            r.alterar_manutencao(_tipo("vaga"), v.id, True)
            r.alterar_manutencao(_tipo("equipment"), e.id, True)
            uow.recursos.salvar(r, INSTANTE)
            uow.commit()
        assert consultar(engine, "SELECT em_manutencao FROM vaga") == [(True,)]
        assert consultar(engine, "SELECT em_manutencao FROM equipamento") == [(True,)]
        assert consultar(engine, "SELECT em_manutencao FROM doca") == [(False,)]
        with fabrica() as uow:
            r = uow.recursos.carregar()
            r.alterar_manutencao(_tipo("vaga"), v.id, False)
            uow.recursos.salvar(r, INSTANTE)
            uow.commit()
        assert consultar(engine, "SELECT em_manutencao FROM vaga") == [(False,)]

    def test_interdicao_com_motivo_e_remocao(self, fabrica, c, sessao, engine):
        a = c.area(nome="Pátio B")
        sessao.commit()
        with fabrica() as uow:
            r = uow.recursos.carregar()
            r.alterar_interdicao(a.id, True, "Alagamento")
            uow.recursos.salvar(r, INSTANTE)
            uow.commit()
        assert consultar(
            engine, "SELECT interditada, motivo_interdicao FROM area WHERE id = :i", i=a.id
        ) == [(True, "Alagamento")]
        with fabrica() as uow:
            r = uow.recursos.carregar()
            assert r.obter_area(a.id).motivo_interdicao == "Alagamento"
            r.alterar_interdicao(a.id, False)
            uow.recursos.salvar(r, INSTANTE)
            uow.commit()
        assert consultar(
            engine, "SELECT interditada, motivo_interdicao FROM area WHERE id = :i", i=a.id
        ) == [(False, None)]

    def test_recursos_novos_sao_inseridos(self, fabrica, engine):
        area = Area(uuid4(), "Nova área", refrigerada=True)
        vaga, doca = (
            Vaga(uuid4(), "N-1", area),
            Doca(uuid4(), "ND-1", area, tipo=TipoOperacao.CARGA),
        )
        equip = Equipamento(uuid4(), "Ponte rolante", frozenset({TipoOperacao.CARGA}))
        em_manut = Vaga(uuid4(), "N-2", area)
        em_manut.alterar_manutencao(True)
        with fabrica() as uow:
            r = uow.recursos.carregar()
            r.areas.append(area)
            r.vagas.extend([vaga, em_manut])
            r.docas.append(doca)
            r.equipamentos.append(equip)
            uow.recursos.salvar(r, INSTANTE)
            uow.commit()
        with fabrica() as uow:
            r = uow.recursos.carregar()
        assert r.obter_area(area.id) == area
        assert r.obter_doca(doca.id) == doca
        assert r.obter_equipamento(equip.id) == equip
        assert r.obter_vaga(em_manut.id).estado is R.EM_MANUTENCAO
        assert consultar(engine, "SELECT count(*) FROM alocacao") == [(0,)]

    def test_salvar_sem_mudancas_nao_escreve_nada(self, fabrica, c, sessao, engine):
        op = c.operacao()
        v = c.vaga()
        c.alocar(op, vaga_id=v.id)
        c.doca(em_manutencao=True)
        sessao.commit()
        antes = consultar(
            engine,
            _XMIN_DAS_LINHAS,
        )
        with fabrica() as uow:
            r = uow.recursos.carregar()
            uow.recursos.salvar(r, INSTANTE)
            uow.commit()
        depois = consultar(
            engine,
            _XMIN_DAS_LINHAS,
        )
        assert sorted(antes) == sorted(depois)

    def test_instante_sem_fuso_e_recusado_e_nada_muda(self, fabrica, c, sessao, engine):
        op, v, _, _ = self._preparar(c, sessao)
        with fabrica() as uow:
            r = uow.recursos.carregar()
            r.obter_vaga(v.id).ocupar(op.id)
            with pytest.raises(ErroDeValidacao):
                uow.recursos.salvar(r, T0.replace(tzinfo=None))
        assert consultar(engine, "SELECT count(*) FROM alocacao") == [(0,)]

    def test_recurso_que_entrou_em_manutencao_por_outra_transacao_nao_e_alocado(
        self, fabrica, c, sessao, engine
    ):
        """A leitura estava velha: o banco recusa e o erro é o do negócio, não um SQL cru."""
        op, v, _, _ = self._preparar(c, sessao)
        with fabrica() as lenta:
            r = lenta.recursos.carregar()
            with fabrica() as rapida:
                rr = rapida.recursos.carregar()
                rr.alterar_manutencao(_tipo("vaga"), v.id, True)
                rapida.recursos.salvar(rr, INSTANTE)
                rapida.commit()
            r.obter_vaga(v.id).ocupar(op.id)
            with pytest.raises(RecursoEmManutencao) as info:
                lenta.recursos.salvar(r, INSTANTE)
        assert "gatilho" not in str(info.value) and "trg_" not in str(info.value)
        assert consultar(engine, "SELECT count(*) FROM alocacao") == [(0,)]

    def test_operacao_inexistente_na_alocacao_vira_referencia_inexistente(self, fabrica, c, sessao):
        _, v, _, _ = self._preparar(c, sessao)
        with fabrica() as uow:
            r = uow.recursos.carregar()
            r.obter_vaga(v.id).ocupar(uuid4())
            with pytest.raises(ReferenciaInexistente):
                uow.recursos.salvar(r, INSTANTE)


class TestUsoIncorreto:
    def test_salvar_recursos_que_nao_vieram_do_repositorio(self, fabrica):
        with fabrica() as uow, pytest.raises(ErroDeUso):
            uow.recursos.salvar(Recursos(), INSTANTE)

    def test_nada_e_apagado(self, fabrica, c, sessao):
        c.vaga()
        c.area()
        sessao.commit()
        with fabrica() as uow:
            r = uow.recursos.carregar()
            r.vagas.clear()
            with pytest.raises(ErroDeUso, match="nunca são apagados"):
                uow.recursos.salvar(r, INSTANTE)

    def test_area_nao_e_apagada(self, fabrica, c, sessao):
        sessao.commit()
        with fabrica() as uow:
            r = uow.recursos.carregar()
            r.areas.clear()
            with pytest.raises(ErroDeUso, match="nunca são apagados"):
                uow.recursos.salvar(r, INSTANTE)

    def test_editar_cadastro_de_recurso_existente_nao_e_suportado(self, fabrica, c, sessao):
        c.vaga(codigo="V-01")
        sessao.commit()
        with fabrica() as uow:
            r = uow.recursos.carregar()
            r.vagas[0].codigo = "V-99"
            with pytest.raises(ErroDeUso, match="não faz parte desta etapa"):
                uow.recursos.salvar(r, INSTANTE)

    def test_recurso_ocupado_sem_operacao_e_incoerente(self, fabrica, c, sessao):
        c.vaga()
        sessao.commit()
        with fabrica() as uow:
            r = uow.recursos.carregar()
            corromper(r.vagas[0], estado=R.OCUPADO)
            with pytest.raises(ErroDeUso):
                uow.recursos.salvar(r, INSTANTE)

    def test_bloqueio_precisa_ser_pedido_na_primeira_leitura(self, fabrica):
        with fabrica() as uow:
            uow.recursos.carregar()
            with pytest.raises(ErroDeUso, match="primeira leitura"):
                uow.recursos.carregar(bloquear=True)

    def test_ler_de_novo_devolve_o_mesmo_objeto(self, fabrica):
        with fabrica() as uow:
            assert uow.recursos.carregar() is uow.recursos.carregar()


def _tipo(valor: str):
    from app.domain.tipos import TipoRecurso

    return TipoRecurso(valor)
