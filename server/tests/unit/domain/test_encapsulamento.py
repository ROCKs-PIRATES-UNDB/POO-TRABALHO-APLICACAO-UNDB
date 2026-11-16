"""A-01: o estado de ``Operacao``, ``Area``, ``Vaga``, ``Doca`` e ``Equipamento`` só muda por
métodos que validam; dados vindos do banco entram por ``reconstituir``, que recusa o impossível."""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

import pytest

from app.domain.erros import ErroDeDominio, ErroDeValidacao
from app.domain.operacao import Operacao
from app.domain.recursos import Area, Doca, Equipamento, Vaga
from app.domain.tipos import EstadoCaminhao as E
from app.domain.tipos import EstadoRecurso as R
from app.domain.tipos import TipoOperacao
from tests.unit.domain.fabrica import T0, uid

OP = uid(900)


# --- somente leitura -------------------------------------------------------------------------
@pytest.mark.parametrize("campo", ["estado", "operacao_id"])
def test_estado_de_recurso_nao_se_atribui(t, campo):
    for recurso in (t.vaga_comum, t.doca_comum, t.equip_geral):
        with pytest.raises(AttributeError):
            setattr(recurso, campo, None)


@pytest.mark.parametrize("campo", ["interditada", "motivo_interdicao"])
def test_interdicao_de_area_nao_se_atribui(t, campo):
    with pytest.raises(AttributeError):
        setattr(t.area_comum, campo, True)


@pytest.mark.parametrize(
    "campo",
    [
        "estado",
        "documentacao_regular",
        "responsavel_id",
        "iniciada_em",
        "finalizada_em",
        "cancelada",
        "motivo_cancelamento",
        "tempo_operado",
        "trecho_iniciado_em",
        "historico",
        "inspecoes",
        "ocorrencias",
        "interrupcoes",
    ],
)
def test_estado_da_operacao_nao_se_atribui(t, campo):
    operacao = t.chegar()
    with pytest.raises(AttributeError):
        setattr(operacao, campo, None)


def test_atribuir_estado_nao_pula_a_regra_do_fluxo(t):
    """O caso que a revisão executou: ``op.estado = FINALIZADO`` era aceito sem validar nada."""
    operacao = t.chegar()
    with pytest.raises(AttributeError):
        operacao.estado = E.FINALIZADO
    assert operacao.estado is E.AGUARDANDO_ENTRADA


def test_colecoes_da_operacao_sao_copias_somente_leitura(t):
    operacao = t.chegar()
    assert isinstance(operacao.historico, tuple)
    with pytest.raises(AttributeError):
        operacao.historico.append(None)  # type: ignore[attr-defined]
    assert len(operacao.historico) == 1


def test_operacao_nova_nasce_na_etapa_que_o_fluxo_define(t):
    assert t.chegar(documentacao_regular=False).estado is E.AGUARDANDO_DOCUMENTACAO
    assert t.chegar(exige_inspecao=True).estado is E.AGUARDANDO_INSPECAO
    assert t.chegar().estado is E.AGUARDANDO_ENTRADA


def test_construtor_da_operacao_nao_aceita_estado(t):
    modelo = t.chegar()
    with pytest.raises(TypeError):
        Operacao(  # type: ignore[call-arg]
            id=uid(901),
            caminhao=modelo.caminhao,
            motorista=modelo.motorista,
            carga=modelo.carga,
            tipo=modelo.tipo,
            chegada_em=T0,
            estado=E.EM_OPERACAO,
            documentacao_regular=True,
        )


def test_construtor_da_operacao_recusa_tipo_invalido(t):
    modelo = t.chegar()
    with pytest.raises(ErroDeValidacao):
        Operacao(
            uid(902),
            modelo.caminhao,
            modelo.motorista,
            modelo.carga,
            "CARGA",  # type: ignore[arg-type]
            T0,
            True,
        )


def test_construtor_de_recurso_nao_aceita_estado(t):
    with pytest.raises(TypeError):
        Vaga(uid(903), "X", t.area_comum, estado=R.OCUPADO)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        Equipamento(uid(904), "X", operacao_id=OP)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        Area(uid(905), "X", interditada=True)  # type: ignore[call-arg]


