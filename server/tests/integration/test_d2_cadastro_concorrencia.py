"""D2 e cadastro · corridas reais entre conexões do PostgreSQL (threads + barreira).

Cada teste dispara as chamadas ao mesmo tempo e confere o resultado CONFIRMADO no banco (consulta
em conexão própria), não a resposta de quem correu.
"""

from __future__ import annotations

import threading
from dataclasses import replace

from app.application.acesso import ComandoCriarFuncionario, GerenciarFuncionarios
from app.application.casos_de_uso import (
    ComandoValidarDocumentacao,
    DadosDoMotorista,
    RegistrarChegada,
    ValidarDocumentacao,
)
from app.application.erros import ErroDePersistencia
from app.domain.tipos import FuncaoFuncionario
from tests.integration.apoio_b4 import consultar
from tests.integration.apoio_b5 import SENHAS_DE_TESTE, comando_chegada, preparar, relogio


def _correr_juntos(*chamadas):
    """Roda as chamadas ao mesmo tempo (barreira) e devolve (resultado | exceção) de cada uma."""
    barreira = threading.Barrier(len(chamadas))
    saidas: list[object] = [None] * len(chamadas)

    def rodar(i, chamada):
        barreira.wait()
        try:
            saidas[i] = chamada()
        except Exception as erro:  # noqa: BLE001 - o teste confere o tipo de cada saída
            saidas[i] = erro

    fios = [threading.Thread(target=rodar, args=(i, c)) for i, c in enumerate(chamadas)]
    [f.start() for f in fios]
    [f.join(60) for f in fios]
    assert all(s is not None for s in saidas), "alguma chamada não terminou"
    return saidas


class TestDocumentacaoIrregularSimultanea:
    def test_duas_verificacoes_irregulares_juntas_deixam_uma_ocorrencia_aberta(
        self, fabrica, engine
    ):
        """D2: cada verificação fica no histórico, mas a irregularidade aberta é uma só."""
        t = preparar(fabrica)
        chegada = RegistrarChegada(fabrica, relogio()).executar(
            comando_chegada(t, documentacao_regular=False)
        )
        operacao_id = chegada.visao.operacao.id

        def verificar():
            return ValidarDocumentacao(fabrica, relogio()).executar(
                ComandoValidarDocumentacao(operacao_id, False, t.recepcao.id, "conferência")
            )

        saidas = _correr_juntos(verificar, verificar, verificar)
        erros = [s for s in saidas if isinstance(s, Exception)]
        assert not erros, erros  # a operação é travada: as três passam em fila, sem erro
        abertas = consultar(
            engine,
            "SELECT count(*) FROM ocorrencia WHERE tipo::text = 'DOCUMENTACAO_IRREGULAR' "
            "AND estado::text = 'ABERTA'",
        )
        assert abertas == [(1,)]
        verificacoes = consultar(
            engine, "SELECT count(*) FROM historico_evento WHERE tipo::text = 'DOCUMENTACAO'"
        )
        assert verificacoes == [(3,)]
        assert consultar(engine, "SELECT estado::text FROM operacao") == [
            ("AGUARDANDO_DOCUMENTACAO",)
        ]

    def test_irregular_e_regular_ao_mesmo_tempo_terminam_em_estado_valido(self, fabrica, engine):
        t = preparar(fabrica)
        operacao_id = (
            RegistrarChegada(fabrica, relogio())
            .executar(comando_chegada(t, documentacao_regular=False))
            .visao.operacao.id
        )

        def com(regular):
            return lambda: ValidarDocumentacao(fabrica, relogio()).executar(
                ComandoValidarDocumentacao(operacao_id, regular, t.recepcao.id)
            )

        saidas = _correr_juntos(com(False), com(True))
        assert all(not isinstance(s, ErroDePersistencia) for s in saidas), saidas
        (estado,) = consultar(engine, "SELECT estado::text FROM operacao")[0]
        assert estado in {"AGUARDANDO_DOCUMENTACAO", "AGUARDANDO_ENTRADA"}
        # Nunca uma operação liberada com irregularidade documental aberta sem registro.
        abertas = consultar(
            engine,
            "SELECT count(*) FROM ocorrencia WHERE tipo::text = 'DOCUMENTACAO_IRREGULAR' "
            "AND estado::text = 'ABERTA'",
        )[0][0]
        assert abertas <= 1


class TestCadastroSimultaneo:
    def test_mesma_transportadora_em_duas_chegadas_juntas_vira_uma_so(self, fabrica, engine):
        t = preparar(fabrica)

        def chegada(placa, doc):
            return lambda: RegistrarChegada(fabrica, relogio()).executar(
                replace(
                    comando_chegada(t),
                    placa=placa,
                    transportadora="  rota   SUL ",
                    motorista=DadosDoMotorista("M " + doc, doc),
                )
            )

        saidas = _correr_juntos(chegada("AAA1B11", "111"), chegada("BBB2C22", "222"))
        assert not [s for s in saidas if isinstance(s, Exception)], saidas
        assert consultar(engine, "SELECT count(*) FROM operacao") == [(2,)]
        assert consultar(engine, "SELECT count(*) FROM transportadora") == [(1,)]

    def test_mesmo_motorista_por_documento_nao_duplica(self, fabrica, engine):
        t = preparar(fabrica)

        def chegada(placa, formato):
            return lambda: RegistrarChegada(fabrica, relogio()).executar(
                replace(
                    comando_chegada(t),
                    placa=placa,
                    motorista=DadosDoMotorista("João", formato),
                )
            )

        # o mesmo documento escrito de dois jeitos (D4-M: chave canônica)
        saidas = _correr_juntos(
            chegada("AAA1B11", "123.456.789-00"), chegada("BBB2C22", "12345678900")
        )
        assert not [s for s in saidas if isinstance(s, Exception)], saidas
        # Dois caminhões diferentes com o mesmo motorista: as duas operações valem, e o motorista
        # (chave canônica do documento) existe uma única vez.
        assert consultar(engine, "SELECT count(*) FROM motorista") == [(1,)]
        assert consultar(engine, "SELECT count(DISTINCT motorista_id) FROM operacao") == [(1,)]
        assert sorted(s.motorista_ja_cadastrado for s in saidas) in ([False, False], [False, True])

    def test_dois_funcionarios_com_o_mesmo_login_ao_mesmo_tempo_so_um_nasce(self, fabrica, engine):
        t = preparar(fabrica)
        servico = GerenciarFuncionarios(fabrica, relogio(), SENHAS_DE_TESTE)

        def criar(nome):
            return lambda: servico.criar(
                t.administrador.id,
                ComandoCriarFuncionario(
                    nome, FuncaoFuncionario.RECEPCAO, [], "Maria.Silva", "senha-longa-da-maria-1"
                ),
            )

        saidas = _correr_juntos(criar("Maria A"), criar("Maria B"))
        sucessos = [s for s in saidas if not isinstance(s, Exception)]
        assert len(sucessos) == 1, saidas
        assert all(isinstance(s, ErroDePersistencia) for s in saidas if isinstance(s, Exception))
        assert consultar(engine, "SELECT count(*) FROM credencial WHERE login = 'maria.silva'") == [
            (1,)
        ]
        # o perdedor não deixou funcionário sem acesso para trás (a transação inteira foi desfeita)
        assert consultar(engine, "SELECT count(*) FROM funcionario WHERE nome LIKE 'Maria %'") == [
            (1,)
        ]
