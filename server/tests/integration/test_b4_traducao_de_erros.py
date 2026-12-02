"""Tradução das recusas do PostgreSQL: cada restrição mapeada é provocada de verdade.

Nenhum erro é fabricado: cada caso viola a restrição no banco real e confere (1) a classe do erro,
(2) que o nome técnico fica em ``restricao`` e (3) que a mensagem não vaza SQL nem nomes internos.
Um teste de cobertura lê o catálogo do banco e falha se uma restrição nova não tiver tradução.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.application.erros import (
    ConflitoDeConcorrencia,
    ConflitoDeVersao,
    ErroDePersistencia,
    ReferenciaInexistente,
    RegistroDuplicado,
    ViolacaoDeIntegridade,
)
from app.domain.tipos import CaracteristicaCarga, EstadoCaminhao
from app.infrastructure.db.modelos import OperacaoModelo, PoliticaFilaPesoModelo
from app.infrastructure.db.traducao_de_erros import (
    ESPECIFICAS,
    _rotulo_da_chave_estrangeira,
    traduzindo_erros,
)
from tests.integration.apoio_b4 import consultar

PROIBIDO_NA_MENSAGEM = (
    "uq_", "trg_", "fk_", "ck_", "pk_", "violates", "constraint", "INSERT", "UPDATE", "DELETE",
    "SELECT", "alocacao", "interrupcao", "historico_evento", "operacao_id",
)  # fmt: skip


def recusa(sessao: Session, acao: Callable[[], object]) -> Exception:
    """Executa ``acao`` num savepoint, pela tradução, e devolve o erro (que deve existir)."""
    try:
        with traduzindo_erros(), sessao.begin_nested():
            acao()
            sessao.flush()
    except Exception as erro:  # noqa: BLE001
        return erro
    raise AssertionError("o banco deveria ter recusado, mas aceitou")


def _sql(sessao: Session, comando: str, **parametros: object) -> Callable[[], object]:
    return lambda: sessao.execute(text(comando), parametros)


# Para cada restrição traduzida: como violá-la. A montagem fica fora da ação (é aceita pelo banco).
def _placa(c, s):
    c.caminhao(placa="DUP0001")
    return lambda: c.caminhao(placa="DUP0001")


def _transportadora_repetida(c, s):
    c.transportadora(nome="Rota Norte")
    return lambda: c.transportadora(nome="  rota   NORTE ")  # mesmo nome, outra grafia


def _motorista_repetido(c, s):
    c.motorista(documento="12345678900")
    return lambda: c.motorista(documento="12345678900")


def _codigo_de_vaga_repetido(c, s):
    c.vaga(codigo="P-01")
    return lambda: c.vaga(codigo=" p-01 ")


def _codigo_de_doca_repetido(c, s):
    c.doca(codigo="D-01")
    return lambda: c.doca(codigo=" d-01 ")


def _login_repetido(c, s):
    from datetime import datetime, timezone

    from app.infrastructure.db.modelos import CredencialModelo

    def criar():
        func = c.funcionario()
        c._salvar(
            CredencialModelo(
                funcionario_id=func.id,
                login="ana.souza",
                senha_hash="$argon2id$x",
                senha_alterada_em=datetime.now(timezone.utc),
                criada_em=datetime.now(timezone.utc),
            )
        )

    criar()
    return criar


def _ocorrencia_de_documentacao_aberta_duplicada(c, s):
    from app.domain.tipos import TipoOcorrencia

    op = c.operacao()
    c.ocorrencia(op, tipo=TipoOcorrencia.DOCUMENTACAO_IRREGULAR)
    return lambda: c.ocorrencia(op, tipo=TipoOcorrencia.DOCUMENTACAO_IRREGULAR)


def _operacao_ativa(c, s):
    cam = c.caminhao()
    c.operacao(caminhao_id=cam.id)
    return lambda: c.operacao(caminhao_id=cam.id)


def _interrupcao_aberta(c, s):
    op = c.operacao()
    c.interrupcao(c.ocorrencia(op))
    segunda = c.ocorrencia(op)
    return lambda: c.interrupcao(segunda)


def _recurso_ja_alocado(tipo: str):
    def montar(c, s):
        recurso = getattr(c, tipo)()
        c.alocar(c.operacao(), **{f"{tipo}_id": recurso.id})
        outra = c.operacao()
        return lambda: c.alocar(outra, **{f"{tipo}_id": recurso.id})

    return montar


def _operacao_ja_tem(tipo: str):
    def montar(c, s):
        op = c.operacao()
        c.alocar(op, **{f"{tipo}_id": getattr(c, tipo)().id})
        outro = getattr(c, tipo)()
        return lambda: c.alocar(op, **{f"{tipo}_id": outro.id})

    return montar


def _alocar_em_manutencao(c, s):
    v = c.vaga(em_manutencao=True)
    op = c.operacao()
    return lambda: c.alocar(op, vaga_id=v.id)


def _manutencao_de_ocupado(tipo: str):
    def montar(c, s):
        r = getattr(c, tipo)()
        c.alocar(c.operacao(), **{f"{tipo}_id": r.id})
        return _sql(s, f"UPDATE {tipo} SET em_manutencao = true WHERE id = :i", i=r.id)

    return montar


def _desativar_ocupado(tipo: str):
    def montar(c, s):
        r = getattr(c, tipo)()
        c.alocar(c.operacao(), **{f"{tipo}_id": r.id})
        return _sql(s, f"UPDATE {tipo} SET ativo = false WHERE id = :i", i=r.id)

    return montar


def _evento_imutavel(c, s):
    e = c.evento(c.operacao())
    return _sql(s, "UPDATE historico_evento SET descricao = 'x' WHERE id = :i", i=e.id)


def _inspecao_imutavel(c, s):
    i = c.inspecao(c.operacao())
    return _sql(s, "UPDATE inspecao SET resultado = 'x' WHERE id = :i", i=i.id)


def _politica_imutavel(c, s):
    c.politica()
    return _sql(s, "UPDATE politica_fila SET bonus_por_minuto = 9")


def _peso_imutavel(c, s):
    p = c.politica()
    s.add(
        PoliticaFilaPesoModelo(
            politica_id=p.id, caracteristica=CaracteristicaCarga.PERIGOSA, peso=3
        )
    )
    s.flush()
    return _sql(s, "UPDATE politica_fila_peso SET peso = 1")


def _alocacao_historico(c, s):
    a = c.alocar(c.operacao(), doca_id=c.doca().id)
    return _sql(s, "DELETE FROM alocacao WHERE id = :i", i=a.id)


def _interrupcao_historico(c, s):
    i = c.interrupcao(c.ocorrencia(c.operacao()))
    return _sql(s, "DELETE FROM interrupcao WHERE ocorrencia_id = :i", i=i.ocorrencia_id)


CASOS: dict[str, Callable] = {
    "uq_caminhao_placa": _placa,
    "uq_transportadora_nome_normalizado": _transportadora_repetida,
    "uq_motorista_documento": _motorista_repetido,
    "uq_vaga_codigo_normalizado": _codigo_de_vaga_repetido,
    "uq_doca_codigo_normalizado": _codigo_de_doca_repetido,
    "uq_credencial_login": _login_repetido,
    "uq_ocorrencia_documentacao_aberta": _ocorrencia_de_documentacao_aberta_duplicada,
    "uq_operacao_ativa_por_caminhao": _operacao_ativa,
    "uq_interrupcao_aberta_por_operacao": _interrupcao_aberta,
    "uq_alocacao_vaga_aberta": _recurso_ja_alocado("vaga"),
    "uq_alocacao_doca_aberta": _recurso_ja_alocado("doca"),
    "uq_alocacao_equipamento_aberto": _recurso_ja_alocado("equipamento"),
    "uq_alocacao_operacao_vaga_aberta": _operacao_ja_tem("vaga"),
    "uq_alocacao_operacao_doca_aberta": _operacao_ja_tem("doca"),
    "uq_alocacao_operacao_equipamento_aberto": _operacao_ja_tem("equipamento"),
    "trg_alocacao_recurso_em_servico": _alocar_em_manutencao,
    "trg_vaga_manutencao": _manutencao_de_ocupado("vaga"),
    "trg_doca_manutencao": _manutencao_de_ocupado("doca"),
    "trg_equipamento_manutencao": _manutencao_de_ocupado("equipamento"),
    "trg_vaga_desativar": _desativar_ocupado("vaga"),
    "trg_doca_desativar": _desativar_ocupado("doca"),
    "trg_equipamento_desativar": _desativar_ocupado("equipamento"),
    "trg_historico_evento_imutavel": _evento_imutavel,
    "trg_inspecao_imutavel": _inspecao_imutavel,
    "trg_politica_fila_imutavel": _politica_imutavel,
    "trg_politica_fila_peso_imutavel": _peso_imutavel,
    "trg_alocacao_historico": _alocacao_historico,
    "trg_interrupcao_historico": _interrupcao_historico,
}


def test_todo_caso_tem_traducao_e_toda_traducao_tem_caso():
    assert set(CASOS) == set(ESPECIFICAS)


@pytest.mark.parametrize("restricao", sorted(CASOS))
def test_cada_restricao_vira_o_erro_certo_sem_vazar_detalhes(c, sessao, restricao):
    erro = recusa(sessao, CASOS[restricao](c, sessao))
    classe, mensagem = ESPECIFICAS[restricao]
    assert type(erro) is classe, f"{restricao} virou {type(erro).__name__}: {erro}"
    assert erro.restricao == restricao  # só para log
    assert str(erro) == erro.mensagem == mensagem
    for termo in PROIBIDO_NA_MENSAGEM:
        assert termo not in str(erro), f"a mensagem de {restricao} vaza {termo!r}"
    assert isinstance(erro.__cause__, DBAPIError)  # a causa original fica encadeada para o log
    assert erro.codigo and erro.codigo.isupper()


class TestCoberturaDoCatalogo:
    """Falha quando uma migração futura cria uma restrição sem decidir como traduzi-la."""

    # Garantida pela chave primária de ``ocorrencia`` (id já é único): nunca é violada sozinha.
    IMPLICITAS = {"uq_ocorrencia_id_operacao_id"}

    def test_indices_unicos_e_gatilhos_tem_traducao_explicita(self, engine):
        unicos = {
            n
            for (n,) in consultar(
                engine,
                "SELECT indexname FROM pg_indexes WHERE schemaname = 'public'"
                " AND tablename <> 'alembic_version'"
                " AND indexdef LIKE 'CREATE UNIQUE INDEX%' AND indexname NOT LIKE 'pk\\_%'",
            )
        }
        gatilhos = {
            n for (n,) in consultar(engine, "SELECT tgname FROM pg_trigger WHERE NOT tgisinternal")
        }
        exigidas = (unicos | gatilhos) - self.IMPLICITAS
        assert exigidas <= set(ESPECIFICAS), exigidas - set(ESPECIFICAS)
        assert unicos >= {n for n in ESPECIFICAS if n.startswith("uq_")}

    def test_chaves_estrangeiras_tem_rotulo(self, engine):
        nomes = [
            n
            for (n,) in consultar(
                engine,
                "SELECT conname FROM pg_constraint WHERE contype = 'f'"
                " AND connamespace = 'public'::regnamespace",
            )
        ]
        assert len(nomes) > 20
        sem_rotulo = [n for n in nomes if _rotulo_da_chave_estrangeira(n) is None]
        assert not sem_rotulo

    def test_checks_e_chaves_primarias_seguem_a_convencao(self, engine):
        # Só o esquema da aplicação: ignora domínios do information_schema e a tabela do Alembic.
        base = (
            "SELECT c.conname FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid"
            " WHERE c.connamespace = 'public'::regnamespace AND t.relname <> 'alembic_version'"
            " AND c.contype = "
        )
        checks = consultar(engine, base + "'c'")
        pks = consultar(engine, base + "'p'")
        assert checks and all(n.startswith("ck_") for (n,) in checks), checks
        assert pks and all(n.startswith("pk_") for (n,) in pks), pks


class TestPorTipoDeViolacao:
    def test_chave_estrangeira_diz_qual_registro_nao_existe(self, c, sessao):
        erro = recusa(sessao, lambda: c.operacao(motorista_id=uuid4()))
        assert type(erro) is ReferenciaInexistente
        assert str(erro) == "O registro de motorista informado não existe."
        assert erro.restricao.startswith("fk_")

    @pytest.mark.parametrize(
        "campo, rotulo",
        [("caminhao_id", "caminhão"), ("responsavel_id", "funcionário")],
    )
    def test_rotulo_pelo_registro_apontado(self, c, sessao, campo, rotulo):
        erro = recusa(sessao, lambda: c.operacao(**{campo: uuid4()}))
        assert rotulo in str(erro)

    def test_check_vira_violacao_generica_de_integridade(self, c, sessao):
        erro = recusa(sessao, lambda: c.transportadora(nome="   "))
        assert type(erro) is ViolacaoDeIntegridade
        assert erro.restricao.startswith("ck_")
        assert "ck_" not in str(erro) and "nome" not in str(erro)

    def test_chave_primaria_repetida(self, c, sessao):
        t = c.transportadora(nome="Outra Transportadora")
        erro = recusa(sessao, lambda: sessao.execute(
            text("INSERT INTO transportadora (id, nome) VALUES (:i, 'x')"), {"i": t.id}
        ))  # fmt: skip
        assert type(erro) is RegistroDuplicado and erro.restricao.startswith("pk_")


class TestOQueNaoSeTraduz:
    """Erro inesperado sobe como veio: traduzir tudo esconderia defeitos."""

    def test_not_null_nao_e_traduzido(self, sessao):
        erro = recusa(
            sessao, _sql(sessao, "INSERT INTO area (id, nome) VALUES (gen_random_uuid(), NULL)")
        )
        assert isinstance(erro, IntegrityError) and not isinstance(erro, ErroDePersistencia)

    def test_divisao_por_zero_nao_e_traduzida(self, sessao):
        erro = recusa(sessao, _sql(sessao, "SELECT 1 / 0"))
        assert isinstance(erro, DBAPIError) and not isinstance(erro, ErroDePersistencia)

    def test_sql_invalido_nao_e_traduzido(self, sessao):
        erro = recusa(sessao, _sql(sessao, "SELEC 1"))
        assert isinstance(erro, DBAPIError) and not isinstance(erro, ErroDePersistencia)

    def test_excecao_que_nao_e_do_banco_passa_intacta(self):
        class Minha(Exception):
            pass

        with pytest.raises(Minha), traduzindo_erros():
            raise Minha


class TestConcorrencia:
    def test_versao_conflitante_vira_conflito_de_versao(self, c, sessao, engine):
        op = c.operacao()
        sessao.commit()
        with Session(engine) as a, Session(engine) as b:
            da_a, da_b = a.get(OperacaoModelo, op.id), b.get(OperacaoModelo, op.id)
            da_a.estado = EstadoCaminhao.NO_PATIO
            a.commit()
            da_b.estado = EstadoCaminhao.AGUARDANDO_INSPECAO
            with pytest.raises(ConflitoDeVersao) as info, traduzindo_erros():
                b.commit()
        assert isinstance(info.value, ConflitoDeConcorrencia)
        assert isinstance(info.value.__cause__, StaleDataError)
        assert "tente" in str(info.value).lower() or "recarregue" in str(info.value).lower()

    def test_tempo_de_espera_por_trava_esgotado(self, c, sessao, engine):
        c.vaga()
        sessao.commit()
        with engine.connect() as a, engine.connect() as b:
            ta = a.begin()
            a.execute(text("SELECT id FROM vaga FOR UPDATE"))
            tb = b.begin()
            b.execute(text("SET LOCAL lock_timeout = '150ms'"))
            with pytest.raises(ConflitoDeConcorrencia) as info, traduzindo_erros():
                b.execute(text("SELECT id FROM vaga FOR UPDATE"))
            tb.rollback()
            ta.rollback()
        assert info.value.restricao is None

    def test_falha_de_serializacao(self, c, sessao, engine):
        c.vaga()
        sessao.commit()
        with engine.connect() as a, engine.connect() as b:
            a.execution_options(isolation_level="REPEATABLE READ")
            b.execution_options(isolation_level="REPEATABLE READ")
            ta, tb = a.begin(), b.begin()
            a.execute(text("SELECT count(*) FROM vaga"))
            b.execute(text("SELECT count(*) FROM vaga"))
            a.execute(text("UPDATE vaga SET codigo = 'A'"))
            ta.commit()
            with pytest.raises(ConflitoDeConcorrencia), traduzindo_erros():
                b.execute(text("UPDATE vaga SET codigo = 'B'"))
            tb.rollback()

    def test_deadlock_detectado_pelo_banco(self, c, sessao, engine):
        c.vaga(codigo="V1")
        c.vaga(codigo="V2")
        sessao.commit()
        passo = threading.Barrier(2, timeout=10)
        erros: list[BaseException | None] = [None, None]

        def disputa(i: int, primeiro: str, segundo: str) -> None:
            try:
                with engine.connect() as con, con.begin():
                    con.execute(text("SET LOCAL deadlock_timeout = '100ms'"))
                    con.execute(text(f"SELECT 1 FROM vaga WHERE codigo = '{primeiro}' FOR UPDATE"))
                    passo.wait()
                    with traduzindo_erros():
                        con.execute(
                            text(f"SELECT 1 FROM vaga WHERE codigo = '{segundo}' FOR UPDATE")
                        )
            except BaseException as erro:  # noqa: BLE001
                erros[i] = erro

        threads = [
            threading.Thread(target=disputa, args=(0, "V1", "V2")),
            threading.Thread(target=disputa, args=(1, "V2", "V1")),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(20)
        vencidas = [e for e in erros if e is not None]
        assert len(vencidas) == 1, erros  # o banco derruba exatamente uma das duas
        assert isinstance(vencidas[0], ConflitoDeConcorrencia)