# --- recursos: reconstituir ------------------------------------------------------------------
class TestReconstituirRecurso:
    def test_aceita_os_estados_possiveis(self, t):
        area = t.area_comum
        ocupada = Vaga.reconstituir(
            id=uid(910), codigo="X", area=area, estado=R.OCUPADO, operacao_id=OP
        )
        assert ocupada.estado is R.OCUPADO and ocupada.operacao_id == OP
        manutencao = Doca.reconstituir(id=uid(911), codigo="Y", area=area, estado=R.EM_MANUTENCAO)
        assert manutencao.estado is R.EM_MANUTENCAO and manutencao.operacao_id is None
        livre = Equipamento.reconstituir(id=uid(912), nome="Z")
        assert livre.estado is R.DISPONIVEL and livre.livre

    def test_reconstituido_e_igual_ao_obtido_pelas_acoes(self, t):
        area = t.area_comum
        por_acoes = Vaga(uid(913), "V", area)
        por_acoes.ocupar(OP)
        lida = Vaga.reconstituir(
            id=uid(913), codigo="V", area=area, estado=R.OCUPADO, operacao_id=OP
        )
        assert lida == por_acoes

    @pytest.mark.parametrize("tipo", [Vaga, Doca])
    def test_ocupado_exige_a_operacao(self, t, tipo):
        with pytest.raises(ErroDeValidacao, match="operação"):
            tipo.reconstituir(
                id=uid(914), codigo="X", area=t.area_comum, estado=R.OCUPADO, operacao_id=None
            )

    @pytest.mark.parametrize("estado", [R.LIVRE, R.EM_MANUTENCAO])
    def test_so_o_ocupado_tem_operacao(self, t, estado):
        with pytest.raises(ErroDeValidacao, match="ocupado"):
            Vaga.reconstituir(
                id=uid(915), codigo="X", area=t.area_comum, estado=estado, operacao_id=OP
            )

    def test_estado_livre_depende_do_tipo_de_recurso(self, t):
        with pytest.raises(ErroDeValidacao, match="não existe"):
            Equipamento.reconstituir(id=uid(916), nome="X", estado=R.LIVRE)
        with pytest.raises(ErroDeValidacao, match="não existe"):
            Vaga.reconstituir(id=uid(917), codigo="X", area=t.area_comum, estado=R.DISPONIVEL)

    def test_equipamento_reconstituido_guarda_os_atributos(self):
        e = Equipamento.reconstituir(
            id=uid(918),
            nome="Ponte",
            tipos_compativeis=frozenset({TipoOperacao.CARGA}),
            aceita_carga_fragil=True,
            estado=R.OCUPADO,
            operacao_id=OP,
        )
        assert e.tipos_compativeis == frozenset({TipoOperacao.CARGA}) and e.aceita_carga_fragil

    def test_acoes_continuam_validando_depois_de_reconstituir(self, t):
        v = Vaga.reconstituir(
            id=uid(919), codigo="X", area=t.area_comum, estado=R.OCUPADO, operacao_id=OP
        )
        with pytest.raises(ErroDeDominio):
            v.ocupar(uid(920))
        with pytest.raises(ErroDeDominio):
            v.alterar_manutencao(True)
        v.liberar()
        assert v.livre and v.operacao_id is None


class TestArea:
    def test_reconstituir_area_interditada(self):
        a = Area.reconstituir(id=uid(930), nome="A", interditada=True, motivo_interdicao="Obra")
        assert a.interditada and a.motivo_interdicao == "Obra"

    def test_motivo_sem_interdicao_e_recusado(self):
        with pytest.raises(ErroDeValidacao, match="motivo"):
            Area.reconstituir(id=uid(931), nome="A", interditada=False, motivo_interdicao="Obra")

    def test_interditar_e_reabrir(self, t):
        t.area_fria.alterar_interdicao(True, "  Vazamento ")
        assert t.area_fria.interditada and t.area_fria.motivo_interdicao == "Vazamento"
        t.area_fria.alterar_interdicao(False, "ignorado")
        assert not t.area_fria.interditada and t.area_fria.motivo_interdicao is None

    def test_area_recusa_interdicao_com_recurso_ocupado(self, t):
        with pytest.raises(ErroDeDominio, match="Libere"):
            t.area_comum.alterar_interdicao(True, "x", ha_recurso_ocupado=True)
        assert not t.area_comum.interditada

    def test_o_conjunto_de_recursos_informa_a_ocupacao(self, t):
        t.levar_a(t.chegar(), E.NO_PATIO)  # vaga comum ocupada
        t.exigir_recusa_sem_efeito(
            lambda: t.servico.recursos.alterar_interdicao(t.area_comum.id, True, "x")
        )


