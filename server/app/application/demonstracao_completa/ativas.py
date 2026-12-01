"""Os cenários C1 a C17 em andamento: o retrato do terminal "agora" (15 operações ativas).

Cada operação ativa é conduzida pelos mesmos casos de uso até o estado em que a demonstração
precisa encontrá-la. Os instantes são ``agora`` menos alguns minutos (a espera de cada caminhão na
fila, por exemplo, é real e cresce com o tempo). A ordem dos passos importa para quais recursos
cada operação recebe (o terminal escolhe o primeiro adequado, por código ou nome); o comentário de
cada bloco diz o que ela deixa ocupado.

Caminhões (placas ``DEM1A01``..): 0 a 14 têm uma operação ativa; 15 e 16 só têm histórico, para
registrar uma nova chegada de caminhão já conhecido. O caminhão 0 é o recorrente (22 viagens no
histórico) e está chegando para a 23ª.

Estado final dos recursos (conferido pelos testes): vagas V-01, V-02, V-03, V-04, V-06, V-08 e V-09
ocupadas, V-11 em manutenção, V-13 e V-14 em área interditada; docas D-02, D-03 e D-04 ocupadas e
D-07 em manutenção; Empilhadeira 1 em manutenção (quebrou), Empilhadeira 2 (a única que aceita
carga frágil), Empilhadeira 3 e Guindaste ocupados.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from app.application.casos_de_uso import ComandoInterdicao
from app.application.demonstracao_completa.catalogo import (
    CARGAS,
    MOTIVO_DA_INTERDICAO,
    MOTORISTAS,
    TRANSPORTADORAS,
    CargaDeDemonstracao,
    documento_do_motorista,
    placa_do_caminhao,
)
from app.application.demonstracao_completa.linha_do_tempo import Roteiro
from app.application.demonstracao_completa.viagens import Trilha, Viagem, manutencao
from app.domain.tipos import ImpactoOcorrencia as Impacto
from app.domain.tipos import SeveridadeOcorrencia as Sev
from app.domain.tipos import TipoOcorrencia as Tipo
from app.domain.tipos import TipoRecurso


def _carga(descricao: str) -> CargaDeDemonstracao:
    return next(c for c in CARGAS if c.descricao == descricao)


def _viagem(
    cenario: str, caminhao: int, motorista: int, carga: str, inspecao: bool = False
) -> Viagem:
    return Viagem(
        cenario=cenario,
        placa=placa_do_caminhao(caminhao),
        transportadora=TRANSPORTADORAS[caminhao % len(TRANSPORTADORAS)],
        motorista_nome=MOTORISTAS[motorista],
        motorista_documento=documento_do_motorista(motorista),
        carga=_carga(carga),
        exige_inspecao=inspecao,
    )


# cenário -> título curto (para a documentação e o diagnóstico)
CENARIOS = {
    "C1": "Fluxo completo do zero (chegada recém-registrada)",
    "C2": "Fila: prioritária recém-chegada x comum esperando há horas",
    "C3": "Carga refrigerada: vaga livre, ocupada e em manutenção",
    "C4": "Carga perigosa: vaga livre, ocupada e em área interditada",
    "C5": "Carga frágil aguardando o único equipamento que a aceita",
    "C6": "Equipamento quebrado: interrupção, ocorrência e manutenção",
    "C7": "Documentação irregular",
    "C8": "Inspeção reprovada e inspeção pendente",
    "C9": "Cancelamento com motivo",
    "C10": "Operador sem habilitação e função sem permissão (usa C2 e os funcionários)",
    "C11": "Interdição de área e manutenção de vaga e doca",
    "C12": "Pendências de operações finalizadas e liberação com ocorrência aberta",
    "C13": "Placa com operação ativa e autopreenchimento (usa os caminhões 15 e 16)",
    "C14": "Relatórios por período (histórico de 28 dias)",
    "C15": "Funcionários: filtros, criar acesso e redefinir senha",
    "C16": "Paginação das ocorrências (mais de 50)",
    "C17": "Caminhão recorrente (mais de 20 viagens no histórico)",
}
# Cenários que possuem operação ativa (os demais usam dados dos outros).
CENARIOS_COM_OPERACAO_ATIVA = ("C1", "C2", "C3", "C4", "C5", "C6", "C7", "C8", "C9", "C12")


def construir_ativas(roteiro: Roteiro, agora: datetime) -> list[Viagem]:
    def antes(minutos: int) -> datetime:
        return agora - timedelta(minutes=minutos)

    def trilha(viagem: Viagem, minutos: int) -> Trilha:
        return Trilha(roteiro, viagem, antes(minutos))

    ativas: list[Viagem] = []

    # --- C11: preparo dos recursos (antes de tudo) ---------------------------------------------
    roteiro.adicionar(
        antes(500),
        "C11",
        "interditar a Área de contingência",
        lambda m: m.interdicao.executar(
            ComandoInterdicao(
                m.quem("supervisora"),
                m.id_da_area("Área de contingência"),
                True,
                MOTIVO_DA_INTERDICAO,
            )
        ),
    )
    for tipo, resolver_id, codigo in (
        (TipoRecurso.VAGA, "id_da_vaga", "V-11"),
        (TipoRecurso.DOCA, "id_da_doca", "D-07"),
    ):
        roteiro.adicionar(
            antes(499),
            "C11",
            f"{codigo} em manutenção",
            manutencao(tipo, resolver_id, codigo, True),
        )

    # --- C6: carga comum que quebra a Empilhadeira 1 (fica interrompida na vaga V-01) -----------
    v = _viagem("C6", 12, 4, "Bobinas de aço")
    t = trilha(v, 420).chegar("recepcao1")
    t.entrar("recepcao1", vaga="V-01", depois=15).iniciar("operador1", depois=15)
    t.parar(
        "operador1",
        "Falha hidráulica na Empilhadeira 1; operação interrompida.",
        quebrado=True,
        severidade=Sev.ALTA,
        impacto=Impacto.RECURSO,
        depois=60,
    )
    ativas.append(v)

    # --- C5: frágil em operação (ocupa D-02 e a Empilhadeira 2) ---------------------------------
    v = _viagem("C5", 9, 8, "Bebidas engarrafadas")
    t = trilha(v, 300).chegar("recepcao2")
    t.entrar("recepcao2", vaga="V-02", depois=15).iniciar("operador2", depois=15)
    t.ocorrencia(
        "operador2",
        Tipo.CARGA_DIVERGENTE,
        "Duas paletes com lacre rompido; conferência em andamento.",
        Sev.MEDIA,
        Impacto.OPERACAO,
        depois=70,
    )
    ativas.append(v)

    # --- C12: descarga concluída aguardando liberação, com ocorrência aberta (D-01, Emp. 3) -----
    v = _viagem("C12", 13, 5, "Fertilizante NPK a granel")
    t = trilha(v, 260).chegar("recepcao1")
    t.entrar("recepcao1", vaga="V-07", depois=10).iniciar("operador2", depois=15)
    t.ocorrencia(
        "operador2",
        Tipo.CARGA_DIVERGENTE,
        "Peso final 2% abaixo do informado na nota fiscal.",
        Sev.MEDIA,
        Impacto.OPERACAO,
        depois=25,
    )
    t.finalizar("operador2", depois=20)
    ativas.append(v)

    # --- C2: comum esperando há mais de 4 horas no pátio (V-03) ---------------------------------
    v = _viagem("C2", 6, 3, "Celulose em fardos")
    t = trilha(v, 265).chegar("recepcao2")
    t.entrar("recepcao2", vaga="V-03", depois=3)
    t.ocorrencia(
        "recepcao2",
        Tipo.ATRASO,
        "Caminhão aguarda chamada há horas; pátio sem operador livre.",
        Sev.MEDIA,
        Impacto.OPERACAO,
        depois=100,
    )
    ativas.append(v)

    # --- C4: perigosa em operação (V-06, D-04, Empilhadeira 3) ----------------------------------
    v = _viagem("C4", 10, 9, "Produtos químicos industriais", inspecao=True)
    t = trilha(v, 200).chegar("recepcao1")
    t.inspecionar(True, "inspetor", "Embalagens e rotulagem conferidas; sem pendências.", depois=10)
    t.entrar("recepcao1", vaga="V-06", depois=15).iniciar("operador1", depois=25)
    t.ocorrencia(
        "supervisora",
        Tipo.ACIDENTE,
        "Vazamento em uma embalagem; área isolada e equipe acionada.",
        Sev.ALTA,
        Impacto.SEGURANCA,
        depois=30,
    )
    ativas.append(v)

    # --- C5: frágil aguardando o único equipamento que a aceita (V-08) --------------------------
    v = _viagem("C5", 8, 7, "Peças automotivas")
    t = trilha(v, 150).chegar("recepcao2")
    t.entrar("recepcao2", vaga="V-08", depois=20).iniciar("operador1", aguardando=True, depois=5)
    ativas.append(v)

    # --- C3: refrigerada em operação (V-04, D-03, Guindaste) ------------------------------------
    v = _viagem("C3", 11, 10, "Carne bovina congelada")
    t = trilha(v, 170).chegar("recepcao1")
    t.entrar("recepcao1", vaga="V-04", depois=20).iniciar("operador2", depois=50)
    t.ocorrencia(
        "inspetor",
        Tipo.ATRASO,
        "Temperatura da câmara oscilou; conferência extra pedida.",
        Sev.BAIXA,
        Impacto.OPERACAO,
        depois=40,
    )
    ativas.append(v)

    # --- C9: cancelada a partir do pátio (aguardando liberação; V-10 devolvida) -----------------
    v = _viagem("C9", 14, 2, "Material de construção")
    t = trilha(v, 130).chegar("recepcao2")
    t.entrar("recepcao2", vaga="V-10", depois=10)
    t.cancelar("recepcao2", "Motorista desistiu: veículo com problema mecânico.", depois=75)
    ativas.append(v)

    # --- C8: inspeção reprovada (aguardando nova inspeção) --------------------------------------
    v = _viagem("C8", 3, 3, "Equipamentos eletrônicos", inspecao=True)
    t = trilha(v, 110).chegar("recepcao1")
    t.inspecionar(
        False, "inspetor", "Embalagens com avaria; aguardando laudo do cliente.", depois=50
    )
    ativas.append(v)

    # --- C3: refrigerada aguardando entrada (V-04 ocupada, V-05 livre, V-11 em manutenção) -----
    v = _viagem("C3", 4, 6, "Vacinas e medicamentos")
    t = trilha(v, 95).chegar("recepcao2")
    ativas.append(v)

    # --- C4: perigosa aguardando entrada (V-06 ocupada, V-12 livre, V-13/V-14 interditadas) -----
    v = _viagem("C4", 5, 1, "Combustível em tambores", inspecao=True)
    t = trilha(v, 80).chegar("recepcao1")
    t.inspecionar(True, "inspetor", "Lacres e rotulagem conferidos.", depois=20)
    # A ocorrência descreve a interdição REAL (a da Área de contingência, preparada em C11).
    t.ocorrencia(
        "recepcao1",
        Tipo.AREA_INTERDITADA,
        "Área de contingência interditada (recapeamento): V-13 e V-14 indisponíveis.",
        Sev.BAIXA,
        Impacto.OPERACAO,
        depois=10,
    )
    ativas.append(v)

    # --- C7: documentação irregular -------------------------------------------------------------
    v = _viagem("C7", 1, 11, "Fertilizante NPK a granel")
    t = trilha(v, 70).chegar("recepcao2", regular=False)
    t.validar_documentacao(
        False, "recepcao2", "Nota fiscal ilegível; solicitada nova via.", depois=5
    )
    ativas.append(v)

    # --- C8: aguardando inspeção ----------------------------------------------------------------
    v = _viagem("C8", 2, 0, "Peças automotivas", inspecao=True)
    t = trilha(v, 40).chegar("recepcao1")
    t.ocorrencia(
        "inspetor",
        Tipo.CAMINHAO_COM_PROBLEMA,
        "Pneu dianteiro com desgaste acima do limite.",
        Sev.MEDIA,
        Impacto.SEGURANCA,
        depois=10,
    )
    ativas.append(v)

    # --- C2: prioritária recém-chegada no pátio (V-09), carga: operador sem habilitação ----------
    v = _viagem("C2", 7, 4, "Máquinas agrícolas")
    t = trilha(v, 22).chegar("recepcao1")
    t.entrar("recepcao1", vaga="V-09", depois=4)
    ativas.append(v)

    # --- C1/C17: o caminhão recorrente acabou de chegar, ainda sem documentação ------------------
    v = _viagem("C1", 0, 0, "Madeira serrada")
    trilha(v, 12).chegar("recepcao1", regular=False)
    ativas.append(v)
    return ativas
