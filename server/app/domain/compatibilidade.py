"""Compatibilidade entre uma carga e os recursos do terminal.

É o ÚNICO lugar com essas regras. A escolha dos recursos (``alocacao.py``), a entrada no pátio
(``servico.py``) e o verificador de invariantes usam estas funções, então qualquer mudança
futura nas decisões D5 (equipamentos) e D6 (carga refrigerada) fica restrita a este arquivo.

O que está implementado é exatamente o que o back-end original (``main.py``) e o Front já
fazem, e os dois coincidem:

- **Área** serve à carga se NÃO estiver interditada; carga refrigerada exige área refrigerada;
  carga perigosa exige área autorizada para perigosa. Vale para vaga e para doca.
- **Doca**: livre, de área adequada, e com tipo livre (``None``) ou igual ao tipo da operação.
- **Equipamento**: ``DISPONIVEL``, com o tipo da operação (carga/descarga) entre os compatíveis e,
  se a carga é frágil, que aceite carga frágil.

D5 (equipamentos genéricos, sem tipo de equipamento) e D6 (carga refrigerada rígida: só em vaga ou
doca de área refrigerada, sem prazo de tolerância e sem estado novo) estão aprovadas e são o que
esta regra implementa: nada além disso foi assumido.

**Áreas de carga perigosa são compartilháveis (decisão de negócio aprovada em 01/12/2026,
Alternativa B).** Estar autorizada para carga perigosa permite receber carga perigosa; não reserva
a área a ela. A carga comum pode ocupar vagas dessas áreas (e das refrigeradas) quando não há vaga
convencional livre. Já a carga perigosa continua restrita às áreas autorizadas, sem exceção.

**Preferência (M8.2)** é outra coisa: não decide se a vaga serve, só a ORDEM entre as que servem.
Vagas de áreas sem característica especial vêm antes das de áreas refrigeradas ou autorizadas
para carga perigosa, para não gastar as especiais enquanto há comuns livres. Nada fica proibido
por isso: sem vaga comum livre, as especiais compatíveis continuam disponíveis.

**Preferência de docas** (decisão de negócio aprovada em 01/12/2026): mesma ideia, em dois níveis.
Primeiro a área (sem característica especial antes das especiais); dentro do nível, a doca cujo tipo
é o da operação antes da doca sem tipo. Também só ordena: doca sem tipo continua elegível, e as
especiais continuam disponíveis como alternativa.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING

from app.domain.cadastro import Carga
from app.domain.tipos import CaracteristicaCarga, EstadoRecurso, TipoOperacao

if TYPE_CHECKING:  # evita importação circular; só para anotações
    from app.domain.recursos import Area, Doca, Equipamento, Vaga


def motivo_area_inadequada(area: Area, carga: Carga) -> str | None:
    """Por que a área não serve à carga, ou ``None`` quando serve."""
    if area.interditada:
        return "Área interditada"
    if carga.tem(CaracteristicaCarga.REFRIGERADA) and not area.refrigerada:
        return "Área sem refrigeração"
    if carga.tem(CaracteristicaCarga.PERIGOSA) and not area.autorizada_carga_perigosa:
        return "Área não autorizada para carga perigosa"
    return None


def area_adequada(area: Area, carga: Carga) -> bool:
    return motivo_area_inadequada(area, carga) is None


def motivo_vaga_indisponivel(vaga: Vaga, carga: Carga) -> str | None:
    """Por que a vaga não pode receber a carga agora, ou ``None`` (vaga livre em área adequada)."""
    if vaga.estado is EstadoRecurso.OCUPADO:
        return "Ocupada"
    if vaga.estado is EstadoRecurso.EM_MANUTENCAO:
        return "Em manutenção"
    if vaga.estado is not EstadoRecurso.LIVRE:
        return "Indisponível"
    return motivo_area_inadequada(vaga.area, carga)


def vaga_adequada(vaga: Vaga, carga: Carga) -> bool:
    return motivo_vaga_indisponivel(vaga, carga) is None


def especificidade_da_area(area: Area) -> int:
    """Quantas características especiais a área tem: refrigerada e autorizada para perigosa.

    0 = área convencional; 1 = uma característica; 2 = as duas. Só ordena (M8.2); não restringe.
    """
    return int(area.refrigerada) + int(area.autorizada_carga_perigosa)


def vagas_em_ordem_de_preferencia(vagas: Iterable[Vaga]) -> list[Vaga]:
    """As vagas da mais à menos preferível, SEM filtrar nenhuma (compatibilidade é outra função).

    Menos características especiais primeiro; no empate, o código da vaga (ordem binária, a mesma
    do banco) e, por último, o id. A ordem é decidida aqui, não pela consulta ao banco. É a única
    política de preferência: a lista de opções de entrada e o alocador automático a usam.
    """
    return sorted(vagas, key=lambda v: (especificidade_da_area(v.area), v.codigo, v.id))


def docas_em_ordem_de_preferencia(docas: Iterable[Doca], tipo: TipoOperacao) -> list[Doca]:
    """As docas da mais à menos preferível para uma operação do ``tipo``, SEM filtrar nenhuma.

    Critérios, nesta ordem: (1) área sem característica especial antes de área refrigerada ou
    autorizada para carga perigosa (mesma ``especificidade_da_area`` das vagas); (2) dentro do mesmo
    nível de área, doca com o tipo da operação antes de doca sem tipo; (3) código da doca (ordem
    binária, a do banco) e, por último, o id. Só ordena: a elegibilidade continua sendo
    ``doca_adequada`` (doca livre, área adequada, tipo igual ou sem tipo); doca sem tipo segue
    elegível e é usada quando não há preferível. Doca de tipo contrário nunca serve, e isso é
    ``tipo_da_doca_serve``, não esta ordem.
    """
    return sorted(
        docas,
        key=lambda d: (
            especificidade_da_area(d.area),
            0 if d.tipo is tipo else 1,
            d.codigo,
            d.id,
        ),
    )


def tipo_da_doca_serve(doca: Doca, tipo: TipoOperacao) -> bool:
    return doca.tipo is None or doca.tipo is tipo


def doca_adequada(doca: Doca, carga: Carga, tipo: TipoOperacao) -> bool:
    """Doca livre, de tipo compatível e em área adequada."""
    return (
        doca.estado is EstadoRecurso.LIVRE
        and tipo_da_doca_serve(doca, tipo)
        and area_adequada(doca.area, carga)
    )


def equipamento_serve(equipamento: Equipamento, carga: Carga, tipo: TipoOperacao) -> bool:
    """Compatibilidade do equipamento com a carga e o tipo, sem olhar o estado dele."""
    if tipo not in equipamento.tipos_compativeis:
        return False
    return not carga.tem(CaracteristicaCarga.FRAGIL) or equipamento.aceita_carga_fragil


def equipamento_compativel(equipamento: Equipamento, carga: Carga, tipo: TipoOperacao) -> bool:
    """``Equipamento.compativel`` do original: disponível E compatível."""
    return equipamento.estado is EstadoRecurso.DISPONIVEL and equipamento_serve(
        equipamento, carga, tipo
    )
