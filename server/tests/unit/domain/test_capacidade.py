"""RF10 · capacidade do terminal no domínio: acrescentar e desativar vagas, docas e equipamentos."""

from __future__ import annotations

import pytest

from app.domain.erros import ErroDeDominio, ErroDePermissao, ErroDeValidacao
from app.domain.permissoes import (
    POLITICA_VIGENTE,
    ServicoComControleDeFuncao,
)
from app.domain.recursos import MAXIMO_ATIVOS_POR_TIPO, MAXIMO_POR_PEDIDO
from app.domain.tipos import (
    CategoriaEquipamento as Cat,
)
from app.domain.tipos import (
    EstadoRecurso,
    FuncaoFuncionario,
    TipoOperacao,
    TipoRecurso,
)
from tests.unit.domain.fabrica import DESCARGA, montar_terminal, uid


@pytest.fixture
def t():
    return montar_terminal()


class TestCapacidadeAtual:
    def test_conta_so_o_que_existe_por_grupo_e_situacao(self, t):
        c = t.recursos.capacidade()
        assert (c.vagas.total, c.vagas.livres, c.vagas.ocupados, c.vagas.em_manutencao) == (
            3,
            3,
            0,
            0,
        )
        assert c.docas.total == 3
        # os equipamentos do cenário de teste não têm categoria
        assert (c.empilhadeiras.total, c.guindastes.total, c.outros_equipamentos.total) == (0, 0, 2)

    def test_ocupado_e_em_manutencao_aparecem_separados_de_livres(self, t):
        op = t.chegar()
        t.recursos.obter_vaga(uid(11)).ocupar(op.id)
        t.recursos.obter_vaga(uid(12)).alterar_manutencao(True)
        c = t.recursos.capacidade()
        assert (c.vagas.ocupados, c.vagas.em_manutencao, c.vagas.livres) == (1, 1, 1)
        assert c.vagas.total == c.vagas.livres + c.vagas.ocupados + c.vagas.em_manutencao

    def test_recurso_livre_em_area_interditada_nao_conta_como_livre(self, t):
        t.recursos.alterar_interdicao(uid(2), True, "Vazamento")  # Câmara fria: V-02 e D-02
        c = t.recursos.capacidade()
        assert (c.vagas.total, c.vagas.livres, c.vagas.interditados) == (3, 2, 1)
        assert (c.docas.total, c.docas.livres, c.docas.interditados) == (3, 2, 1)
        for grupo in (c.vagas, c.docas):
            assert grupo.total == (
                grupo.livres + grupo.ocupados + grupo.em_manutencao + grupo.interditados
            )
        # equipamento não tem área: nunca é interditado
        assert c.outros_equipamentos.interditados == 0
        assert c.outros_equipamentos.livres == c.outros_equipamentos.total == 2

    def test_reabrir_a_area_devolve_os_recursos_aos_livres(self, t):
        t.recursos.alterar_interdicao(uid(2), True, "Vazamento")
        t.recursos.alterar_interdicao(uid(2), False)
        c = t.recursos.capacidade()
        assert (c.vagas.livres, c.vagas.interditados) == (3, 0)
        assert (c.docas.livres, c.docas.interditados) == (3, 0)

    def test_cada_recurso_cai_em_uma_so_situacao(self, t):
        """Em manutenção numa área interditada conta como manutenção, não como interditado."""
        op = t.chegar()
        t.recursos.obter_vaga(uid(11)).ocupar(op.id)  # V-01 ocupada (Pátio A, aberta)
        t.recursos.obter_vaga(uid(12)).alterar_manutencao(True)  # V-02 em manutenção
        t.recursos.alterar_interdicao(uid(2), True, "Vazamento")  # Câmara fria interditada
        t.recursos.alterar_interdicao(uid(3), True, "Obra")  # Perigosos interditada: V-03 livre
        v = t.recursos.capacidade().vagas
        assert (v.ocupados, v.em_manutencao, v.interditados, v.livres) == (1, 1, 1, 0)
        assert v.total == v.livres + v.ocupados + v.em_manutencao + v.interditados == 3

    def test_equipamento_sem_categoria_fecha_a_soma(self, t):
        t.servico.adicionar_equipamentos(Cat.GUINDASTE, 1, t.administrador, t.ctx())
        c = t.recursos.capacidade()
        total = c.empilhadeiras.total + c.guindastes.total + c.outros_equipamentos.total
        assert total == len(t.recursos.equipamentos) == 3


