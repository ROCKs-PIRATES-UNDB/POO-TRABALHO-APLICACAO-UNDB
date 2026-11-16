"""Verificador de invariantes e teste de propriedade com sequências aleatórias (semente fixa)."""

from __future__ import annotations

import random

import pytest

from app.domain.erros import ErroDeDominio
from app.domain.invariantes import verificar_invariantes
from app.domain.servico import RecursoAfetado
from app.domain.tipos import CaracteristicaCarga as C
from app.domain.tipos import DesfechoInterrupcao, TipoOperacao, TipoRecurso
from app.domain.tipos import EstadoCaminhao as E
from app.domain.tipos import EstadoRecurso as R
from tests.unit.domain.fabrica import T0, corromper, montar_terminal, uid


def _codigos(t):
    return {v.codigo for v in verificar_invariantes(t.operacoes, t.recursos)}


class TestVerificador:
    def test_terminal_vazio_e_consistente(self, t):
        assert verificar_invariantes([], t.recursos) == []

    @pytest.mark.parametrize(
        "estado",
        [E.AGUARDANDO_ENTRADA, E.NO_PATIO, E.EM_OPERACAO, E.AGUARDANDO_LIBERACAO, E.FINALIZADO],
    )
    def test_cada_etapa_do_fluxo_normal_e_consistente(self, t, estado):
        t.levar_a(t.chegar(), estado)
        assert verificar_invariantes(t.operacoes, t.recursos) == []

    def test_aguardando_recurso_e_interrompida_sao_consistentes(self, t):
        operacao = t.levar_a(t.chegar(), E.EM_OPERACAO)
        t.servico.interromper(operacao, "Chuva", t.operador, t.ctx(20))
        assert verificar_invariantes(t.operacoes, t.recursos) == []

    def test_detecta_vaga_ausente_no_patio(self, t):
        operacao = t.levar_a(t.chegar(), E.NO_PATIO)
        t.vaga_comum.liberar()
        assert "VAGA_AUSENTE" in _codigos(t)
        assert operacao.estado is E.NO_PATIO

    def test_detecta_recurso_sobrando_em_estado_que_nao_usa(self, t):
        operacao = t.levar_a(t.chegar(), E.NO_PATIO)
        t.doca_comum.ocupar(operacao.id)
        t.equip_geral.ocupar(operacao.id)
        assert {"DOCA_INESPERADA", "EQUIPAMENTO_INESPERADO"} <= _codigos(t)

    def test_detecta_recurso_em_operacao_finalizada(self, t):
        operacao = t.levar_a(t.chegar(), E.FINALIZADO)
        t.vaga_comum.ocupar(operacao.id)
        assert "VAGA_INESPERADA" in _codigos(t)

    def test_detecta_dois_recursos_do_mesmo_tipo(self, t):
        operacao = t.levar_a(t.chegar(), E.EM_OPERACAO)
        t.equip_fragil.ocupar(operacao.id)
        assert "EQUIPAMENTO_DUPLICADO" in _codigos(t)

    def test_detecta_ocupado_sem_operacao_e_operacao_inexistente(self, t):
        corromper(t.vaga_comum, estado=R.OCUPADO)
        corromper(t.doca_comum, estado=R.OCUPADO, operacao_id=uid(4242))
        assert {
            "RECURSO_OCUPADO_SEM_OPERACAO",
            "RECURSO_OCUPADO_POR_OPERACAO_INEXISTENTE",
        } <= _codigos(t)

    def test_detecta_livre_apontando_para_operacao(self, t):
        corromper(t.vaga_comum, operacao_id=uid(1))
        assert "RECURSO_NAO_OCUPADO_COM_OPERACAO" in _codigos(t)

    def test_detecta_area_inadequada_depois_de_interdicao_forcada(self, t):
        t.levar_a(t.chegar(), E.NO_PATIO)
        corromper(t.area_comum, interditada=True)
        assert "AREA_INADEQUADA" in _codigos(t)

    def test_detecta_equipamento_incompativel(self, t):
        t.levar_a(t.chegar(C.FRAGIL), E.EM_OPERACAO)
        t.equip_fragil.aceita_carga_fragil = False
        assert "EQUIPAMENTO_INCOMPATIVEL" in _codigos(t)

    def test_detecta_doca_de_tipo_incompativel(self, t):
        t.levar_a(t.chegar(), E.EM_OPERACAO)
        t.doca_comum.tipo = TipoOperacao.CARGA
        assert "DOCA_DE_TIPO_INCOMPATIVEL" in _codigos(t)

    def test_detecta_interrupcao_aberta_fora_de_espera(self, t):
        operacao = t.levar_a(t.chegar(), E.EM_OPERACAO)
        t.servico.interromper(operacao, "Chuva", t.operador, t.ctx(20))
        corromper(operacao, estado=E.NO_PATIO)
        assert "INTERRUPCAO_ABERTA_FORA_DE_ESPERA" in _codigos(t)

    def test_detecta_inicio_ausente_e_cancelamento_sem_motivo(self, t):
        operacao = t.levar_a(t.chegar(), E.EM_OPERACAO)
        corromper(operacao, iniciada_em=None, cancelada=True)
        assert {"INICIO_AUSENTE", "CANCELAMENTO_SEM_MOTIVO"} <= _codigos(t)