# --- operação: reconstituir ------------------------------------------------------------------
def _campos(op: Operacao) -> dict:
    return {
        "id": op.id,
        "caminhao": op.caminhao,
        "motorista": op.motorista,
        "carga": op.carga,
        "tipo": op.tipo,
        "chegada_em": op.chegada_em,
        "estado": op.estado,
        "documentacao_regular": op.documentacao_regular,
        "exige_inspecao": op.exige_inspecao,
        "responsavel_id": op.responsavel_id,
        "iniciada_em": op.iniciada_em,
        "finalizada_em": op.finalizada_em,
        "cancelada": op.cancelada,
        "motivo_cancelamento": op.motivo_cancelamento,
        "tempo_operado": op.tempo_operado,
        "trecho_iniciado_em": op.trecho_iniciado_em,
        "historico": list(op.historico),
        "inspecoes": list(op.inspecoes),
        "ocorrencias": list(op.ocorrencias),
        "interrupcoes": list(op.interrupcoes),
    }


class TestReconstituirOperacao:
    @pytest.mark.parametrize("estado", list(E), ids=lambda e: e.name)
    def test_toda_etapa_alcancada_pelo_fluxo_e_reconstituivel(self, t, estado):
        if estado is E.AGUARDANDO_DOCUMENTACAO:
            op = t.chegar(documentacao_regular=False)
        elif estado is E.AGUARDANDO_INSPECAO:
            op = t.chegar(exige_inspecao=True)
        elif estado is E.AGUARDANDO_RECURSO:
            t.equip_geral.alterar_manutencao(True)
            t.equip_fragil.alterar_manutencao(True)
            op = t.levar_a(t.chegar(), E.NO_PATIO)
            t.servico.iniciar_operacao(op, t.operador, t.ctx(5))
        else:
            op = t.levar_a(t.chegar(), estado)
        assert op.estado is estado
        assert Operacao.reconstituir(**_campos(op)) == op

    def test_cancelada_e_interrompida_sao_reconstituiveis(self, t):
        cancelada = t.chegar()
        t.servico.cancelar(cancelada, "Desistência", t.supervisor, t.ctx(5))
        assert Operacao.reconstituir(**_campos(cancelada)) == cancelada
        interrompida = t.levar_a(t.chegar(), E.EM_OPERACAO)
        t.servico.interromper(interrompida, "Chuva", t.operador, t.ctx(30))
        assert Operacao.reconstituir(**_campos(interrompida)) == interrompida

    @pytest.mark.parametrize(
        ("alteracao", "trecho"),
        [
            ({"estado": E.EM_OPERACAO, "iniciada_em": None}, "início"),
            ({"estado": E.EM_OPERACAO, "trecho_iniciado_em": None}, "trecho"),
            ({"estado": E.NO_PATIO, "trecho_iniciado_em": T0}, "trecho"),
            ({"estado": E.NO_PATIO, "finalizada_em": T0}, "fim"),
            ({"estado": E.AGUARDANDO_LIBERACAO, "cancelada": True}, "motivo"),
            ({"estado": E.AGUARDANDO_LIBERACAO, "motivo_cancelamento": "x"}, "Motivo"),
            ({"estado": E.NO_PATIO, "cancelada": True, "motivo_cancelamento": "x"}, "cancelada"),
            ({"tempo_operado": timedelta(minutes=-1)}, "negativo"),
        ],
        ids=[
            "em-operacao-sem-inicio",
            "em-operacao-sem-trecho",
            "trecho-fora-de-operacao",
            "fim-antes-da-liberacao",
            "cancelada-sem-motivo",
            "motivo-sem-cancelamento",
            "cancelada-no-patio",
            "tempo-negativo",
        ],
    )
    def test_recusa_combinacao_que_o_ciclo_de_vida_nunca_produz(self, t, alteracao, trecho):
        base = _campos(t.levar_a(t.chegar(), E.EM_OPERACAO))
        if alteracao.get("estado") not in (None, E.EM_OPERACAO):
            base["trecho_iniciado_em"] = None  # fora de operação não há trecho aberto
        with pytest.raises(ErroDeValidacao, match=trecho):
            Operacao.reconstituir(**{**base, **alteracao})

    def test_recusa_estado_que_nao_e_do_fluxo(self, t):
        base = _campos(t.chegar())
        with pytest.raises(ErroDeValidacao, match="Estado"):
            Operacao.reconstituir(**{**base, "estado": "FINALIZADO"})

    def test_reconstituir_nao_gera_eventos(self, t):
        op = t.levar_a(t.chegar(), E.EM_OPERACAO)
        assert len(Operacao.reconstituir(**_campos(op)).historico) == len(op.historico)

    def test_instantes_ingenuos_continuam_recusados(self, t):
        base = _campos(t.chegar())
        with pytest.raises(ErroDeValidacao):
            Operacao.reconstituir(**{**base, "chegada_em": T0.replace(tzinfo=None)})


def test_id_continua_uuid(t):
    assert isinstance(t.chegar().id, UUID)