class TestAcrescentar:
    def test_vagas_novas_seguem_a_numeracao_e_ficam_na_area_pedida(self, t):
        novas = t.servico.adicionar_vagas(uid(2), 2, t.administrador, t.ctx())
        assert [v.codigo for v in novas] == ["V-04", "V-05"]
        assert all(v.area.id == uid(2) and v.estado is EstadoRecurso.LIVRE for v in novas)
        assert len(t.recursos.vagas) == 5

    def test_docas_novas_aceitam_tipo_ou_ambos(self, t):
        a, b = t.servico.adicionar_docas(uid(1), 1, t.administrador, t.ctx(), DESCARGA) + (
            t.servico.adicionar_docas(uid(1), 1, t.administrador, t.ctx())
        )
        assert (a.codigo, a.tipo, b.codigo, b.tipo) == ("D-04", DESCARGA, "D-05", None)

    def test_equipamentos_por_categoria_com_nome_gerado_e_atributos(self, t):
        novos = t.servico.adicionar_equipamentos(
            Cat.EMPILHADEIRA,
            2,
            t.administrador,
            t.ctx(),
            frozenset({TipoOperacao.CARGA}),
            aceita_carga_fragil=True,
        )
        # há "Empilhadeira 1" e "2" sem categoria: a numeração continua depois delas
        assert [e.nome for e in novos] == ["Empilhadeira 3", "Empilhadeira 4"]
        assert all(
            e.categoria is Cat.EMPILHADEIRA
            and e.tipos_compativeis == {TipoOperacao.CARGA}
            and e.aceita_carga_fragil
            for e in novos
        )
        guindaste = t.servico.adicionar_equipamentos(Cat.GUINDASTE, 1, t.administrador, t.ctx())
        assert guindaste[0].nome == "Guindaste 1"
        assert guindaste[0].tipos_compativeis == {TipoOperacao.CARGA, TipoOperacao.DESCARGA}

    def test_ids_sao_novos_e_unicos(self, t):
        novas = t.servico.adicionar_vagas(uid(1), 3, t.administrador, t.ctx())
        ids = {v.id for v in t.recursos.vagas}
        assert len(ids) == len(t.recursos.vagas) and {v.id for v in novas} <= ids

    @pytest.mark.parametrize("quantidade", [0, -1, MAXIMO_POR_PEDIDO + 1, 2.5, "3", True, None])
    def test_quantidade_invalida_e_recusada_sem_alterar_nada(self, t, quantidade):
        antes = len(t.recursos.vagas)
        with pytest.raises(ErroDeValidacao):
            t.servico.adicionar_vagas(uid(1), quantidade, t.administrador, t.ctx())
        assert len(t.recursos.vagas) == antes

    def test_area_inexistente_e_recusada(self, t):
        with pytest.raises(ErroDeDominio):
            t.servico.adicionar_vagas(uid(999), 1, t.administrador, t.ctx())

    def test_categoria_e_tipo_invalidos_sao_recusados(self, t):
        with pytest.raises(ErroDeValidacao):
            t.servico.adicionar_equipamentos("empilhadeira", 1, t.administrador, t.ctx())
        with pytest.raises(ErroDeValidacao):
            t.servico.adicionar_equipamentos(
                Cat.GUINDASTE, 1, t.administrador, t.ctx(), frozenset()
            )
        with pytest.raises(ErroDeValidacao):
            t.servico.adicionar_docas(uid(1), 1, t.administrador, t.ctx(), "descarga")

    def test_limite_de_recursos_ativos_por_tipo(self, t):
        t.servico.adicionar_vagas(uid(1), MAXIMO_POR_PEDIDO, t.administrador, t.ctx())
        while len(t.recursos.vagas) + MAXIMO_POR_PEDIDO <= MAXIMO_ATIVOS_POR_TIPO:
            t.servico.adicionar_vagas(uid(1), MAXIMO_POR_PEDIDO, t.administrador, t.ctx())
        faltam = MAXIMO_ATIVOS_POR_TIPO - len(t.recursos.vagas)
        if faltam:
            t.servico.adicionar_vagas(uid(1), faltam, t.administrador, t.ctx())
        assert len(t.recursos.vagas) == MAXIMO_ATIVOS_POR_TIPO
        with pytest.raises(ErroDeDominio, match="comporta até"):
            t.servico.adicionar_vagas(uid(1), 1, t.administrador, t.ctx())


