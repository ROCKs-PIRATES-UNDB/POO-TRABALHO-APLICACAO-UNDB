"""Montagem de dados para os testes de banco, e utilitários de violação e concorrência."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.domain.tipos import (
    CaracteristicaCarga,
    EstadoCaminhao,
    FuncaoFuncionario,
    ImpactoOcorrencia,
    SeveridadeOcorrencia,
    TipoEvento,
    TipoOcorrencia,
    TipoOperacao,
)
from app.infrastructure.db.modelos import (
    AlocacaoModelo,
    AreaModelo,
    CaminhaoModelo,
    DocaModelo,
    EquipamentoModelo,
    EventoHistoricoModelo,
    FuncionarioModelo,
    InspecaoModelo,
    InterrupcaoModelo,
    MotoristaModelo,
    OcorrenciaModelo,
    OperacaoModelo,
    PoliticaFilaModelo,
    TransportadoraModelo,
    VagaModelo,
)

T0 = datetime(2026, 1, 5, 8, 0, tzinfo=timezone.utc)


class Cenario:
    """Cria linhas válidas com padrões simples; cada método aceita sobrescritas (kwargs)."""

    def __init__(self, sessao: Session) -> None:
        self.s = sessao
        self._n = 0
        # Criados já na montagem: se nascessem dentro de um savepoint desfeito por ``violacao``,
        # o objeto guardado aqui apontaria para uma linha que não existe mais.
        self._transportadora: TransportadoraModelo = self.transportadora()
        self._area: AreaModelo = self.area()

    def _proximo(self) -> int:
        self._n += 1
        return self._n

    def _salvar(self, obj):  # noqa: ANN001, ANN202
        self.s.add(obj)
        self.s.flush()
        return obj

    # --- cadastro ----------------------------------------------------------------------------
    def transportadora(self, **kw: Any) -> TransportadoraModelo:
        return self._salvar(TransportadoraModelo(**{"nome": "Rota Sul", **kw}))

    def motorista(self, **kw: Any) -> MotoristaModelo:
        n = self._proximo()
        return self._salvar(
            MotoristaModelo(**{"nome": f"Motorista {n}", "documento": f"DOC{n}", **kw})
        )

    def funcionario(self, **kw: Any) -> FuncionarioModelo:
        n = self._proximo()
        dados = {
            "nome": f"Funcionário {n}",
            "funcao": FuncaoFuncionario.OPERADOR,
            "habilitacoes": [TipoOperacao.CARGA, TipoOperacao.DESCARGA],
        }
        return self._salvar(FuncionarioModelo(**{**dados, **kw}))

    def caminhao(self, **kw: Any) -> CaminhaoModelo:
        if "transportadora_id" not in kw:
            kw["transportadora_id"] = self._transportadora.id
        return self._salvar(CaminhaoModelo(**{"placa": f"TST{self._proximo():04d}", **kw}))

    # --- recursos ----------------------------------------------------------------------------
    def area(self, **kw: Any) -> AreaModelo:
        return self._salvar(AreaModelo(**{"nome": f"Área {self._proximo()}", **kw}))

    def _area_padrao(self) -> UUID:
        return self._area.id

    def vaga(self, **kw: Any) -> VagaModelo:
        kw.setdefault("area_id", self._area_padrao())
        return self._salvar(VagaModelo(**{"codigo": f"V{self._proximo():02d}", **kw}))

    def doca(self, **kw: Any) -> DocaModelo:
        kw.setdefault("area_id", self._area_padrao())
        return self._salvar(DocaModelo(**{"codigo": f"D{self._proximo():02d}", **kw}))

    def equipamento(self, **kw: Any) -> EquipamentoModelo:
        return self._salvar(EquipamentoModelo(**{"nome": f"Equip {self._proximo()}", **kw}))

    # --- operação e alocação -----------------------------------------------------------------
    def operacao(self, **kw: Any) -> OperacaoModelo:
        dados: dict[str, Any] = {
            "tipo": TipoOperacao.DESCARGA,
            "descricao_carga": "Carga de teste",
            "caracteristicas": [CaracteristicaCarga.COMUM],
            "chegada_em": T0,
            "estado": EstadoCaminhao.AGUARDANDO_ENTRADA,
            "documentacao_regular": True,
        }
        dados.update(kw)
        if "caminhao_id" not in dados:
            dados["caminhao_id"] = self.caminhao().id
        if "motorista_id" not in dados:
            dados["motorista_id"] = self.motorista().id
        dados.setdefault("transportadora_id", self._transportadora.id)
        estado = dados["estado"]
        if estado is EstadoCaminhao.EM_OPERACAO:
            dados.setdefault("iniciada_em", T0 + timedelta(minutes=5))
            dados.setdefault("trecho_iniciado_em", T0 + timedelta(minutes=5))
        return self._salvar(OperacaoModelo(**dados))

    def alocar(self, operacao: OperacaoModelo, **recurso: UUID) -> AlocacaoModelo:
        """``alocar(op, doca_id=...)``: abre uma alocação."""
        return self._salvar(
            AlocacaoModelo(
                operacao_id=operacao.id, alocada_em=T0 + timedelta(minutes=10), **recurso
            )
        )

    # --- registros da operação ---------------------------------------------------------------
    def evento(self, operacao: OperacaoModelo, **kw: Any) -> EventoHistoricoModelo:
        dados = {
            "operacao_id": operacao.id,
            "tipo": TipoEvento.CHEGADA,
            "descricao": "Chegada registrada",
            "ocorrido_em": T0,
        }
        return self._salvar(EventoHistoricoModelo(**{**dados, **kw}))

    def inspecao(self, operacao: OperacaoModelo, **kw: Any) -> InspecaoModelo:
        dados = {
            "operacao_id": operacao.id,
            "resultado": "Aprovada",
            "aprovado": True,
            "realizada_em": T0,
        }
        return self._salvar(InspecaoModelo(**{**dados, **kw}))

    def ocorrencia(self, operacao: OperacaoModelo, **kw: Any) -> OcorrenciaModelo:
        dados = {
            "operacao_id": operacao.id,
            "tipo": TipoOcorrencia.ATRASO,
            "descricao": "Atraso na doca",
            "criada_em": T0,
            "severidade": SeveridadeOcorrencia.MEDIA,
            "impacto": ImpactoOcorrencia.OPERACAO,
        }
        return self._salvar(OcorrenciaModelo(**{**dados, **kw}))

    def interrupcao(self, ocorrencia: OcorrenciaModelo, **kw: Any) -> InterrupcaoModelo:
        dados = {
            "ocorrencia_id": ocorrencia.id,
            "operacao_id": ocorrencia.operacao_id,
            "interrompida_em": T0 + timedelta(minutes=20),
            "minutos_operados": 15,
        }
        return self._salvar(InterrupcaoModelo(**{**dados, **kw}))

    def politica(self, **kw: Any) -> PoliticaFilaModelo:
        dados = {"bonus_por_minuto": 0.5, "definida_em": T0}
        return self._salvar(PoliticaFilaModelo(**{**dados, **kw}))


def nova_id() -> UUID:
    return uuid4()


def violacao(sessao: Session, acao: Callable[[], object]) -> str:
    """Executa ``acao`` num savepoint e devolve o NOME da restrição violada.

    Falha se a ação for aceita. Quem checa o nome garante que o banco recusou pelo motivo
    certo, e não por outro erro qualquer.
    """
    try:
        with sessao.begin_nested():
            acao()
            sessao.flush()
    except DBAPIError as erro:
        nome = getattr(erro.orig.diag, "constraint_name", None)  # type: ignore[union-attr]
        assert nome, f"erro sem nome de restrição: {erro.orig}"
        return nome
    raise AssertionError("o banco deveria ter recusado, mas aceitou")


def aceita(sessao: Session, acao: Callable[[], object]) -> None:
    with sessao.begin_nested():
        acao()
        sessao.flush()


# --- concorrência ---------------------------------------------------------------------------
def _esperar_bloqueio(engine: Engine, pid: int, limite: float = 10.0) -> None:
    """Espera o backend ``pid`` ficar preso numa trava (esperando outra transação)."""
    fim = time.monotonic() + limite
    with engine.connect() as con:
        while time.monotonic() < fim:
            espera = con.execute(
                text("SELECT wait_event_type FROM pg_stat_activity WHERE pid = :pid"), {"pid": pid}
            ).scalar()
            if espera == "Lock":
                return
            time.sleep(0.02)
    raise AssertionError("a segunda transação não ficou bloqueada esperando a primeira")


def corrida(
    engine: Engine,
    primeira: Callable[[Any], None],
    segunda: Callable[[Any], None],
) -> BaseException | None:
    """Duas transações em conexões diferentes.

    A ``primeira`` executa e FICA ABERTA; a ``segunda`` começa depois, tem de ficar bloqueada
    esperando a primeira; só então a primeira confirma. Devolve o erro da segunda (ou ``None``
    se ela terminou sem erro). A ordem e o bloqueio são verificados, não supostos.
    """
    resultado: dict[str, BaseException | None] = {"erro": None}
    pid_segunda: dict[str, int] = {}
    pronto = threading.Event()

    con1 = engine.connect()
    t1 = con1.begin()
    try:
        primeira(con1)

        def rodar_segunda() -> None:
            with engine.connect() as con2:
                pid_segunda["pid"] = con2.connection.dbapi_connection.info.backend_pid  # type: ignore[union-attr]
                pronto.set()
                try:
                    with con2.begin():
                        segunda(con2)
                except BaseException as erro:  # noqa: BLE001
                    resultado["erro"] = erro

        thread = threading.Thread(target=rodar_segunda)
        thread.start()
        assert pronto.wait(10)
        _esperar_bloqueio(engine, pid_segunda["pid"])
        t1.commit()
        thread.join(15)
        assert not thread.is_alive()
    finally:
        if t1.is_active:
            t1.rollback()
        con1.close()
    return resultado["erro"]


def nome_da_restricao(erro: BaseException | None) -> str | None:
    original = getattr(erro, "orig", None)
    return getattr(getattr(original, "diag", None), "constraint_name", None)