# --- teste de propriedade ------------------------------------------------------------------

# Ação do teste que cumpre cada ação oferecida pela etapa (``acoes_permitidas``).
PARA_ACAO = {
    "documentation": ("documentacao",),
    "inspection": ("inspecao",),
    "yard-entry": ("entrada",),
    "start": ("iniciar",),
    "interrupt": ("interromper", "quebrar"),
    "finish": ("finalizar", "finalizar", "finalizar"),
    "release": ("liberar",),
    "cancel": ("cancelar",),
}
ALEATORIAS = (
    "chegar",
    "documentacao",
    "inspecao",
    "entrada",
    "iniciar",
    "interromper",
    "quebrar",
    "cancelar",
    "finalizar",
    "liberar",
    "resolver",
)
CARGAS = [
    (C.COMUM,),
    (C.COMUM,),
    (C.FRAGIL,),
    (C.REFRIGERADA,),
    (C.PERIGOSA,),
    (C.PRIORITARIA, C.FRAGIL),
    (C.REFRIGERADA, C.PERIGOSA),
]


def _escolher(t, rng):
    """80% das vezes escolhe uma ação que a etapa da operação oferece (avança o fluxo);
    20% escolhe qualquer ação, inclusive inválidas (exercita as recusas)."""
    abertas = [o for o in t.operacoes if o.estado is not E.FINALIZADO]
    if rng.random() < 0.15 or not t.operacoes:
        return rng.choice(("chegar", "chegar", "manutencao", "interdicao")), None
    if rng.random() < 0.8 and abertas:
        op = rng.choice(abertas)
        candidatas = [
            a
            for acao in op.acoes_permitidas
            if acao.value != "cancel" or rng.random() < 0.08
            for a in PARA_ACAO[acao.value]
        ]
        if candidatas:
            return rng.choice(candidatas), op
    return rng.choice(ALEATORIAS), rng.choice(t.operacoes)


