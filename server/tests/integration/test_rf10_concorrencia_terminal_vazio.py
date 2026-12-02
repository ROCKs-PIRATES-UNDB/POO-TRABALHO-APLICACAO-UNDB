"""RF10 · inclusão simultânea de equipamentos num terminal SEM NENHUM recurso cadastrado.

``equipamento.nome`` não tem índice único e as travas de linha não travam nada quando não há linha
de área, vaga, doca ou equipamento. Sem a trava de transação do repositório, dois pedidos
simultâneos criavam o mesmo nome (dois "Guindaste 1" ativos). PostgreSQL real.
"""

from __future__ import annotations

import threading

from app.application.acesso import CriarAdministradorInicial
from app.application.casos_de_uso import AdicionarEquipamentos, ComandoAdicionarEquipamentos
from app.domain.tipos import CategoriaEquipamento
from tests.integration.apoio_b4 import Paralela, consultar
from tests.integration.apoio_b5 import SENHAS_DE_TESTE, Pausa, observar, relogio


def test_dois_pedidos_de_equipamento_no_terminal_vazio_nao_repetem_o_nome(fabrica, engine):
    admin = CriarAdministradorInicial(fabrica, relogio(), SENHAS_DE_TESTE).executar(
        "Admin", "admin", "senha-forte-do-admin-1"
    )
    vazio = "SELECT (SELECT count(*) FROM area) + (SELECT count(*) FROM vaga) + "
    vazio += "(SELECT count(*) FROM doca) + (SELECT count(*) FROM equipamento)"
    assert consultar(engine, vazio) == [(0,)]  # nenhuma linha para as travas de linha pegarem

    comando = ComandoAdicionarEquipamentos(admin.id, CategoriaEquipamento.GUINDASTE, 1)
    pausa = Pausa()
    erros: list[BaseException] = []

    def primeira() -> None:
        try:
            AdicionarEquipamentos(observar(fabrica, antes_do_commit=pausa), relogio()).executar(
                comando
            )
        except BaseException as erro:  # noqa: BLE001
            erros.append(erro)

    t1 = threading.Thread(target=primeira, daemon=True)
    t1.start()
    pausa.esperar_chegar()  # a primeira já leu e inseriu, mas ainda não confirmou

    segunda = Paralela(
        lambda avisar: AdicionarEquipamentos(
            observar(fabrica, ao_abrir=avisar), relogio()
        ).executar(comando)
    )
    segunda.esperar_presa(engine)  # prova: a segunda ESPERA a primeira (sem a trava, não espera)
    pausa.liberar()
    t1.join(15)
    segunda.terminar()

    assert not erros and segunda.erro is None, (erros, segunda.erro)
    nomes = [n for (n,) in consultar(engine, "SELECT nome FROM equipamento ORDER BY nome")]
    assert nomes == ["Guindaste 1", "Guindaste 2"]
