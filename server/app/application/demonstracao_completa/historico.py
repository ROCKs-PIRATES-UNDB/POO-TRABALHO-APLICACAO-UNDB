"""O histórico de 28 dias: 70 viagens determinísticas (relatórios, rankings, paginação).

Nada é sorteado: cada viagem é decidida pela posição (``i``) na grade de horários e por conjuntos de
posições escritos abaixo, de modo que a mesma execução produz sempre o mesmo conteúdo (as datas
são relativas ao momento da carga). A grade reserva dois horários de pico (07h e 14h, com a mesma
quantidade de chegadas) e alguns horários extras (10h e 17h). Cada viagem termina antes da próxima
chegada, então o terminal nunca fica sem recurso e os passos nunca se cruzam.

Conteúdo, por posição (os conjuntos não se sobrepõem):

- cancelada antes de iniciar: 3 · interrompida e depois cancelada: 5 · interrompida e retomada: 5
  (4 das 10 interrupções por equipamento quebrado);
- documentação irregular antes da regular: 6 · inspeção reprovada antes da aprovada: 5;
- ocorrência avulsa: nas posições pares (45 no total, contando as segundas ocorrências);
- 3 ocorrências avulsas ficam ABERTAS em viagens já liberadas (pendências de operação finalizada);
- manutenções programadas que fazem outros equipamentos aparecerem no uso de equipamentos.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.application.demonstracao_completa.catalogo import (
    CARGAS,
    MOTORISTAS,
    TRANSPORTADORAS,
    CargaDeDemonstracao,
    documento_do_motorista,
    placa_do_caminhao,
)
from app.application.demonstracao_completa.linha_do_tempo import ErroDaDemonstracao, Roteiro
from app.application.demonstracao_completa.viagens import (
    Trilha,
    Viagem,
    manutencao,
    varredura,
)
from app.domain.tipos import (
    CaracteristicaCarga as C,
)
from app.domain.tipos import (
    ImpactoOcorrencia as Impacto,
)
from app.domain.tipos import (
    SeveridadeOcorrencia as Sev,
)
from app.domain.tipos import (
    TipoOcorrencia as Tipo,
)
from app.domain.tipos import (
    TipoOperacao as T,
)
from app.domain.tipos import (
    TipoRecurso,
)

DIAS = 28
CENARIO = "HISTORICO"

CANCELADA_ANTES = frozenset({9, 33, 57})
CANCELADA_APOS_INTERRUPCAO = frozenset({14, 27, 40, 52, 63})
INTERROMPIDA_E_RETOMADA = frozenset({7, 21, 36, 47, 60})
EQUIPAMENTO_QUEBRADO = frozenset({21, 47, 27, 52})
DOCUMENTACAO_IRREGULAR = frozenset({3, 12, 25, 38, 50, 66})
INSPECAO_REPROVADA = frozenset({5, 18, 31, 44, 58})
OCORRENCIA_PENDENTE = frozenset({62, 66, 68})

# (primeiro dia, último dia exclusivo, equipamentos em manutenção programada)
MANUTENCOES_PROGRAMADAS = (
    (5, 9, ("Empilhadeira 1",)),
    (12, 16, ("Empilhadeira 1", "Empilhadeira 2")),
    (19, 22, ("Empilhadeira 1", "Empilhadeira 2", "Empilhadeira 3")),
)
# Nestes dias a Empilhadeira 2 (a única que aceita carga frágil) está fora: sem carga frágil.
DIAS_SEM_CARGA_FRAGIL = frozenset(
    d
    for ini, fim, nomes in MANUTENCOES_PROGRAMADAS
    if "Empilhadeira 2" in nomes
    for d in range(ini, fim)
)

_AVULSAS = (
    (
        Tipo.CARGA_DIVERGENTE,
        "Volume conferido diferente do informado na nota fiscal.",
        Sev.MEDIA,
        Impacto.OPERACAO,
    ),
    (Tipo.ATRASO, "Fila no portão atrasou a chegada ao pátio.", Sev.BAIXA, Impacto.OPERACAO),
    (
        Tipo.CAMINHAO_COM_PROBLEMA,
        "Pneu com desgaste acentuado identificado na conferência.",
        Sev.MEDIA,
        Impacto.SEGURANCA,
    ),
    (Tipo.ACIDENTE, "Avaria leve na carroceria durante a manobra.", Sev.ALTA, Impacto.SEGURANCA),
    (
        Tipo.AREA_INTERDITADA,
        "Acesso à área de contingência bloqueado durante a operação.",
        Sev.BAIXA,
        Impacto.OPERACAO,
    ),
    (
        Tipo.EQUIPAMENTO_QUEBRADO,
        "Falha intermitente no sistema hidráulico do equipamento.",
        Sev.ALTA,
        Impacto.RECURSO,
    ),
    (
        Tipo.ACIDENTE,
        "Pequeno vazamento de óleo no pátio, contido pela equipe.",
        Sev.CRITICA,
        Impacto.AMBIENTAL,
    ),
)
_CARGAS_COMUNS_DO_RECORRENTE = tuple(c for c in CARGAS if c.caracteristicas == frozenset({C.COMUM}))

_CONJUNTOS = (
    CANCELADA_ANTES,
    CANCELADA_APOS_INTERRUPCAO,
    INTERROMPIDA_E_RETOMADA,
    DOCUMENTACAO_IRREGULAR,
    INSPECAO_REPROVADA,
)


def _grade() -> list[tuple[int, int, int]]:
    """(dia, hora, minuto) das 70 chegadas, em ordem."""
    grade = []
    for dia in range(DIAS):
        grade += [(dia, 7, 20), (dia, 14, 10)]
    for dia in range(1, DIAS, 2):
        grade.append((dia, 10, 40) if (dia // 2) % 2 == 0 else (dia, 17, 30))
    return sorted(grade)


def _caminhao_de_cada_viagem(grade: list[tuple[int, int, int]]) -> list[int]:
    """Caminhão 0 (o recorrente) faz a viagem das 07h20 dos últimos 22 dias; os outros 16
    caminhões dividem as demais 48 viagens (3 cada)."""
    caminhoes, outros = [], 0
    for dia, hora, minuto in grade:
        if (hora, minuto) == (7, 20) and dia >= 6:
            caminhoes.append(0)
        else:
            caminhoes.append(1 + outros % 16)
            outros += 1
    return caminhoes


def _motorista(caminhao: int, ordem: int) -> int:
    if caminhao == 0:
        return ordem % 2
    base = caminhao % 12
    return (base + 5) % 12 if ordem == 1 and caminhao % 3 == 0 else base


def _carga(caminhao: int, ordem: int, dia: int) -> CargaDeDemonstracao:
    if caminhao == 0:
        return _CARGAS_COMUNS_DO_RECORRENTE[ordem % len(_CARGAS_COMUNS_DO_RECORRENTE)]
    for passo in range(len(CARGAS)):
        carga = CARGAS[(caminhao * 5 + ordem * 3 + passo) % len(CARGAS)]
        if not (carga.fragil and dia in DIAS_SEM_CARGA_FRAGIL):
            return carga
    raise ErroDaDemonstracao("Nenhuma carga possível para a viagem de demonstração.")


def _local(dia: date, hora: int, minuto: int, fuso: ZoneInfo) -> datetime:
    return datetime(dia.year, dia.month, dia.day, hora, minuto, tzinfo=fuso).astimezone(
        timezone.utc
    )


def construir_historico(roteiro: Roteiro, agora: datetime, fuso_do_terminal: str) -> list[Viagem]:
    """Acrescenta ao roteiro as 70 viagens, as varreduras diárias e as manutenções programadas."""
    fuso = ZoneInfo(fuso_do_terminal)
    hoje = agora.astimezone(fuso).date()
    dia_de = lambda d: hoje - timedelta(days=DIAS + 1 - d)  # noqa: E731 - o último é anteontem
    grade = _grade()
    caminhoes = _caminhao_de_cada_viagem(grade)
    if any(a & b for i, a in enumerate(_CONJUNTOS) for b in _CONJUNTOS[i + 1 :]):
        raise ErroDaDemonstracao("Conjuntos do histórico de demonstração não podem se sobrepor.")

    viagens: list[Viagem] = []
    por_dia: dict[int, list[Viagem]] = {}
    ordem_do_caminhao: dict[int, int] = {}
    for i, (dia, hora, minuto) in enumerate(grade):
        t = caminhoes[i]
        k = ordem_do_caminhao.get(t, 0)
        ordem_do_caminhao[t] = k + 1
        chegada = _local(dia_de(dia), hora, minuto, fuso)
        proxima = (
            _local(dia_de(grade[i + 1][0]), grade[i + 1][1], grade[i + 1][2], fuso)
            if i + 1 < len(grade)
            else None
        )
        carga = _carga(t, k, dia)
        motorista = _motorista(t, k)
        viagem = Viagem(
            cenario=CENARIO,
            placa=placa_do_caminhao(t),
            transportadora=TRANSPORTADORAS[t % len(TRANSPORTADORAS)],
            motorista_nome=MOTORISTAS[motorista],
            motorista_documento=documento_do_motorista(motorista),
            carga=carga,
            exige_inspecao=(C.PERIGOSA in carga.caracteristicas)
            or i % 6 == 0
            or i in INSPECAO_REPROVADA,
        )
        fim = _planejar_viagem(roteiro, viagem, i, chegada)
        if proxima is not None and fim + timedelta(minutes=5) >= proxima:
            raise ErroDaDemonstracao(f"A viagem {i} do histórico invade a chegada seguinte.")
        viagens.append(viagem)
        por_dia.setdefault(dia, []).append(viagem)

    for dia, do_dia in por_dia.items():  # varredura às 21h: nenhuma viagem termina depois
        roteiro.adicionar(
            _local(dia_de(dia), 21, 0, fuso),
            CENARIO,
            f"varredura do dia {dia_de(dia)}",
            varredura(do_dia),
        )
    for primeiro, ultimo, nomes in MANUTENCOES_PROGRAMADAS:
        for dia, em_manutencao in ((primeiro, True), (ultimo, False)):
            for nome in nomes:
                roteiro.adicionar(
                    _local(dia_de(dia), 6, 0, fuso),
                    CENARIO,
                    f"{nome}: manutenção programada {'início' if em_manutencao else 'fim'}",
                    manutencao(TipoRecurso.EQUIPAMENTO, "id_do_equipamento", nome, em_manutencao),
                )
    return viagens


def _planejar_viagem(roteiro: Roteiro, v: Viagem, i: int, chegada: datetime) -> datetime:
    recepcao = "recepcao1" if i % 2 == 0 else "recepcao2"
    operador = "operador1" if v.carga.tipo is T.CARGA or i % 2 == 0 else "operador2"
    tr = Trilha(roteiro, v, chegada)
    decorrido = 0

    tr.chegar(recepcao, regular=i not in DOCUMENTACAO_IRREGULAR)
    if i in DOCUMENTACAO_IRREGULAR:
        tr.validar_documentacao(
            False, recepcao, "Nota fiscal sem carimbo da transportadora.", depois=5
        )
        tr.validar_documentacao(
            True, recepcao, "Nota fiscal regularizada pela transportadora.", depois=20
        )
        decorrido += 25
    if v.exige_inspecao:
        if i in INSPECAO_REPROVADA:
            tr.inspecionar(
                False,
                "inspetor",
                "Lacre divergente do informado; reinspeção necessária.",
                depois=10,
            )
            tr.inspecionar(True, "inspetor", "Reinspeção sem pendências.", depois=15)
            decorrido += 25
        else:
            tr.inspecionar(True, "inspetor", "Inspeção visual sem pendências.", depois=10)
            decorrido += 10
    tr.entrar(recepcao, indice=i, depois=5)
    decorrido += 5

    if i in CANCELADA_ANTES:
        tr.cancelar(recepcao, "Motorista desistiu da operação antes de iniciar.", depois=15)
        tr.liberar(recepcao, depois=5)
        _avulsas(tr, i, operador)
        return tr.agora

    espera = 20 + (i * 29) % 71  # chegada -> início: 20 a 90 minutos
    tr.iniciar(operador, depois=max(3, espera - decorrido))
    _avulsas(tr, i, operador)
    if i in CANCELADA_APOS_INTERRUPCAO or i in INTERROMPIDA_E_RETOMADA:
        quebrou = i in EQUIPAMENTO_QUEBRADO
        tr.parar(
            operador,
            "Falha hidráulica no equipamento durante a operação."
            if quebrou
            else "Parada para conferência de lacre e documentos adicionais.",
            quebrado=quebrou,
            severidade=Sev.ALTA if quebrou else Sev.MEDIA,
            impacto=Impacto.RECURSO if quebrou else Impacto.OPERACAO,
            depois=10,
        )
        if i in CANCELADA_APOS_INTERRUPCAO:
            tr.cancelar(
                recepcao, "Operação cancelada após a interrupção, a pedido do cliente.", depois=20
            )
            tr.liberar(recepcao, depois=5)
            return tr.agora
        tr.iniciar(operador, depois=25)
    tr.finalizar(operador, depois=25 + (i * 13) % 21)  # 25 a 45 minutos operando
    tr.liberar(recepcao, depois=10)
    return tr.agora


def _avulsas(tr: Trilha, i: int, operador: str) -> None:
    quantas = (1 if i % 2 == 0 else 0) + (1 if i % 7 == 0 else 0)
    for n in range(quantas):
        tipo, descricao, severidade, impacto = _AVULSAS[(i // 2 + n) % len(_AVULSAS)]
        autor = ("inspetor", operador, "recepcao1", "supervisora")[(i + n) % 4]
        tr.ocorrencia(
            autor,
            tipo,
            descricao,
            severidade,
            impacto,
            pendente=(n == 0 and i in OCORRENCIA_PENDENTE),
            depois=2,
        )