class TestDesativar:
    def test_recurso_livre_sai_da_operacao_e_o_codigo_nao_e_reaproveitado(self, t):
        t.servico.desativar_recurso(TipoRecurso.VAGA, uid(13), t.administrador)  # V-03
        assert [v.codigo for v in t.recursos.vagas] == ["V-01", "V-02"]
        assert [d.id for d in t.recursos.desativados] == [uid(13)]
        nova = t.servico.adicionar_vagas(uid(1), 1, t.administrador, t.ctx())[0]
        assert nova.codigo == "V-04"  # nunca volta a ser V-03: o histórico ainda cita a antiga

    def test_numeracao_continua_apos_desativar_a_ultima(self, t):
        t.servico.desativar_recurso(TipoRecurso.DOCA, uid(23), t.administrador)  # D-03
        nova = t.servico.adicionar_docas(uid(1), 1, t.administrador, t.ctx())[0]
        assert nova.codigo == "D-04"

    def test_nao_desativa_recurso_ocupado(self, t):
        op = t.chegar()
        t.recursos.obter_vaga(uid(11)).ocupar(op.id)
        with pytest.raises(ErroDeDominio, match="ocupad"):
            t.servico.desativar_recurso(TipoRecurso.VAGA, uid(11), t.administrador)
        assert len(t.recursos.vagas) == 3 and not t.recursos.desativados

    @pytest.mark.parametrize(
        ("tipo", "id_"),
        [(TipoRecurso.VAGA, 11), (TipoRecurso.DOCA, 21), (TipoRecurso.EQUIPAMENTO, 31)],
    )
    def test_nao_desativa_recurso_em_manutencao(self, t, tipo, id_):
        t.servico.alterar_manutencao(tipo, uid(id_), True, t.supervisor)
        with pytest.raises(ErroDeDominio, match="manuten"):
            t.servico.desativar_recurso(tipo, uid(id_), t.administrador)
        assert not t.recursos.desativados

    def test_nao_desativa_vaga_ou_doca_de_area_interditada(self, t):
        t.servico.alterar_interdicao(uid(2), True, t.supervisor, "Vazamento de amônia")
        for tipo, id_ in ((TipoRecurso.VAGA, 12), (TipoRecurso.DOCA, 22)):
            with pytest.raises(ErroDeDominio, match="interditada"):
                t.servico.desativar_recurso(tipo, uid(id_), t.administrador)
        assert not t.recursos.desativados

    def test_area_nao_pode_ser_desativada(self, t):
        with pytest.raises(ErroDeValidacao):
            t.servico.desativar_recurso(TipoRecurso.AREA, uid(1), t.administrador)

    def test_recurso_inexistente_e_recusado(self, t):
        with pytest.raises(ErroDeDominio):
            t.servico.desativar_recurso(TipoRecurso.VAGA, uid(777), t.administrador)

    def test_equipamento_desativado_deixa_de_contar_na_capacidade(self, t):
        t.servico.desativar_recurso(TipoRecurso.EQUIPAMENTO, uid(32), t.administrador)
        assert t.recursos.capacidade().outros_equipamentos.total == 1


class TestPermissao:
    @pytest.mark.parametrize("funcao", [f for f in FuncaoFuncionario if f.name != "ADMINISTRADOR"])
    def test_so_a_administracao_altera_a_capacidade(self, t, funcao):
        from app.domain.cadastro import Funcionario

        quem = Funcionario(uid(900), "Fulano", funcao)
        protegido = ServicoComControleDeFuncao(t.servico, POLITICA_VIGENTE)
        chamadas = (
            lambda: protegido.adicionar_vagas(uid(1), 1, quem, t.ctx()),
            lambda: protegido.adicionar_docas(uid(1), 1, quem, t.ctx()),
            lambda: protegido.adicionar_equipamentos(Cat.GUINDASTE, 1, quem, t.ctx()),
            lambda: protegido.desativar_recurso(TipoRecurso.VAGA, uid(13), quem),
        )
        for chamada in chamadas:
            with pytest.raises(ErroDePermissao):
                chamada()
        assert len(t.recursos.vagas) == 3 and len(t.recursos.docas) == 3
        assert len(t.recursos.equipamentos) == 2

    def test_administrador_ativo_consegue(self, t):
        protegido = ServicoComControleDeFuncao(t.servico, POLITICA_VIGENTE)
        assert protegido.adicionar_vagas(uid(1), 1, t.administrador, t.ctx())

    def test_administrador_inativo_e_recusado(self, t):
        from app.domain.cadastro import Funcionario

        inativo = Funcionario(uid(901), "Zé", FuncaoFuncionario.ADMINISTRADOR, ativo=False)
        protegido = ServicoComControleDeFuncao(t.servico, POLITICA_VIGENTE)
        with pytest.raises(ErroDePermissao):
            protegido.adicionar_vagas(uid(1), 1, inativo, t.ctx())
