"""Apoio dos testes da B5: terminal gravado, comando de chegada e observação da unidade de trabalho.

Os testes de B5 chamam os casos de uso de verdade, sobre o PostgreSQL migrado. Quem confere é uma
consulta SQL em conexão própria (o que ficou confirmado) ou outro caso de uso (o que se vê ao
reabrir). Nada de mock de banco.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta
from typing import Any
from uuid import UUID

from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.application.autenticacao import Credencial
from app.application.casos_de_uso import ComandoRegistrarChegada, DadosDoMotorista
from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho
from app.core.config import Settings
from app.core.tempo import RelogioFixo
from app.domain.tipos import CaracteristicaCarga as C
from app.domain.tipos import TipoOperacao
from app.infrastructure.seguranca.senha import ServicoDeSenhaArgon2
from app.main import create_app
from tests.integration.apoio_b4 import T0, Terminal, consultar, gravar_terminal, montar_terminal

__all__ = [
    "LOGINS",
    "SENHA",
    "SENHAS_DE_TESTE",
    "SEGREDO",
    "T0",
    "app_com_acesso",
    "UowObservada",
    "comando_chegada",
    "contar",
    "credenciar",
    "entrar",
    "estado_da_operacao",
    "observar",
    "preparar",
    "relogio",
]


def relogio(minutos: float = 120) -> RelogioFixo:
    """Relógio fixo, depois do ``T0`` das operações que os testes de domínio montam."""
    return RelogioFixo(T0 + timedelta(minutes=minutos))


def preparar(fabrica: FabricaDeUnidadeDeTrabalho, t: Terminal | None = None) -> Terminal:
    """Grava a equipe e os recursos do terminal de teste (e as operações já criadas nele)."""
    t = t or montar_terminal()
    gravar_terminal(fabrica, t)
    return t


def comando_chegada(t: Terminal, **sobrescritas: Any) -> ComandoRegistrarChegada:
    base = ComandoRegistrarChegada(
        placa="ABC1D23",
        transportadora="Rota Sul",
        motorista=DadosDoMotorista("João Silva", "123.456.789-00"),
        descricao_carga="Soja a granel",
        caracteristicas=[C.COMUM],
        tipo=TipoOperacao.DESCARGA,
        documentacao_regular=True,
        exige_inspecao=False,
        responsavel_id=t.recepcao.id,
    )
    return replace(base, **sobrescritas)


def contar(engine: Engine, tabela: str, onde: str = "true") -> int:
    return consultar(engine, f"SELECT count(*) FROM {tabela} WHERE {onde}")[0][0]


def estado_da_operacao(engine: Engine, operacao_id: UUID) -> tuple[str, int]:
    """(estado, versão) confirmados no banco."""
    return consultar(
        engine, "SELECT estado::text, versao FROM operacao WHERE id = :i", i=operacao_id
    )[0]


class UowObservada:
    """Embrulha uma unidade de trabalho para os testes de concorrência.

    ``ao_abrir(uow)`` roda logo depois de abrir (para saber o processo do banco) e
    ``antes_do_commit()`` roda antes de confirmar: o teste segura a primeira unidade ali, com as
    travas e as linhas ainda não confirmadas, enquanto a segunda corre. Se ``antes_do_commit``
    levantar, a unidade é desfeita ao sair do ``with`` (a "primeira desiste").
    """

    def __init__(
        self,
        uow: Any,
        *,
        ao_abrir: Callable[[Any], None] | None = None,
        antes_do_commit: Callable[[], None] | None = None,
    ) -> None:
        self._uow = uow
        self._ao_abrir = ao_abrir
        self._antes_do_commit = antes_do_commit

    def __enter__(self) -> UowObservada:
        self._uow.__enter__()
        if self._ao_abrir is not None:
            self._ao_abrir(self._uow)
        return self

    def __exit__(self, *args: Any) -> None:
        return self._uow.__exit__(*args)

    def commit(self) -> None:
        if self._antes_do_commit is not None:
            self._antes_do_commit()
        self._uow.commit()

    def rollback(self) -> None:
        self._uow.rollback()

    def __getattr__(self, nome: str) -> Any:
        return getattr(self._uow, nome)


def observar(fabrica: FabricaDeUnidadeDeTrabalho, **ganchos: Any) -> FabricaDeUnidadeDeTrabalho:
    return lambda: UowObservada(fabrica(), **ganchos)  # type: ignore[return-value]


class Pausa:
    """Segura uma unidade de trabalho antes do commit até o teste mandar seguir."""

    def __init__(self, *, desistir: bool = False) -> None:
        self.chegou = threading.Event()
        self._seguir = threading.Event()
        self._desistir = desistir

    def __call__(self) -> None:
        self.chegou.set()
        assert self._seguir.wait(15), "o teste não liberou a unidade pausada"
        if self._desistir:
            raise RuntimeError("desistiu")

    def liberar(self) -> None:
        self._seguir.set()

    def esperar_chegar(self) -> None:
        assert self.chegou.wait(15), "a primeira unidade não chegou ao ponto de confirmar"


# --- autenticação nos testes de API (D5-R) -----------------------------------------------------
SENHA = "senha-de-teste-123"
SEGREDO = "segredo-de-teste-com-mais-de-trinta-e-dois-caracteres"
LOGINS = {
    "recepcao": "rita",
    "inspetor": "iago",
    "operador": "otavio",
    "operador_so_carga": "olga",
    "supervisor": "sonia",
    "administrador": "adriano",
}
# Parâmetros mínimos do Argon2id: só para a suíte rodar rápido (produção usa o padrão).
_HASHER_BARATO = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
SENHAS_DE_TESTE = ServicoDeSenhaArgon2(_HASHER_BARATO)


def credenciar(fabrica: FabricaDeUnidadeDeTrabalho, t: Terminal, relogio_: RelogioFixo) -> None:
    """Dá login e senha (``SENHA``) a cada funcionário do terminal de teste."""
    agora = relogio_.agora()
    senha_hash = SENHAS_DE_TESTE.gerar_hash(SENHA)
    with fabrica() as uow:
        for atributo, login in LOGINS.items():
            funcionario = getattr(t, atributo)
            uow.credenciais.adicionar(
                Credencial(
                    funcionario_id=funcionario.id,
                    login=login,
                    senha_hash=senha_hash,
                    senha_alterada_em=agora - timedelta(days=1),
                    criada_em=agora - timedelta(days=1),
                )
            )
        uow.commit()


def app_com_acesso(fabrica: FabricaDeUnidadeDeTrabalho, relogio_: RelogioFixo, **opcoes: Any):
    return create_app(
        settings=Settings(_env_file=None, env="test", auth_secret_key=SEGREDO, **opcoes),
        relogio=relogio_,
        fabrica_de_uow=fabrica,
        servico_de_senha=SENHAS_DE_TESTE,
    )


def entrar(http: TestClient, login: str, senha: str = SENHA) -> dict[str, str]:
    """Faz o login pela API e devolve o cabeçalho ``Authorization`` pronto."""
    r = http.post("/api/v1/auth/login", json={"login": login, "senha": senha})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}
