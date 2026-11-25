"""B5 · concorrência entre casos de uso, em duas conexões reais do PostgreSQL.

A primeira unidade é segurada logo antes do commit (com linhas e travas ainda não confirmadas); só
então a segunda corre e precisa ficar presa em ``pg_stat_activity`` (``wait_event_type = 'Lock'``).
Provar que ficou presa é o que impede o teste de passar por "rodou depois".
"""

from __future__ import annotations

from uuid import uuid4

from app.application.casos_de_uso import (
    AutorizarEntrada,
    ComandoAutorizarEntrada,
    ComandoValidarDocumentacao,
    DadosDoMotorista,
    RegistrarChegada,
    ValidarDocumentacao,
)
from app.application.erros import OperacaoAtivaJaExiste
from app.domain.cadastro import Caminhao, Transportadora
from app.domain.erros import ErroDeDominio
from app.domain.tipos import CaracteristicaCarga as C
from app.domain.tipos import EstadoCaminhao as E
from tests.integration.apoio_b4 import Paralela, consultar, montar_terminal
from tests.integration.apoio_b5 import (
    comando_chegada,
    contar,
    estado_da_operacao,
    observar,
    preparar,
    relogio,
)
from tests.unit.domain.fabrica import uid

V_COMUM = uid(11)


def _primeira_segura_e_segunda_corre(
    engine, executar_primeira, executar_segunda, *, primeira_desiste=False
):
    """Roda a primeira unidade, segura antes do commit, enquanto a segunda fica presa.

    ``executar_primeira(fabrica_observada)`` e ``executar_segunda(fabrica_observada)`` chamam o caso
    de uso. Devolve a ``Paralela`` (com ``resultado``/``erro`` da segunda) e o erro da primeira.
    """
    estado: dict = {}

    def antes_do_commit():
        estado["paralela"] = Paralela(lambda avisar: executar_segunda(avisar))
        estado["paralela"].esperar_presa(engine)
        if primeira_desiste:
            raise RuntimeError("a primeira desistiu")

    erro_da_primeira = None
    try:
        executar_primeira(antes_do_commit)
    except RuntimeError as erro:
        if not primeira_desiste:
            raise
        erro_da_primeira = erro
    estado["paralela"].terminar()
    return estado["paralela"], erro_da_primeira


class TestMesmaPlacaNova:
    def test_segunda_chegada_espera_e_e_recusada_por_ja_haver_operacao_ativa(self, fabrica, engine):
        t = preparar(fabrica)

        paralela, _ = _primeira_segura_e_segunda_corre(
            engine,
            lambda hook: RegistrarChegada(
                observar(fabrica, antes_do_commit=hook), relogio()
            ).executar(comando_chegada(t)),
            lambda avisar: RegistrarChegada(observar(fabrica, ao_abrir=avisar), relogio()).executar(
                comando_chegada(t, placa=" abc1d23 ")
            ),
        )

        assert isinstance(paralela.erro, ErroDeDominio), paralela.erro
        assert "já possui uma operação ativa" in str(paralela.erro)
        assert contar(engine, "caminhao") == 1
        assert contar(engine, "operacao") == 1
        assert contar(engine, "motorista") == 1  # o da segunda não ficou

    def test_se_a_primeira_desiste_a_segunda_cadastra_e_segue(self, fabrica, engine):
        t = preparar(fabrica)

        paralela, erro = _primeira_segura_e_segunda_corre(
            engine,
            lambda hook: RegistrarChegada(
                observar(fabrica, antes_do_commit=hook), relogio()
            ).executar(comando_chegada(t)),
            lambda avisar: RegistrarChegada(observar(fabrica, ao_abrir=avisar), relogio()).executar(
                comando_chegada(t)
            ),
            primeira_desiste=True,
        )

        assert erro is not None
        assert paralela.erro is None, paralela.erro
        assert paralela.resultado.visao.operacao.estado is E.AGUARDANDO_ENTRADA
        assert contar(engine, "operacao") == 1
        assert contar(engine, "caminhao") == 1


