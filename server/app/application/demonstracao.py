"""Recursos de DEMONSTRAÇÃO do terminal (B9): áreas, vagas, docas e equipamentos.

Só roda por comando explícito (``python -m app.cli carregar-recursos-demonstracao``): nunca na
subida da API nem na migração. NÃO cria funcionário nem credencial (nenhum usuário ou senha
padrão existe no projeto: o primeiro administrador nasce por ``criar-administrador``).

Os números e nomes abaixo são de demonstração e não representam o terminal real; o terminal de
verdade cadastra os próprios recursos. É idempotente: cada item é identificado pelo nome (área,
equipamento) ou pelo código (vaga, doca), sem distinguir maiúsculas, e só o que falta é criado.
Um recurso já DESATIVADO (RF10) conta como existente: não é recriado nem reativado.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from app.application.invariantes import confirmar_se_consistente
from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho
from app.core.tempo import Relogio
from app.domain.contexto import Contexto
from app.domain.recursos import Area, Doca, Equipamento, Recursos, Vaga
from app.domain.tipos import CategoriaEquipamento, TipoOperacao, TipoRecurso

# (nome, refrigerada, autorizada para carga perigosa)
AREAS = (
    ("Pátio A", False, False),
    ("Câmara fria", True, False),
    ("Área de perigosos", False, True),
)
# (código, área)
VAGAS = (
    ("V-01", "Pátio A"),
    ("V-02", "Pátio A"),
    ("V-03", "Pátio A"),
    ("V-04", "Câmara fria"),
    ("V-05", "Câmara fria"),
    ("V-06", "Área de perigosos"),
)
# (código, área, tipo de operação que aceita; None = carga e descarga)
DOCAS = (
    ("D-01", "Pátio A", None),
    ("D-02", "Pátio A", TipoOperacao.DESCARGA),
    ("D-03", "Câmara fria", None),
    ("D-04", "Área de perigosos", None),
)


# (nome, aceita carga frágil)
def categoria_pelo_nome(nome: str) -> CategoriaEquipamento | None:
    """Categoria dos equipamentos de demonstração, pelo nome (RF10); outros ficam sem categoria."""
    primeira = nome.split(" ", 1)[0].upper()
    return CategoriaEquipamento.__members__.get(primeira)


EQUIPAMENTOS = (
    ("Empilhadeira 1", False),
    ("Empilhadeira 2", True),
    ("Ponte rolante 1", False),
)


@dataclass(frozen=True)
class ResultadoDaDemonstracao:
    areas: int
    vagas: int
    docas: int
    equipamentos: int

    @property
    def total(self) -> int:
        return self.areas + self.vagas + self.docas + self.equipamentos


def _chave(texto: str) -> str:
    return " ".join(texto.split()).upper()


def chaves_de_recursos(ativos: Iterable[str], recursos: Recursos, tipo: TipoRecurso) -> set[str]:
    """Os códigos (vaga, doca) ou nomes (equipamento) que o seed NÃO deve criar: os dos recursos
    ativos e os dos já desativados (``Recursos.retirados``). Um recurso desativado não volta e
    seu código não é reaproveitado, porque o histórico ainda aponta para ele."""
    return {_chave(a) for a in ativos} | {_chave(r) for r in recursos.retirados.get(tipo, ())}


class CarregarRecursosDeDemonstracao:
    def __init__(self, fabrica: FabricaDeUnidadeDeTrabalho, relogio: Relogio) -> None:
        self._fabrica = fabrica
        self._relogio = relogio

    def executar(self) -> ResultadoDaDemonstracao:
        ctx = Contexto(instante=self._relogio.agora())
        with self._fabrica() as uow:
            recursos = uow.recursos.carregar(bloquear=True)
            areas = {_chave(a.nome): a for a in recursos.areas}
            criadas = {"areas": 0, "vagas": 0, "docas": 0, "equipamentos": 0}
            for nome, refrigerada, perigosa in AREAS:
                if _chave(nome) not in areas:
                    area = Area(ctx.novo_id(), nome, refrigerada, perigosa)
                    recursos.areas.append(area)
                    areas[_chave(nome)] = area
                    criadas["areas"] += 1
            vagas = chaves_de_recursos(
                (v.codigo for v in recursos.vagas), recursos, TipoRecurso.VAGA
            )
            for codigo, nome_area in VAGAS:
                if _chave(codigo) not in vagas:
                    recursos.vagas.append(Vaga(ctx.novo_id(), codigo, areas[_chave(nome_area)]))
                    criadas["vagas"] += 1
            docas = chaves_de_recursos(
                (d.codigo for d in recursos.docas), recursos, TipoRecurso.DOCA
            )
            for codigo, nome_area, tipo in DOCAS:
                if _chave(codigo) not in docas:
                    recursos.docas.append(
                        Doca(ctx.novo_id(), codigo, areas[_chave(nome_area)], tipo=tipo)
                    )
                    criadas["docas"] += 1
            equipamentos = chaves_de_recursos(
                (e.nome for e in recursos.equipamentos), recursos, TipoRecurso.EQUIPAMENTO
            )
            for nome, fragil in EQUIPAMENTOS:
                if _chave(nome) not in equipamentos:
                    recursos.equipamentos.append(
                        Equipamento(
                            ctx.novo_id(),
                            nome,
                            aceita_carga_fragil=fragil,
                            categoria=categoria_pelo_nome(nome),
                        )
                    )
                    criadas["equipamentos"] += 1
            uow.recursos.salvar(recursos, ctx.instante)
            confirmar_se_consistente(uow, [], recursos)
        return ResultadoDaDemonstracao(**criadas)
