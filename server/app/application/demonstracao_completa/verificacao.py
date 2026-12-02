"""O que o banco já contém em relação à demonstração: o diagnóstico que decide se a carga roda.

Só leitura (nenhuma transação é confirmada aqui). O diagnóstico responde, por bloco (funcionários,
recursos e cada cenário com operação), qual é a situação:

- ``NAO_CARREGADO``: nada daquele bloco existe;
- ``COMPLETO``: tudo existe, com a identidade esperada;
- ``PARCIAL``: parte existe (uma carga interrompida, por exemplo);
- ``INCONSISTENTE``: existe algo diferente do esperado (outra função para o mesmo login, outra
  área para o mesmo código de vaga, operações a mais numa placa de demonstração...).

A carga só RODA quando TODOS os blocos estão ``NAO_CARREGADO`` e não há bloqueio; só diz "já
carregada" quando TODOS estão ``COMPLETO``. Qualquer outra combinação é recusada com este
diagnóstico, sem gravar nada: não há conserto automático, porque o histórico gravado é imutável
(o banco recusa ``UPDATE`` e ``DELETE`` nele) e completar uma carga pela metade não seria
determinístico.

A identidade da carga são as chaves naturais (placa, documento, nome da transportadora, login,
código do recurso) e a QUANTIDADE de operações por placa; o estado em que cada operação ativa está
é livre para mudar depois da carga (é para isso que ela serve).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from enum import Enum

from app.application.demonstracao import AREAS, DOCAS, EQUIPAMENTOS, VAGAS
from app.application.demonstracao_completa import catalogo as cat
from app.application.demonstracao_completa.ativas import CENARIOS, CENARIOS_COM_OPERACAO_ATIVA
from app.application.demonstracao_completa.plano import PlanoDaDemonstracao
from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho
from app.domain.recursos import Recursos
from app.domain.tipos import (
    EstadoCaminhao,
    EstadoRecurso,
    FuncaoFuncionario,
    TipoOperacao,
    TipoRecurso,
)


class Veredito(str, Enum):
    NAO_CARREGADO = "não carregado"
    COMPLETO = "completo"
    PARCIAL = "parcial"
    INCONSISTENTE = "inconsistente"


@dataclass(frozen=True)
class Achado:
    bloco: str
    veredito: Veredito
    detalhes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Diagnostico:
    achados: tuple[Achado, ...]
    bloqueios: tuple[str, ...]

    @property
    def pode_carregar(self) -> bool:
        return not self.bloqueios and all(
            a.veredito is Veredito.NAO_CARREGADO for a in self.achados
        )

    @property
    def ja_carregada(self) -> bool:
        return not self.bloqueios and all(a.veredito is Veredito.COMPLETO for a in self.achados)

    def linhas(self) -> list[str]:
        linhas = [f"- {b}" for b in self.bloqueios]
        for achado in self.achados:
            linhas.append(f"- {achado.bloco}: {achado.veredito.value}")
            linhas += [f"    {d}" for d in achado.detalhes[:8]]
            if len(achado.detalhes) > 8:
                linhas.append(f"    (+{len(achado.detalhes) - 8} ocorrências)")
        return linhas


def _veredito(presentes: int, ausentes: int, conflitos: int) -> Veredito:
    if conflitos:
        return Veredito.INCONSISTENTE
    if ausentes == 0:
        return Veredito.COMPLETO
    return Veredito.NAO_CARREGADO if presentes == 0 else Veredito.PARCIAL


def _chave(texto: str) -> str:
    return " ".join(texto.split()).upper()


class InspetorDoBanco:
    def __init__(self, fabrica: FabricaDeUnidadeDeTrabalho, plano: PlanoDaDemonstracao) -> None:
        self._fabrica = fabrica
        self._plano = plano

    def inspecionar(self) -> Diagnostico:
        with self._fabrica() as uow:  # nada é confirmado: a unidade é desfeita ao sair
            funcionarios = uow.funcionarios.listar()
            recursos = uow.recursos.carregar()
            operacoes = uow.operacoes.listar_por_estados(list(EstadoCaminhao))
            bloqueios: list[str] = []
            achados: list[Achado] = []

            if not uow.credenciais.existe_administrador_ativo_com_acesso():
                bloqueios.append(
                    "Não há administrador ativo com acesso: rode criar-administrador antes."
                )
            achado_func, externos = self._funcionarios(uow, funcionarios)
            achados.append(achado_func)
            if externos:
                bloqueios.append(
                    f"Há {externos} funcionário(s) que não são de demonstração nem "
                    "administradores: "
                    "esta não parece ser uma base dedicada à demonstração."
                )
            achado_rec, fora_do_inicial = self._recursos(recursos)
            achados.append(achado_rec)
            achados_ops, externas = self._operacoes(operacoes)
            achados += achados_ops
            if externas:
                bloqueios.append(
                    f"Existem {externas} operação(ões) de placas que não pertencem à demonstração: "
                    "esta não parece ser uma base dedicada à demonstração."
                )
            if all(a.veredito is Veredito.NAO_CARREGADO for a in achados_ops):
                if fora_do_inicial:
                    bloqueios.append(
                        f"{fora_do_inicial} recurso(s) não estão no estado inicial (livres, fora "
                        "de manutenção e de áreas interditadas): a carga parte de um "
                        "terminal ocioso."
                    )
                bloqueios += self._colisoes(uow)
        return Diagnostico(tuple(achados), tuple(bloqueios))

    # --- funcionários ----------------------------------------------------------------------------
    def _funcionarios(self, uow, funcionarios) -> tuple[Achado, int]:  # noqa: ANN001
        presentes = ausentes = 0
        detalhes: list[str] = []
        reconhecidos = set()
        for f in cat.FUNCIONARIOS:
            if f.login is not None:
                credencial = uow.credenciais.obter_por_login(f.login)
                existente = (
                    None
                    if credencial is None
                    else next((x for x in funcionarios if x.id == credencial.funcionario_id), None)
                )
            else:
                existente = next(
                    (x for x in funcionarios if _chave(x.nome) == _chave(f.nome)), None
                )
            if existente is None:
                ausentes += 1
            elif existente.funcao is f.funcao and _chave(existente.nome) == _chave(f.nome):
                presentes += 1
                reconhecidos.add(existente.id)
            else:
                detalhes.append(f"{f.login or f.nome}: existe com outro nome ou outra função.")
        externos = sum(
            1
            for x in funcionarios
            if x.id not in reconhecidos and x.funcao is not FuncaoFuncionario.ADMINISTRADOR
        )
        veredito = _veredito(presentes, ausentes, len(detalhes))
        if veredito is Veredito.PARCIAL:
            detalhes.append(f"{presentes} de {len(cat.FUNCIONARIOS)} funcionários existem.")
        return Achado("Funcionários", veredito, tuple(detalhes)), externos

    # --- recursos --------------------------------------------------------------------------------
    def _recursos(self, recursos: Recursos) -> tuple[Achado, int]:
        areas = {_chave(a.nome): a for a in recursos.areas}
        vagas = {_chave(v.codigo): v for v in recursos.vagas}
        docas = {_chave(d.codigo): d for d in recursos.docas}
        equipamentos = {_chave(e.nome): e for e in recursos.equipamentos}
        # Recurso da demonstração já DESATIVADO (RF10): foi carregado e depois retirado, então
        # conta como presente (a carga não o recria e a repetição continua "já carregada"). Se o
        # banco ainda não tinha a carga, o resultado é "parcial" e a carga é recusada sem gravar.
        retirados = {
            tipo: {_chave(x) for x in recursos.retirados.get(tipo, ())} for tipo in TipoRecurso
        }
        todos = (*AREAS, *cat.AREAS_ADICIONAIS)
        presentes = ausentes = 0
        detalhes: list[str] = []

        def conferir(  # noqa: ANN001
            existente, confere: bool, rotulo: str, extra: bool, retirado: bool = False
        ) -> None:
            nonlocal presentes, ausentes
            if existente is None:
                if retirado:
                    presentes += 1
                elif extra:
                    ausentes += 1
            elif not confere:
                detalhes.append(f"{rotulo}: já existe com atributos diferentes.")
            elif extra:
                presentes += 1

        base_areas = {_chave(n) for n, *_ in AREAS}
        for nome, refrigerada, perigosa in todos:
            a = areas.get(_chave(nome))
            conferir(
                a,
                a is not None
                and a.refrigerada == refrigerada
                and a.autorizada_carga_perigosa == perigosa,
                f"Área {nome}",
                _chave(nome) not in base_areas,
            )
        base_vagas = {_chave(c) for c, _ in VAGAS}
        for codigo, area in (*VAGAS, *cat.VAGAS_ADICIONAIS):
            v = vagas.get(_chave(codigo))
            conferir(
                v,
                v is not None and _chave(v.area.nome) == _chave(area),
                f"Vaga {codigo}",
                _chave(codigo) not in base_vagas,
                _chave(codigo) in retirados[TipoRecurso.VAGA],
            )
        base_docas = {_chave(c) for c, *_ in DOCAS}
        for codigo, area, tipo in (*DOCAS, *cat.DOCAS_ADICIONAIS):
            d = docas.get(_chave(codigo))
            conferir(
                d,
                d is not None and _chave(d.area.nome) == _chave(area) and d.tipo == tipo,
                f"Doca {codigo}",
                _chave(codigo) not in base_docas,
                _chave(codigo) in retirados[TipoRecurso.DOCA],
            )
        base_equipamentos = {_chave(n) for n, _ in EQUIPAMENTOS}
        ambos = frozenset({TipoOperacao.CARGA, TipoOperacao.DESCARGA})
        for nome, tipos, fragil in (
            *((n, ambos, f) for n, f in EQUIPAMENTOS),
            *cat.EQUIPAMENTOS_ADICIONAIS,
        ):
            e = equipamentos.get(_chave(nome))
            conferir(
                e,
                e is not None and e.tipos_compativeis == tipos and e.aceita_carga_fragil == fragil,
                f"Equipamento {nome}",
                _chave(nome) not in base_equipamentos,
                _chave(nome) in retirados[TipoRecurso.EQUIPAMENTO],
            )
        veredito = _veredito(presentes, ausentes, len(detalhes))
        if veredito is Veredito.PARCIAL:
            detalhes.append(f"{presentes} dos recursos adicionais existem; {ausentes} faltam.")
        fora = sum(
            1
            for r in (*recursos.vagas, *recursos.docas, *recursos.equipamentos)
            if r.estado not in (EstadoRecurso.LIVRE, EstadoRecurso.DISPONIVEL)
        ) + sum(1 for a in recursos.areas if a.interditada)
        return Achado("Recursos adicionais", veredito, tuple(detalhes)), fora

    # --- operações -------------------------------------------------------------------------------
    def _operacoes(self, operacoes) -> tuple[list[Achado], int]:  # noqa: ANN001
        esperado = self._plano.operacoes_por_placa
        encontrado = Counter(op.caminhao.placa for op in operacoes)
        externas = sum(n for placa, n in encontrado.items() if placa not in esperado)
        por_placa = self._plano.cenarios_por_placa

        def achado(rotulo: str, placas: list[str]) -> Achado:
            presentes = ausentes = 0
            detalhes: list[str] = []
            conflitos = 0
            for placa in placas:
                tem, deveria = encontrado.get(placa, 0), esperado[placa]
                if tem == 0:
                    ausentes += 1
                elif tem == deveria:
                    presentes += 1
                elif tem > deveria:
                    conflitos += 1
                    detalhes.append(f"{placa}: esperadas {deveria} operações, há {tem}.")
                else:
                    presentes += 1
                    ausentes += 1  # parcial
                    detalhes.append(f"{placa}: esperadas {deveria} operações, há {tem}.")
            return Achado(rotulo, _veredito(presentes, ausentes, conflitos), tuple(detalhes))

        todas = sorted(esperado)
        achados = [achado("Histórico e relatórios (C14, C16, C17)", todas)]
        for cenario in CENARIOS_COM_OPERACAO_ATIVA:
            placas = sorted(p for p, cs in por_placa.items() if cenario in cs)
            achados.append(achado(f"{cenario} - {CENARIOS[cenario]}", placas))
        return achados, externas

    def _colisoes(self, uow) -> list[str]:  # noqa: ANN001
        itens = [
            (
                "placa(s)",
                sum(
                    uow.caminhoes.buscar_por_placa(p) is not None
                    for p in self._plano.operacoes_por_placa
                ),
            ),
            (
                "motorista(s)",
                sum(
                    uow.motoristas.buscar_por_documento(d) is not None
                    for d in self._plano.documentos
                ),
            ),
            (
                "transportadora(s)",
                sum(
                    uow.transportadoras.buscar_por_nome(n) is not None
                    for n in self._plano.transportadoras
                ),
            ),
        ]
        return [
            f"Já existem {n} {rotulo} de demonstração cadastrado(s) sem as operações da carga."
            for rotulo, n in itens
            if n
        ]