class TestCaminhaoJaCadastrado:
    def _cadastrar(self, fabrica):
        transportadora = Transportadora(uuid4(), "Rota Sul")
        caminhao = Caminhao(uuid4(), "ABC1D23", transportadora)
        with fabrica() as uow:
            uow.transportadoras.adicionar(transportadora)
            uow.caminhoes.adicionar(caminhao)
            uow.commit()

    def test_duas_chegadas_do_mesmo_caminhao_so_uma_vence(self, fabrica, engine):
        t = preparar(fabrica)
        self._cadastrar(fabrica)

        paralela, _ = _primeira_segura_e_segunda_corre(
            engine,
            lambda hook: RegistrarChegada(
                observar(fabrica, antes_do_commit=hook), relogio()
            ).executar(comando_chegada(t)),
            lambda avisar: RegistrarChegada(observar(fabrica, ao_abrir=avisar), relogio()).executar(
                comando_chegada(t)
            ),
        )

        # Com o MESMO documento de motorista, a perdedora tropeça primeiro na unicidade do motorista
        # (D4-M), refaz do início, vê a operação já criada e é recusada pela regra do domínio.
        assert isinstance(paralela.erro, ErroDeDominio), paralela.erro
        assert "já possui uma operação ativa" in str(paralela.erro)
        assert contar(engine, "operacao", "estado <> 'FINALIZADO'") == 1
        assert contar(engine, "motorista") == 1

    def test_com_motoristas_diferentes_quem_barra_e_o_indice_unico_do_banco(self, fabrica, engine):
        """Sem a unicidade do motorista no caminho, a última barreira é o índice da D7.3."""
        t = preparar(fabrica)
        self._cadastrar(fabrica)
        outro = DadosDoMotorista("Maria Souza", "987.654.321-00")

        paralela, _ = _primeira_segura_e_segunda_corre(
            engine,
            lambda hook: RegistrarChegada(
                observar(fabrica, antes_do_commit=hook), relogio()
            ).executar(comando_chegada(t)),
            lambda avisar: RegistrarChegada(observar(fabrica, ao_abrir=avisar), relogio()).executar(
                comando_chegada(t, motorista=outro)
            ),
        )

        assert isinstance(paralela.erro, OperacaoAtivaJaExiste), paralela.erro
        assert paralela.erro.restricao == "uq_operacao_ativa_por_caminhao"
        assert contar(engine, "operacao", "estado <> 'FINALIZADO'") == 1
        assert contar(engine, "motorista") == 1  # o motorista da perdedora foi desfeito junto

    def test_se_a_primeira_desiste_a_segunda_registra(self, fabrica, engine):
        t = preparar(fabrica)
        self._cadastrar(fabrica)

        paralela, _ = _primeira_segura_e_segunda_corre(
            engine,
            lambda hook: RegistrarChegada(
                observar(fabrica, antes_do_commit=hook), relogio()
            ).executar(comando_chegada(t)),
            lambda avisar: RegistrarChegada(observar(fabrica, ao_abrir=avisar), relogio()).executar(
                comando_chegada(t)
            ),
            primeira_desiste=True,
        )

        assert paralela.erro is None, paralela.erro
        assert contar(engine, "operacao") == 1