def _aplicar(t, rng, passo):
    acao, op = _escolher(t, rng)
    ctx = t.ctx(passo)
    s = t.servico
    tipo = rng.choice([TipoOperacao.CARGA, TipoOperacao.DESCARGA])
    if acao == "chegar":
        irregular = rng.random() < 0.2
        t.chegar(
            *rng.choice(CARGAS),
            tipo=tipo,
            documentacao_regular=not irregular,
            exige_inspecao=rng.random() < 0.3,
            minutos=passo,
        )
    elif acao == "manutencao":
        alvo = rng.choice([*t.recursos.vagas, *t.recursos.docas, *t.recursos.equipamentos])
        tipo_rec = (
            TipoRecurso.VAGA
            if alvo in t.recursos.vagas
            else TipoRecurso.DOCA
            if alvo in t.recursos.docas
            else TipoRecurso.EQUIPAMENTO
        )
        s.alterar_manutencao(tipo_rec, alvo.id, rng.random() < 0.4, t.supervisor)
    elif acao == "interdicao":
        s.alterar_interdicao(
            rng.choice(t.recursos.areas).id, rng.random() < 0.3, t.supervisor, "teste"
        )
    elif acao == "documentacao":
        t.triagem.validar_documentacao(op, rng.random() < 0.85, t.recepcao, ctx)
    elif acao == "inspecao":
        t.triagem.registrar_inspecao(op, "resultado", rng.random() < 0.85, t.inspetor, ctx)
    elif acao == "entrada":
        previa = s.previa_alocacao(op).vaga
        vaga = (
            previa if previa is not None and rng.random() < 0.85 else rng.choice(t.recursos.vagas)
        )
        s.autorizar_entrada(op, vaga.id, t.recepcao, ctx)
    elif acao == "iniciar":
        operador = (
            t.operador if rng.random() < 0.9 else rng.choice([t.operador_so_carga, t.recepcao])
        )
        s.iniciar_operacao(op, operador, ctx)
    elif acao == "interromper":
        s.interromper(
            op,
            "pausa",
            t.operador,
            ctx,
            recurso=RecursoAfetado(TipoRecurso.AREA, t.recursos.areas[0].id),
        )
    elif acao == "quebrar":
        s.interromper(op, "quebra", t.operador, ctx, equipamento_quebrado=True)
    elif acao == "cancelar":
        s.cancelar(op, "desistência", t.supervisor, ctx)
    elif acao == "finalizar":
        s.finalizar_operacao(op, t.operador, ctx)
    elif acao == "liberar":
        s.liberar_caminhao(op, t.recepcao, ctx)
    elif acao == "resolver" and op.ocorrencias:
        s.resolver_ocorrencia(op, rng.choice(op.ocorrencias).id, t.supervisor, ctx)
    return acao


@pytest.mark.parametrize("semente", range(25))
def test_sequencias_aleatorias_preservam_invariantes_e_atomicidade(semente):
    """Em 25 sequências de 160 ações aleatórias:
    - toda ação aceita deixa o terminal consistente (nenhuma invariante violada);
    - toda ação recusada deixa operações e recursos exatamente como estavam.
    """
    rng = random.Random(semente)
    t = montar_terminal()
    aceitas = recusadas = 0
    for passo in range(160):
        antes = t.instantaneo()
        try:
            _aplicar(t, rng, passo)
        except ErroDeDominio:
            recusadas += 1
            assert t.estado_igual_a(antes), f"semente {semente}, passo {passo}: efeito parcial"
        else:
            aceitas += 1
        violacoes = verificar_invariantes(t.operacoes, t.recursos)
        assert violacoes == [], f"semente {semente}, passo {passo}: {violacoes}"
    assert aceitas > 40 and recusadas > 5  # a sequência realmente exercita sucesso e recusa


def test_a_sequencia_aleatoria_alcanca_os_casos_importantes():
    """Garante que o teste acima não é fraco: em todas as sementes juntas, a sequência chega a
    operações em andamento, interrupções, retomadas, cancelamentos de interrompidas e disputas."""
    estados, desfechos = set(), []
    equipamentos_quebrados = esperas = 0
    for semente in range(25):
        rng = random.Random(semente)
        t = montar_terminal()
        for passo in range(160):
            try:
                _aplicar(t, rng, passo)
            except ErroDeDominio:
                pass
            estados |= {o.estado for o in t.operacoes}  # visitados durante a execução
            equipamentos_quebrados = max(
                equipamentos_quebrados,
                sum(e.estado is R.EM_MANUTENCAO for e in t.recursos.equipamentos),
            )
            esperas += sum(o.estado is E.AGUARDANDO_RECURSO for o in t.operacoes)
        desfechos += [i.desfecho for o in t.operacoes for i in o.interrupcoes]
    assert estados == set(E)  # os 8 estados do fluxo foram visitados
    assert sum(d is DesfechoInterrupcao.RETOMADA for d in desfechos) >= 5
    assert sum(d is DesfechoInterrupcao.CANCELAMENTO for d in desfechos) >= 1
    assert esperas > 0 and equipamentos_quebrados >= 1


def test_a_mesma_semente_produz_exatamente_o_mesmo_resultado():
    def rodar():
        rng = random.Random(7)
        t = montar_terminal()
        for passo in range(120):
            try:
                _aplicar(t, rng, passo)
            except ErroDeDominio:
                pass
        return [
            (o.caminhao.placa, o.estado, [e.descricao for e in o.historico], o.minutos_operados(T0))
            for o in t.operacoes
        ]

    assert rodar() == rodar()