class TestEntradasDisputandoAVaga:
    def test_duas_entradas_na_mesma_vaga_a_segunda_e_recusada_e_continua_aguardando(
        self, fabrica, engine
    ):
        t = montar_terminal()
        primeira = t.chegar(C.COMUM)
        segunda = t.chegar(C.COMUM)
        preparar(fabrica, t)

        paralela, _ = _primeira_segura_e_segunda_corre(
            engine,
            lambda hook: AutorizarEntrada(
                observar(fabrica, antes_do_commit=hook), relogio()
            ).executar(ComandoAutorizarEntrada(primeira.id, V_COMUM, t.recepcao.id)),
            lambda avisar: AutorizarEntrada(observar(fabrica, ao_abrir=avisar), relogio()).executar(
                ComandoAutorizarEntrada(segunda.id, V_COMUM, t.recepcao.id)
            ),
        )

        assert isinstance(paralela.erro, ErroDeDominio), paralela.erro
        assert "inadequada" in str(paralela.erro)
        assert estado_da_operacao(engine, primeira.id)[0] == "NO_PATIO"
        assert estado_da_operacao(engine, segunda.id) == ("AGUARDANDO_ENTRADA", 1)
        assert consultar(engine, "SELECT operacao_id FROM alocacao WHERE liberada_em IS NULL") == [
            (primeira.id,)
        ]

    def test_a_mesma_operacao_nao_entra_duas_vezes(self, fabrica, engine):
        t = montar_terminal()
        op = t.chegar(C.COMUM)
        preparar(fabrica, t)

        paralela, _ = _primeira_segura_e_segunda_corre(
            engine,
            lambda hook: AutorizarEntrada(
                observar(fabrica, antes_do_commit=hook), relogio()
            ).executar(ComandoAutorizarEntrada(op.id, V_COMUM, t.recepcao.id)),
            lambda avisar: AutorizarEntrada(observar(fabrica, ao_abrir=avisar), relogio()).executar(
                ComandoAutorizarEntrada(op.id, uid(13), t.recepcao.id)
            ),
        )

        assert isinstance(paralela.erro, ErroDeDominio), paralela.erro
        assert estado_da_operacao(engine, op.id) == ("NO_PATIO", 2)
        assert contar(engine, "alocacao", "liberada_em IS NULL") == 1

    def test_se_a_primeira_desiste_a_segunda_ocupa_a_vaga(self, fabrica, engine):
        t = montar_terminal()
        primeira = t.chegar(C.COMUM)
        segunda = t.chegar(C.COMUM)
        preparar(fabrica, t)

        paralela, erro = _primeira_segura_e_segunda_corre(
            engine,
            lambda hook: AutorizarEntrada(
                observar(fabrica, antes_do_commit=hook), relogio()
            ).executar(ComandoAutorizarEntrada(primeira.id, V_COMUM, t.recepcao.id)),
            lambda avisar: AutorizarEntrada(observar(fabrica, ao_abrir=avisar), relogio()).executar(
                ComandoAutorizarEntrada(segunda.id, V_COMUM, t.recepcao.id)
            ),
            primeira_desiste=True,
        )

        assert erro is not None and paralela.erro is None, paralela.erro
        assert estado_da_operacao(engine, primeira.id)[0] == "AGUARDANDO_ENTRADA"
        assert estado_da_operacao(engine, segunda.id)[0] == "NO_PATIO"


class TestDocumentacaoSimultanea:
    def test_duas_validacoes_da_mesma_operacao_a_segunda_e_recusada_pelo_dominio(
        self, fabrica, engine
    ):
        t = montar_terminal()
        op = t.chegar(documentacao_regular=False)
        preparar(fabrica, t)

        paralela, _ = _primeira_segura_e_segunda_corre(
            engine,
            lambda hook: ValidarDocumentacao(
                observar(fabrica, antes_do_commit=hook), relogio()
            ).executar(ComandoValidarDocumentacao(op.id, True, t.recepcao.id)),
            lambda avisar: ValidarDocumentacao(
                observar(fabrica, ao_abrir=avisar), relogio()
            ).executar(ComandoValidarDocumentacao(op.id, True, t.recepcao.id)),
        )

        # A operação é lida com bloqueio: a segunda enxerga o estado já confirmado e o domínio a
        # recusa (em vez de uma falha de versão que o usuário não saberia interpretar).
        assert isinstance(paralela.erro, ErroDeDominio), paralela.erro
        assert estado_da_operacao(engine, op.id) == ("AGUARDANDO_ENTRADA", 2)
